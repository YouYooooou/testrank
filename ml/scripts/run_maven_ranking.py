"""Record a current Maven decision, rank it through HTTP, then collect test results."""

from __future__ import annotations

import argparse
import base64
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import sqlite3
import socket
import stat
import subprocess
import sys
from threading import Thread
import time
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import uvicorn
from ml.ranking_service import create_app
from ml.scripts.collect_prospective import _report_directory, _snapshot, init_registry
from ml.scripts.prospective_features import _check_registry, _utc_ns, validate_classes
from ml.scripts.run_maven_capture import (
    CaptureCancelled, check_cancelled, _environment, _maven_executable, _provenance,
    _spawn, _terminate_tree, _wait_for_process, run_maven_capture,
)
from ml.scripts.target_snapshot import file_sha256, readonly_snapshot
from ml.scripts.junit4_order import compile_ordered_suite, remove_injected_suite, verify_order
from ml.scripts.junit4_discovery import discover_tests

DEFAULT_MODEL = ROOT / "data/processed/models/2026-11-13/logistic.json"
DEFAULT_MODEL_SHA256 = "7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df"


def _utc():
    return datetime.now(timezone.utc).isoformat()


def _write_new(path, document):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(document, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def _decision_snapshot(database, destination):
    # This copy intentionally contains the active run and its sealed decision.
    with destination.open("xb"):
        pass
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(destination)) as frozen:
            source.backup(frozen)
            if frozen.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("Pre-test snapshot integrity check failed")
    return file_sha256(destination)


@contextmanager
def _repository_lock(repository):
    raw = subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repository), "rev-parse", "--git-path", "testrank-capture.lock"],
        encoding="utf-8", timeout=30).strip()
    lock = Path(raw)
    if not lock.is_absolute():
        lock = repository / lock
    try:
        stream = lock.open("x", encoding="utf-8")
    except FileExistsError:
        raise ValueError("Another TestRank capture owns this repository; inspect its process before retrying") from None
    with stream:
        stream.write(str(os.getpid()) + "\n")
    state = {"keep": False}
    try:
        yield state
    finally:
        if not state["keep"]:
            lock.unlink()


def _archive_previous_reports(repository, output):
    reports = repository / "target/surefire-reports"
    if not os.path.lexists(reports):
        return
    if reports.resolve() != reports or not reports.is_dir():
        raise ValueError("Previous Surefire reports must be a regular directory")
    _report_directory(repository, reports)
    tracked = subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repository), "ls-files", "--", "target/surefire-reports"],
        timeout=30)
    if tracked:
        raise ValueError("Previous Surefire reports are tracked source files")
    for current, directories, files in os.walk(reports, followlinks=False):
        for path in (Path(current), *(Path(current) / name for name in directories + files)):
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
            if path.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("Previous Surefire reports contain a linked path")
    reports.rename(output / "previous-surefire-reports")


def _archive_previous_target(repository, output):
    """Move build output intact so deleted sources cannot leave stale bytecode."""
    target = repository / "target"
    if not os.path.lexists(target):
        return None
    if target.resolve() != target or not target.is_dir():
        raise ValueError("Previous target must be a regular directory")
    _report_directory(repository, target / "surefire-reports")
    tracked = subprocess.check_output(
        ["git", "--no-optional-locks", "-C", str(repository), "ls-files", "--", "target"], timeout=30)
    if tracked:
        raise ValueError("Previous target contains tracked source files")
    for current, directories, files in os.walk(target, followlinks=False):
        for path in (Path(current), *(Path(current) / name for name in directories + files)):
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
            if path.is_symlink() or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError("Previous target contains a linked path")
    destination = output / "previous-target"
    target.rename(destination)
    return str(destination)


class PreparationError(RuntimeError):
    def __init__(self, message, manual_cleanup_required=False):
        super().__init__(message)
        self.manual_cleanup_required = manual_cleanup_required


def _discovery_configuration(config, repository):
    """Only the Maven goal can attest the merged model's supported scope."""
    if not isinstance(config, dict) or set(config) != {
            "policy_version", "repository", "test_output_directory", "selection", "pom_sha256"}:
        raise ValueError("Automatic discovery requires the verified Maven configuration from testrank:run")
    if (config["policy_version"] != "junit4-default-surefire-discovery-v1"
            or config["selection"] != "default-surefire-junit4"
            or Path(config["repository"]).resolve() != repository
            or Path(config["test_output_directory"]).resolve() != repository / "target/test-classes"
            or file_sha256(repository / "pom.xml") != config["pom_sha256"]):
        raise ValueError("Automatic discovery configuration differs from this Maven project")
    return config.copy()


def _compile_for_discovery(repository, output, maven, java_home, timeout_seconds, offline, cancel_file=None):
    check_cancelled(cancel_file)
    executable = _maven_executable(maven)
    environment, _, _ = _environment(java_home, 512)
    environment["MAVEN_ARGS"] = ("--offline " if offline else "") + "-Dtestrank.skip=true"
    command = [str(executable), "--batch-mode", "--no-transfer-progress", "test-compile",
               "-DskipTests=true", "-Dmaven.test.skip=false"]
    log_path = output / "discovery-compile.maven.log"
    receipt = {"command": command, "started_at": _utc(), "exit_code": None,
               "status": "preparing", "tests_requested": False}
    process, stopped = None, True
    try:
        with log_path.open("xb") as log:
            check_cancelled(cancel_file)
            process = _spawn(command, repository, environment, log)
            receipt["pid"] = process.pid
            stopped = False
            receipt["exit_code"] = (_wait_for_process(process, timeout_seconds, cancel_file)
                                    if cancel_file is not None else process.wait(timeout=timeout_seconds))
            stopped = True
        if receipt["exit_code"] != 0:
            raise ValueError("Maven test-compile failed before discovery")
        if any((repository / "target").rglob("TEST-*.xml")):
            raise ValueError("Preparatory compilation unexpectedly produced test reports")
        receipt["status"] = "compiled"
    except (Exception, KeyboardInterrupt) as error:
        if process is not None and not stopped:
            try:
                receipt["termination"] = _terminate_tree(process)
                stopped = receipt["termination"]["tree_stop_confirmed"]
            except Exception as termination_error:
                receipt["termination_error"] = str(termination_error)[:2000]
        receipt["status"] = "failed"
        receipt["error"] = {"type": type(error).__name__, "message": str(error)[:2000]}
        if isinstance(error, CaptureCancelled) and stopped:
            receipt["status"] = "cancelled"
            raise
        raise PreparationError(f"Automatic discovery preparation failed; inspect {output}", not stopped) from error
    finally:
        receipt["ended_at"] = _utc()
        try:
            receipt["log"] = {"path": str(log_path), "sha256": file_sha256(log_path)}
            _write_new(output / "discovery-compile.json", receipt)
        except Exception as proof_error:
            if not stopped:
                raise PreparationError(f"Cannot confirm compilation process stop; inspect {output}", True) from proof_error
            raise
    return receipt


def _registry_mode(database, mode):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute(
            "SELECT value_json FROM provenance WHERE scope='registry' AND key='plugin_mode'").fetchone()
        if previous is not None:
            if json.loads(previous[0])["mode"] != mode:
                raise ValueError("Use separate registries for shadow and reorder captures")
        else:
            if mode == "reorder" and connection.execute("SELECT 1 FROM runs LIMIT 1").fetchone():
                raise ValueError("Start reorder mode with a new registry")
            connection.execute("INSERT INTO provenance VALUES('registry','plugin_mode',?)",
                               (json.dumps({"mode": mode}),))


def _rank_over_http(model, model_sha256, snapshot, snapshot_sha256, decision):
    app = create_app(model, model_sha256, snapshot, snapshot_sha256)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        endpoint = f"http://127.0.0.1:{sock.getsockname()[1]}/rank"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=2))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not worker.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("Ranking API startup failed")
                time.sleep(0.02)
            reference = {"run_id": decision["run_id"], "decision_sha256": decision["payload_sha256"]}
            request = Request(endpoint, data=json.dumps(reference).encode("utf-8"),
                              headers={"Content-Type": "application/json"})
            with build_opener(ProxyHandler({})).open(request, timeout=3) as response:
                ranking = json.load(response)
            if (ranking["run_id"] != decision["run_id"] or ranking["decision_sha256"] != decision["payload_sha256"]
                    or ranking["model_sha256"] != model_sha256 or ranking["snapshot_sha256"] != snapshot_sha256
                    or set(ranking["order"]) != set(decision["payload"]["candidate_classes"])
                    or len(ranking["order"]) != len(decision["payload"]["candidate_classes"])):
                raise ValueError("Ranking response differs from the current decision")
            return ranking
        finally:
            server.should_exit = True
            worker.join(timeout=5)
            if worker.is_alive():
                server.force_exit = True
                worker.join(timeout=2)
            if worker.is_alive():
                raise RuntimeError("Ranking API did not stop")


def capture_current(database, repository, project, classes, maven, java_home,
                    model=DEFAULT_MODEL, model_sha256=DEFAULT_MODEL_SHA256,
                    output_dir=None, timeout_seconds=300, offline=False, mode="shadow", junit_classpath=None,
                    discovery_config=None, cancel_file=None):
    """Own the child Maven process, including decisions and failed test results."""
    check_cancelled(cancel_file)
    with _repository_lock(Path(repository).resolve()) as lock:
        try:
            summary = _capture_current(database, repository, project, classes, maven, java_home,
                                       model, model_sha256, output_dir, timeout_seconds, offline, mode,
                                       junit_classpath, discovery_config,
                                       **({"cancel_file": cancel_file} if cancel_file is not None else {}))
        except PreparationError as error:
            lock["keep"] = error.manual_cleanup_required
            raise
        lock["keep"] = summary["manual_cleanup_required"]
        return summary


def _capture_current(database, repository, project, classes, maven, java_home,
                     model, model_sha256, output_dir, timeout_seconds, offline, mode, junit_classpath,
                     discovery_config, cancel_file=None):
    check_cancelled(cancel_file)
    database, repository, model = (Path(path).resolve() for path in (database, repository, model))
    output_dir = Path(output_dir or ROOT / "data/processed/plugin-runs").resolve()
    automatic = classes is None
    classes = None if automatic else validate_classes(classes)
    config = _discovery_configuration(discovery_config, repository) if automatic else None
    if not math.isfinite(timeout_seconds) or not 0 < timeout_seconds <= 86400:
        raise ValueError("timeout-seconds must be finite, positive and at most 86400")
    if mode not in ("shadow", "reorder"):
        raise ValueError("Supported modes are shadow and reorder")
    if database.is_relative_to(repository) or output_dir.is_relative_to(repository):
        raise ValueError("The plugin registry and evidence must be outside the tested repository")
    if any(path.is_relative_to((ROOT / "data/raw").resolve()) for path in (database, output_dir)):
        raise ValueError("Use a registry and evidence directory outside raw data")
    if file_sha256(model) != model_sha256:
        raise ValueError("Model SHA-256 differs from the configured digest")
    check_cancelled(cancel_file)
    if not database.exists():
        init_registry(database)
    with readonly_snapshot(database) as registry:
        _check_registry(registry)
    _registry_mode(database, mode)
    parent = subprocess.check_output(
        ["git", "--no-optional-locks", "--no-replace-objects", "-C", str(repository), "rev-parse", "HEAD^1"],
        encoding="utf-8", timeout=30).strip()
    run_id = "plugin-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid4().hex[:12]
    output = output_dir / run_id
    output.mkdir(parents=True, exist_ok=False)
    with readonly_snapshot(database) as registry:
        if registry.execute("SELECT 1 FROM runs WHERE repository=? AND state='begun'", (str(repository),)).fetchone():
            raise ValueError("This repository has an unfinished capture; inspect it before starting another")
    discovery, selection = None, None
    if automatic:
        before = _snapshot(repository)
        _report_directory(repository, repository / "target/surefire-reports")
        if not junit_classpath:
            raise ValueError("Automatic discovery requires the Maven test classpath")
        previous_target = _archive_previous_target(repository, output)
        print("[TestRank] compilation preparatoire, sans lancer les tests", flush=True)
        preparation = _compile_for_discovery(repository, output, maven, java_home, timeout_seconds, offline,
                                              **({"cancel_file": cancel_file} if cancel_file is not None else {}))
        check_cancelled(cancel_file)
        if _snapshot(repository) != before:
            raise ValueError("Project sources changed during preparatory compilation")
        discovery = discover_tests(repository, output, java_home, junit_classpath)
        discovery.update({"recorded_at": _utc(), "maven_configuration": config,
                          "preparation": preparation, "previous_target": previous_target})
        classes = validate_classes(discovery["candidate_classes"])
        manifest = output / "discovery.json"
        _write_new(manifest, discovery)
        selection = {"kind": discovery["kind"], "policy_version": discovery["policy_version"],
                     "candidate_classes": classes, "manifest_path": str(manifest),
                     "manifest_sha256": file_sha256(manifest)}
        print(f"[TestRank] decouverte automatique: {len(classes)} classes JUnit 4", flush=True)
    else:
        _archive_previous_reports(repository, output)
    execution = {"plan": None}

    def before_test(decision):
        check_cancelled(cancel_file)
        if selection is not None:
            _provenance(database, run_id, "candidate_discovery", selection)
        snapshot = output / "before-test.sqlite"
        digest = _decision_snapshot(database, snapshot)
        try:
            ranking = _rank_over_http(model, model_sha256, snapshot, digest, decision)
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            _write_new(output / "ranking.json", {
                "status": "unavailable", "run_id": run_id, "decision_sha256": decision["payload_sha256"],
                "snapshot_sha256": digest, "model_sha256": model_sha256,
                "recorded_at": _utc(), "reason": type(error).__name__,
            })
            print(f"[TestRank] classement indisponible ({type(error).__name__}). Maven poursuit.", flush=True)
            return
        check_cancelled(cancel_file)
        ranking.update({"status": "ranked", "recorded_at": _utc()})
        if _utc_ns(ranking["recorded_at"]) < _utc_ns(decision["payload"]["recorded_at"]):
            raise ValueError("Ranking receipt precedes its decision")
        _write_new(output / "ranking.json", ranking)
        print(f"[TestRank] nouvelle decision {run_id}, {len(classes)} classes", flush=True)
        for index, score in enumerate(ranking["scores"], 1):
            print(f'[TestRank] {index}. {score["classname"]} score={score["score"]}', flush=True)
        if mode == "reorder":
            try:
                execution["plan"] = compile_ordered_suite(repository, output, java_home, junit_classpath,
                                                         decision, ranking)
            except (OSError, ValueError, subprocess.SubprocessError) as error:
                _write_new(output / "order-unavailable.json", {"reason": type(error).__name__, "recorded_at": _utc()})
                print(f"[TestRank] ordre indisponible ({type(error).__name__}). Selection habituelle.", flush=True)
                return None
            _write_new(output / "applied-order.json", execution["plan"])
            print("[TestRank] mode reorder: suite JUnit 4 sequentielle", flush=True)
            return execution["plan"]

    # An explicitly supervised child must not invoke this goal recursively.
    previous_args = os.environ.get("MAVEN_ARGS")
    os.environ["MAVEN_ARGS"] = ("--offline " if offline else "") + "-Dtestrank.skip=true"
    try:
        result = run_maven_capture(
            database, repository, project, run_id, maven=maven, tests=",".join(classes),
            timeout_seconds=timeout_seconds, output_dir=output, java_home=java_home, java_max_heap_mb=512,
            record_decision=True, change_base=parent, before_test=before_test,
            **({"candidate_selection": selection} if automatic else {}),
            **({"cancel_file": cancel_file} if cancel_file is not None else {}),
        )
    finally:
        if previous_args is None:
            os.environ.pop("MAVEN_ARGS", None)
        else:
            os.environ["MAVEN_ARGS"] = previous_args
    counts = {}
    with readonly_snapshot(database) as registry:
        row = registry.execute(
            "SELECT count(o.observation_id),coalesce(sum(o.testcase_count),0),coalesce(sum(o.failures),0),"
            "coalesce(sum(o.errors),0),coalesce(sum(o.skipped),0) "
            "FROM run_reports p JOIN observations o USING(report_id) WHERE p.run_id=?", (run_id,)
        ).fetchone()
        counts = dict(zip(("observations", "tests", "failures", "errors", "skipped"), row))
    summary = {
        "run_id": run_id, "database": str(database), "status": result["status"],
        "metadata_path": str(output / (run_id + ".json")), "ranking_path": str(output / "ranking.json"),
        "model_sha256": model_sha256, "counts": counts, "runner_exit_code": result["runner_exit_code"],
        "process_exit_code": result["process_exit_code"], "collector": result.get("collector"),
        "manual_cleanup_required": result.get("manual_cleanup_required", False),
        "mode": mode, "applied_order": execution["plan"], "observed_order": None,
        "discovery": discovery,
    }
    if automatic and result["status"] == "collected":
        with readonly_snapshot(database) as registry:
            actual_classes = [row[0] for row in registry.execute(
                "SELECT o.classname FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=?",
                (run_id,))]
        summary["candidate_population_verified"] = len(actual_classes) == len(classes) and set(actual_classes) == set(classes)
        if not summary["candidate_population_verified"]:
            summary["population_verification_error"] = "XML reports do not cover every discovered candidate once"
            summary["runner_exit_code"] = 1
    if execution["plan"] is not None and not summary["manual_cleanup_required"]:
        try:
            summary["observed_order"] = verify_order(execution["plan"], result["decision"]["payload_sha256"])
            with readonly_snapshot(database) as registry:
                actual_classes = [row[0] for row in registry.execute(
                    "SELECT o.classname FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=?",
                    (run_id,))]
            if len(actual_classes) != len(classes) or set(actual_classes) != set(classes):
                raise ValueError("Ordered execution reports do not cover every candidate once")
            print("[TestRank] ordre reel verifie: " + ",".join(summary["observed_order"]), flush=True)
        except (OSError, ValueError) as error:
            summary["order_verification_error"] = str(error)
            summary["runner_exit_code"] = 1
        finally:
            try:
                remove_injected_suite(execution["plan"], repository)
            except (OSError, ValueError) as error:
                summary["suite_cleanup_error"] = str(error)
                summary["runner_exit_code"] = 1
    _write_new(output / "summary.json", summary)
    print("[TestRank] rapports " + json.dumps(counts), flush=True)
    print(f"[TestRank] preuves {output}", flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--project", required=True)
    parser.add_argument("--tests", help="Explicit class list; omitted for supported automatic discovery")
    parser.add_argument("--discovery-config-base64", help="UTF-8 merged-model contract supplied by the Maven plugin")
    parser.add_argument("--maven", type=Path, required=True)
    parser.add_argument("--java-home", type=Path, required=True)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--model-sha256", default=DEFAULT_MODEL_SHA256)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--mode", choices=("shadow", "reorder"), default="shadow")
    parser.add_argument("--junit-classpath")
    args = parser.parse_args()
    try:
        summary = capture_current(
            args.database or ROOT / ("data/processed/plugin-reorder.sqlite" if args.mode == "reorder"
                                    else "data/processed/plugin-runs.sqlite"),
            args.repository, args.project, args.tests.split(",") if args.tests is not None else None, args.maven, args.java_home,
            args.model, args.model_sha256, args.output_dir, offline=args.offline,
            mode=args.mode, junit_classpath=args.junit_classpath,
            discovery_config=json.loads(base64.b64decode(args.discovery_config_base64, validate=True).decode("utf-8"))
            if args.discovery_config_base64 is not None else None,
        )
    except (OSError, ValueError, RuntimeError, sqlite3.Error, subprocess.SubprocessError) as exc:
        parser.exit(1, f"TestRank capture failed: {exc}\n")
    return summary["runner_exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
