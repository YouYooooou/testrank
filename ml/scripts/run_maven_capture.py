"""Supervise a local Maven test process and collect its Surefire evidence.

This is local process supervision, not a CI attestation or an ML evaluation.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
from typing import Callable

if __package__:
    from .collect_prospective import abort_run, begin_run, finish_run
    from .prospective_features import record_decision as record_feature_decision, validate_classes
else:
    from collect_prospective import abort_run, begin_run, finish_run
    from prospective_features import record_decision as record_feature_decision, validate_classes


ROOT = Path(__file__).resolve().parents[2]
UNSAFE_SHELL_CHARACTERS = set('&|<>^%!()"\'`\r\n\0')
CLASS_SELECTOR = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*(?:,[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*)*\Z")
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
SUREFIRE_RUN_ORDERS = ("filesystem", "alphabetical", "reversealphabetical")


class CaptureCancelled(RuntimeError):
    """A cooperating caller requested cancellation of this owned capture."""


class ProcessStopUnconfirmed(RuntimeError):
    manual_cleanup_required = True


def check_cancelled(cancel_file: Path | None) -> None:
    if cancel_file is not None and Path(cancel_file).exists():
        raise CaptureCancelled("Capture cancellation requested")


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _safe_shell_value(value: str, name: str) -> None:
    if any(character in UNSAFE_SHELL_CHARACTERS for character in value):
        raise ValueError(f"{name} contains unsupported shell metacharacters")


def _maven_executable(value: str | Path | None) -> Path:
    requested = str(value) if value is not None else "mvn"
    _safe_shell_value(requested, "Maven path")
    found = shutil.which(requested)
    candidate = Path(found or requested).expanduser().resolve()
    if not candidate.is_file():
        raise ValueError("Maven executable not found; provide --maven")
    _safe_shell_value(str(candidate), "Resolved Maven path")
    return candidate


def _environment(java_home: Path | None, java_max_heap_mb: int | None = None) -> tuple[dict[str, str], Path | None, Path | None]:
    environment = os.environ.copy()
    if java_max_heap_mb is not None:
        if type(java_max_heap_mb) is not int or not 32 <= java_max_heap_mb <= 32768:
            raise ValueError("java-max-heap-mb must be an integer between 32 and 32768")
        # Java itself reads this for version probes, Maven and forked Surefire
        # JVMs. Preserve existing options; never modify the parent environment.
        environment["JAVA_TOOL_OPTIONS"] = (environment.get("JAVA_TOOL_OPTIONS", "").rstrip()
                                             + f" -Xmx{java_max_heap_mb}m").lstrip()
    selected = None
    if java_home is not None:
        selected = Path(java_home).expanduser().resolve()
        _safe_shell_value(str(selected), "JAVA_HOME")
        java = selected / "bin" / ("java.exe" if os.name == "nt" else "java")
        if not java.is_file():
            raise ValueError("--java-home must contain bin/java.exe (Windows) or bin/java")
        environment["JAVA_HOME"] = str(selected)
        environment["PATH"] = str(selected / "bin") + os.pathsep + environment.get("PATH", "")
    else:
        found = shutil.which("java", path=environment.get("PATH"))
        java = Path(found).resolve() if found else None
    return environment, java, selected


def _spawn(command: list[str], repository: Path, environment: dict[str, str], output):
    options = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    return subprocess.Popen(command, cwd=repository, env=environment, stdin=subprocess.DEVNULL,
                            stdout=output, stderr=subprocess.STDOUT, shell=False, **options)


def _phase_agent_config(agent: Path | None, events_dir: Path | None, repository: Path,
                        record_decision: bool) -> dict | None:
    if (agent is None) != (events_dir is None):
        raise ValueError("--phase-agent and --phase-events-dir must be provided together")
    if agent is None:
        return None
    if record_decision:
        raise ValueError("A phase-instrumented diagnostic cannot record a feature decision")
    original = Path(agent).expanduser()
    path, destination = original.resolve(), Path(events_dir).expanduser().resolve()
    if original.is_symlink() or not path.is_file() or path.suffix.lower() != ".jar":
        raise ValueError("--phase-agent requires a regular JAR file")
    if destination.exists() or destination.is_relative_to(repository) or destination.is_relative_to((ROOT / "data/raw").resolve()):
        raise ValueError("Phase events require a new directory outside the tested repository and data/raw")
    _safe_shell_value(path.as_posix(), "Phase agent path")
    _safe_shell_value(destination.as_posix(), "Phase event directory")
    before = path.stat()
    if not 0 < before.st_size <= 32 * 1024 * 1024:
        raise ValueError("Phase agent JAR must be nonempty and at most 32 MiB")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("Phase agent changed while reading")
    return {"kind": "jvm_phase_agent", "agent_path": str(path), "agent_sha256": digest,
            "events_dir": str(destination), "source_bytecode_changed_in_memory": True,
            "training_or_evaluation": False}


def _check_phase_agent(config: dict | None) -> None:
    if config is not None and hashlib.sha256(Path(config["agent_path"]).read_bytes()).hexdigest() != config["agent_sha256"]:
        raise ValueError("Phase agent changed during the diagnostic")


def _terminate_tree(process: subprocess.Popen) -> dict:
    """Target only the process/group created by _spawn, including its children."""
    result = {"pid": process.pid, "method": "taskkill" if os.name == "nt" else "process_group"}
    tree_signalled = False
    if os.name == "nt":
        try:
            killed = subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=False)
            result["tree_kill_exit_code"] = killed.returncode
            result["tree_kill_output"] = killed.stdout.decode("utf-8", "replace")[:2000]
            tree_signalled = killed.returncode == 0
        except (OSError, subprocess.TimeoutExpired) as exc:
            result["tree_kill_error"] = f"{type(exc).__name__}: {exc}"[:1000]
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
        # The parent may exit before a descendant, so kill the group as well.
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        tree_signalled = True
    try:
        result["root_exit_code"] = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        result["root_fallback_kill"] = True
        try:
            process.kill()
            result["root_exit_code"] = process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired) as exc:
            result["root_kill_error"] = f"{type(exc).__name__}: {exc}"[:1000]
    result["tree_stop_confirmed"] = tree_signalled and process.poll() is not None
    return result


def _version(command: list[str], repository: Path, environment: dict[str, str],
             cancel_file: Path | None = None) -> dict:
    check_cancelled(cancel_file)
    with tempfile.TemporaryFile() as output:
        process = _spawn(command, repository, environment, output)
        try:
            code = (_wait_for_process(process, 15, cancel_file) if cancel_file is not None
                    else process.wait(timeout=15))
        except BaseException:
            try:
                stopped = _terminate_tree(process)
            except Exception as stop_error:
                raise ProcessStopUnconfirmed(f"Cannot confirm version-probe process-tree stop; inspect PID {process.pid}") from stop_error
            if not stopped["tree_stop_confirmed"]:
                raise ProcessStopUnconfirmed(f"Cannot confirm version-probe process-tree stop; inspect PID {process.pid}")
            raise
        output.seek(0)
        data = output.read(65537)
    if code != 0 or len(data) > 65536:
        raise ValueError("A version probe failed or exceeded its output limit")
    lines = ANSI.sub("", data.decode("utf-8", "replace")).splitlines()
    # Do not persist environment notices such as 'Picked up JAVA_TOOL_OPTIONS'.
    prefixes = ("Apache Maven ", "Java version:", "java version ", "openjdk version ",
                "OpenJDK Runtime Environment", "OpenJDK 64-Bit", "Java(TM)", "Java HotSpot(TM)")
    public = [line.strip()[:500] for line in lines if line.strip().startswith(prefixes)]
    if not public:
        raise ValueError("Version probe returned no recognized public version line")
    return {"command": command, "exit_code": code, "public_version_lines": public}


def _versions(maven: Path, java: Path | None, repository: Path, environment: dict[str, str],
              cancel_file: Path | None = None) -> dict:
    if java is None:
        raise ValueError("Java executable not found in the selected process environment")
    options = {"cancel_file": cancel_file} if cancel_file is not None else {}
    return {"maven": _version([str(maven), "--version"], repository, environment, **options),
            "java": _version([str(java), "-version"], repository, environment, **options)}


def _run_context(database_path: Path, run_id: str) -> dict | None:
    with closing(sqlite3.connect(database_path.as_uri() + "?mode=ro", uri=True)) as database:
        database.row_factory = sqlite3.Row
        row = database.execute("SELECT run_id,state,head_sha,pom_sha256,exit_code,report_count,observation_count,"
                               "observed_available_at,completion_kind FROM runs WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row is not None else None


def _provenance(database_path: Path, run_id: str, key: str, value: dict) -> None:
    with closing(sqlite3.connect(database_path.as_uri() + "?mode=rw", uri=True)) as database, database:
        database.execute("PRAGMA foreign_keys=ON")
        database.execute("BEGIN IMMEDIATE")
        state = database.execute("SELECT state FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if state is None or state[0] != "begun":
            raise ValueError("Executor provenance requires an active run")
        database.execute("INSERT INTO provenance VALUES(?,?,?)", (run_id, key, json.dumps(value, ensure_ascii=False)))


def _wait_for_process(process: subprocess.Popen, timeout_seconds: float,
                      cancel_file: Path | None = None) -> int:
    if cancel_file is None:
        return process.wait(timeout=timeout_seconds)
    deadline = time.monotonic() + timeout_seconds
    while True:
        check_cancelled(cancel_file)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout_seconds)
        try:
            return process.wait(timeout=min(0.25, remaining))
        except subprocess.TimeoutExpired:
            continue


def run_maven_capture(database_path: Path, repository: Path, project: str, run_id: str, *,
                      maven: str | Path | None = None, tests: str | None = None,
                      timeout_seconds: float = 300, output_dir: Path | None = None,
                      java_home: Path | None = None, record_decision: bool = False,
                      java_max_heap_mb: int | None = None, change_base: str | None = None,
                      comparison_seed: int = 20261101, full_test_stacktraces: bool = False,
                      surefire_run_order: str | None = None,
                      phase_agent: Path | None = None, phase_events_dir: Path | None = None,
                      surefire_fork_count: int | None = None,
                      before_test: Callable[[dict], dict | None] | None = None,
                      candidate_selection: dict | None = None,
                      cancel_file: Path | None = None) -> dict:
    database_path, repository = Path(database_path).resolve(), Path(repository).resolve()
    destination = Path(output_dir or ROOT / "data/processed/maven-runs").resolve()
    if surefire_fork_count is not None and (type(surefire_fork_count) is not int or surefire_fork_count not in (0,1)):
        raise ValueError("surefire-fork-count must be 0, 1, or omitted")
    if type(full_test_stacktraces) is not bool:
        raise ValueError("full-test-stacktraces must be a boolean")
    if surefire_run_order is not None and (
            not isinstance(surefire_run_order, str) or surefire_run_order not in SUREFIRE_RUN_ORDERS):
        raise ValueError("surefire-run-order must be filesystem, alphabetical or reversealphabetical")
    if record_decision and surefire_run_order is not None:
        # Feature journals describe an uncontrolled Surefire order. A separate
        # diagnostic may request a real order, without claiming that contract.
        raise ValueError("An explicit Surefire run order cannot be combined with a pre-execution feature decision")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", run_id):
        raise ValueError("Invalid run-id")
    if not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 86400:
        raise ValueError("timeout-seconds must be finite, positive and at most 86400")
    if tests is not None and (not isinstance(tests, str) or not CLASS_SELECTOR.fullmatch(tests)):
        raise ValueError("--tests accepts only comma-separated Java class names, without wildcards or shell syntax")
    decision_classes = validate_classes(tests.split(",")) if record_decision and tests is not None else None
    if record_decision and decision_classes is None:
        raise ValueError("--record-decision requires --tests with explicit qualified unique class names")
    if candidate_selection is not None and not record_decision:
        raise ValueError("Automatic candidate selection requires a pre-execution feature decision")
    if change_base is not None:
        if not record_decision:
            raise ValueError("--change-base requires --record-decision")
        if not isinstance(change_base, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", change_base):
            raise ValueError("--change-base requires a complete lowercase Git commit SHA")
    elif comparison_seed != 20261101:
        raise ValueError("A comparison seed requires --change-base")
    if before_test is not None and (not callable(before_test) or change_base is None):
        raise ValueError("A pre-test callback requires a recorded comparison plan")
    if type(comparison_seed) is not int or not 0 <= comparison_seed < 2**63:
        raise ValueError("comparison-seed must be an integer from 0 to 2**63-1")
    if not repository.is_dir():
        raise ValueError("Repository directory not found")
    if repository.is_relative_to((ROOT / "data/raw").resolve()):
        raise ValueError("Maven must run in a working copy outside data/raw")
    if destination.is_relative_to(repository) or destination.is_relative_to((ROOT / "data/raw").resolve()):
        raise ValueError("Logs and execution JSON must be outside the repository and data/raw")
    phase_config = _phase_agent_config(phase_agent, phase_events_dir, repository, record_decision)
    executable = _maven_executable(maven)
    if os.name == "nt":
        _safe_shell_value(str(repository), "Repository path")
    environment, java, selected_java_home = _environment(java_home, java_max_heap_mb)
    if phase_config is not None:
        option = "-javaagent:" + Path(phase_config["agent_path"]).as_posix() + "=" + Path(phase_config["events_dir"]).as_posix()
        environment["JAVA_TOOL_OPTIONS"] = (environment.get("JAVA_TOOL_OPTIONS", "").rstrip() + ' "' + option + '"').lstrip()
    command = [str(executable), "--batch-mode", "--no-transfer-progress", "test", "-DfailIfNoTests=true",
               "-Dsurefire.failIfNoSpecifiedTests=true"]
    if tests is not None:
        command.append("-Dtest=" + tests)
    if full_test_stacktraces:
        command.append("-DtrimStackTrace=false")
    if surefire_run_order is not None:
        command.append("-Dsurefire.runOrder=" + surefire_run_order)
    if surefire_fork_count is not None:
        command.append("-DforkCount=" + str(surefire_fork_count))
    destination.mkdir(parents=True, exist_ok=True)
    log_path, metadata_path = destination / (run_id + ".maven.log"), destination / (run_id + ".json")
    # Reserve both names exclusively before begin; never overwrite prior proof.
    log = log_path.open("xb")
    try:
        metadata_file = metadata_path.open("x", encoding="utf-8", newline="\n")
    except BaseException:
        log.close()
        log_path.unlink()
        raise
    result = {"schema_version": 1, "executor_kind": "supervised_local_process", "run_id": run_id,
              "project": project, "command": command, "cwd": str(repository), "database": str(database_path),
              "selected_java_home": str(selected_java_home) if selected_java_home else None,
              "selected_java_max_heap_mb": java_max_heap_mb,
              "full_test_stacktraces": full_test_stacktraces, "surefire_run_order": surefire_run_order,
              "phase_instrumentation": phase_config,
              "surefire_fork_count": surefire_fork_count,
              "comparison_base": change_base, "comparison_seed": comparison_seed if change_base else None,
              "timeout_seconds": timeout_seconds, "metadata_created_at": _utc(),
              "process_started_at": None, "process_ended_at": None, "process_exit_code": None,
              "status": "preflight", "runner_exit_code": 1, "collector": None,
              "decision": None,
              "ci_attestation": False, "training_or_evaluation": False}
    process, begun, process_completed = None, False, False
    try:
        check_cancelled(cancel_file)
        if phase_config is not None:
            Path(phase_config["events_dir"]).mkdir(parents=True, exist_ok=False)
        result["versions"] = _versions(executable, java, repository, environment,
                                       **({"cancel_file": cancel_file} if cancel_file is not None else {}))
        check_cancelled(cancel_file)
        _check_phase_agent(phase_config)
        result["begin"] = begin_run(database_path, repository, project, run_id)
        begun = True
        if record_decision:
            # Commit the candidate population, feature inputs and values before
            # the launch intent or the Maven test process can exist.
            if change_base is None:
                result["decision"] = record_feature_decision(database_path, run_id, decision_classes,
                                                             candidate_selection=candidate_selection)
            else:
                result["decision"] = record_feature_decision(database_path, run_id, decision_classes,
                                                           change_base=change_base, comparison_seed=comparison_seed,
                                                           candidate_selection=candidate_selection)
        check_cancelled(cancel_file)
        applied_order = before_test(result["decision"]) if before_test is not None else None
        check_cancelled(cancel_file)
        if applied_order is not None:
            candidates = result["decision"]["payload"]["candidate_classes"]
            if (not isinstance(applied_order, dict) or applied_order.get("kind") != "junit4-suite-v1"
                    or applied_order.get("selector") != "io.testrank.generated.TestRankOrderedTests"
                    or applied_order.get("candidate_classes") != candidates
                    or applied_order.get("run_id") != run_id
                    or applied_order.get("decision_sha256") != result["decision"]["payload_sha256"]
                    or validate_classes(applied_order.get("order")) != applied_order.get("order")
                    or set(applied_order["order"]) != set(candidates)
                    or phase_config is not None or surefire_run_order is not None):
                raise ValueError("Invalid ordered JUnit suite plan")
            selector = "-Dtest=" + tests
            command[command.index(selector)] = "-Dtest=" + applied_order["selector"]
            command = [arg for arg in command if not arg.startswith("-DforkCount=")]
            command.extend(["-DforkCount=1", "-Dparallel=none", "-DreuseForks=true"])
            surefire_fork_count = 1
            result["command"] = command
            result["surefire_fork_count"] = 1
            result["applied_test_order"] = applied_order
        _provenance(database_path, run_id, "executor", {"kind": result["executor_kind"], "command": command,
                    "cwd": str(repository), "versions": result["versions"], "java_home": result["selected_java_home"],
                    "java_max_heap_mb": java_max_heap_mb,
                    "full_test_stacktraces": full_test_stacktraces, "surefire_run_order": surefire_run_order,
                    "phase_instrumentation": phase_config,
                    "surefire_fork_count": surefire_fork_count,
                    "ci_attestation": False, **({"applied_test_order": applied_order} if applied_order is not None else {})})
        result["process_started_at"] = _utc()
        check_cancelled(cancel_file)
        process = _spawn(command, repository, environment, log)
        result["process_pid"] = process.pid
        result["process_exit_code"] = _wait_for_process(process, timeout_seconds,
                                                       **({"cancel_file": cancel_file} if cancel_file is not None else {}))
        result["process_ended_at"] = _utc()
        process_completed = True
        _check_phase_agent(phase_config)
        log.flush()
        _provenance(database_path, run_id, "process_exit", {"started_at": result["process_started_at"],
                    "ended_at": result["process_ended_at"], "exit_code": result["process_exit_code"],
                    "meaning": "local process exit observed by the supervisor; not a certified CI finish"})
        result["collection"] = finish_run(database_path, run_id, result["process_exit_code"],
                                           repository / "target/surefire-reports")
        result["status"] = "collected"
        result["runner_exit_code"] = 0 if result["process_exit_code"] == 0 else 1
    except (Exception, KeyboardInterrupt) as exc:
        cancelled = isinstance(exc, CaptureCancelled)
        result["status"] = "cancelled" if cancelled else "interrupted" if isinstance(exc, KeyboardInterrupt) else "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "failed"
        result["runner_exit_code"] = 130 if cancelled or isinstance(exc, KeyboardInterrupt) else 124 if isinstance(exc, subprocess.TimeoutExpired) else 1
        result["error"] = {"type": type(exc).__name__, "message": str(exc)[:2000]}
        safe_to_abort = (process is None or process_completed) and not getattr(exc, "manual_cleanup_required", False)
        if process is not None and not process_completed:
            try:
                result["termination"] = _terminate_tree(process)
                safe_to_abort = result["termination"]["tree_stop_confirmed"]
                result["process_exit_code"] = process.returncode
                if process.poll() is not None and result["process_ended_at"] is None:
                    result["process_ended_at"] = _utc()
            except Exception as stop_error:
                result["termination_error"] = str(stop_error)[:1000]
        if not safe_to_abort:
            result["manual_cleanup_required"] = True
            result["cleanup_notice"] = "Process-tree stop could not be confirmed; keep the run active until owned processes are stopped and inspected."
            if cancelled:
                result["status"] = "failed"
                result["runner_exit_code"] = 1
        if begun and safe_to_abort:
            try:
                context = _run_context(database_path, run_id)
                if context is not None and context["state"] == "begun":
                    result["abort"] = abort_run(database_path, run_id, f"Supervisor {result['status']}: {type(exc).__name__}")
            except Exception as abort_error:
                result["abort_error"] = str(abort_error)[:1000]
                if cancelled:
                    result["manual_cleanup_required"] = True
                    result["status"] = "failed"
                    result["runner_exit_code"] = 1
    finally:
        log.close()
        result["log"] = {"path": str(log_path), "bytes": log_path.stat().st_size}
        with log_path.open("rb") as source:
            result["log"]["sha256"] = hashlib.file_digest(source, "sha256").hexdigest()
        if begun:
            try:
                result["collector"] = _run_context(database_path, run_id)
            except Exception as context_error:
                result["collector_read_error"] = str(context_error)[:1000]
        result["metadata_completed_at"] = _utc()
        with metadata_file:
            json.dump(result, metadata_file, ensure_ascii=False, indent=2, allow_nan=False)
            metadata_file.write("\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data/processed/prospective.sqlite")
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--maven", help="Maven executable or .cmd; defaults to which mvn")
    parser.add_argument("--java-home", type=Path, help="JDK selected only for child processes")
    parser.add_argument("--java-max-heap-mb", type=int,
                        help="Optional child-JVM heap cap (32..32768 MiB), including version probes")
    parser.add_argument("--tests", help="Comma-separated Java class names")
    parser.add_argument("--record-decision", action="store_true",
                        help="Commit history features before Maven; requires qualified unique --tests names")
    parser.add_argument("--change-base", help="Complete first-parent commit SHA for pre-execution diff and comparison plans")
    parser.add_argument("--comparison-seed", type=int, default=20261101, help="Fixed seed for recorded comparison plans")
    parser.add_argument("--full-test-stacktraces", action="store_true",
                        help="Preserve full Surefire test error traces; does not change JUnit timeouts")
    parser.add_argument("--surefire-run-order", choices=SUREFIRE_RUN_ORDERS,
                        help="Explicit Surefire diagnostic class order; default leaves the project unchanged")
    parser.add_argument("--phase-agent", type=Path, help="Local JVM timing agent JAR for a separate diagnostic")
    parser.add_argument("--phase-events-dir", type=Path, help="New external directory receiving phase events")
    parser.add_argument("--surefire-fork-count", type=int, choices=(0,1),
                        help="Explicit test JVM count: 0 uses Maven's JVM, 1 requests one fork; default keeps the POM")
    parser.add_argument("--timeout-seconds", type=float, default=300)
    parser.add_argument("--output-dir", type=Path)
    args = parser.parse_args()
    previous_term = signal.getsignal(signal.SIGTERM)
    def interrupted(signum, frame):
        raise KeyboardInterrupt("Termination requested")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        result = run_maven_capture(args.database, args.repository, args.project, args.run_id,
                                  maven=args.maven, tests=args.tests, timeout_seconds=args.timeout_seconds,
                                  output_dir=args.output_dir, java_home=args.java_home, record_decision=args.record_decision,
                                  java_max_heap_mb=args.java_max_heap_mb, change_base=args.change_base,
                                  comparison_seed=args.comparison_seed, full_test_stacktraces=args.full_test_stacktraces,
                                  surefire_run_order=args.surefire_run_order,
                                  phase_agent=args.phase_agent, phase_events_dir=args.phase_events_dir,
                                  surefire_fork_count=args.surefire_fork_count)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"Maven capture failed: {exc}", file=sys.stderr)
        return 1
    finally:
        signal.signal(signal.SIGTERM, previous_term)
    print(json.dumps(result, ensure_ascii=False))
    return result["runner_exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
