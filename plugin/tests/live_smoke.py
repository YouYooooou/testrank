"""Verify two fresh Maven plugin captures and their progressive test history."""

from contextlib import closing
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys

from smoke import archive_new_target, collect_reports, git, need, read, sha, write_new

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ml.scripts.evaluate_comparisons import evaluate_run
from ml.scripts.prospective_features import canonical_json, _utc_ns
from ml.scripts.rank_tests import score_decision
from ml.scripts.run_maven_capture import _environment, _maven_executable, _spawn, _terminate_tree


DATA = ROOT / "data/processed"
SOURCE = Path("C:/testrank-workspaces/2026-11-13-model/LittleProxy")
WORK = Path("C:/testrank-workspaces")
HEAD = "070e6c11574ebd1b0c2edb5f87421664d8b8db18"
GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run"
MODEL = DATA / "models/2026-11-13/logistic.json"
MODEL_SHA = "7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df"
CLASSES = [
    "org.littleshoot.proxy.impl.ProxyUtilsTest",
    "org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest",
    "org.littleshoot.proxy.ProxyHeadersTest",
    "org.littleshoot.proxy.StopProxyTest",
]


def database_connection(path):
    need(path.is_file(), f"Capture registry missing: {path}")
    connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def verified_json(path, directory):
    path = Path(path).resolve(strict=True)
    need(path.is_relative_to(directory) and path.is_file(), "Receipt path leaves this capture directory")
    return path, read(path)


def verify_capture(database, run_root, repository, previous_ids, index):
    with closing(database_connection(database)) as connection:
        connection.execute("BEGIN")
        rows = [dict(row) for row in connection.execute("SELECT * FROM runs ORDER BY begun_at_ns,run_id")]
        ids = {row["run_id"] for row in rows}
        new = ids - previous_ids
        need(len(rows) == index + 1 and len(new) == 1 and previous_ids < ids,
             "Expected exactly one additional capture from this invocation")
        run_id = new.pop()
        run = next(row for row in rows if row["run_id"] == run_id)
        directory = (run_root / run_id).resolve(strict=True)
        need(directory.parent == run_root, "Unexpected per-run output directory")
        summary = read(directory / "summary.json")
        need(summary["run_id"] == run_id, "Summary identifies another capture")
        metadata_path, metadata = verified_json(summary["metadata_path"], directory)
        ranking_path, ranking = verified_json(summary["ranking_path"], directory)
        need(metadata["run_id"] == run_id and metadata["status"] == "collected"
             and metadata["process_exit_code"] == 0 and metadata["process_pid"] > 0,
             "The bridge did not collect a successful supervised Maven process")
        need(Path(metadata["cwd"]).resolve() == repository and run["repository"] == str(repository)
             and run["project"] == "adamfisk@LittleProxy" and run["head_sha"] == HEAD,
             "Captured repository, project or revision differs from this fixture")
        need(run["state"] == "finished_with_reports" and run["exit_code"] == 0
             and run["report_count"] == run["observation_count"] == 4,
             "Incomplete registered capture")
        stored = connection.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        need(stored is not None, "Pre-execution decision missing")
        decision = {"run_id": run_id, "payload_sha256": stored["payload_sha256"],
                    "payload": json.loads(stored["payload_json"])}
        need(canonical_json(metadata["decision"]) == canonical_json(decision),
             "Runner receipt differs from the registered decision")
        payload = decision["payload"]
        need(payload["candidate_classes"] == CLASSES
             and [row["classname"] for row in payload["features"]] == CLASSES,
             "Decision candidate population differs from the fixture")
        need(all(row["history_count"] == index for row in payload["features"]),
             "Expected zero historical observations, then one per class")
        need(set(payload["history_snapshot"]["available_run_ids"]) == previous_ids,
             "History includes foreign or unavailable captures")
        evidence = {row["key"]: json.loads(row["value_json"]) for row in connection.execute(
            "SELECT key,value_json FROM provenance WHERE scope=?", (run_id,))}
        executor, process = evidence["executor"], evidence["process_exit"]
        need(executor["kind"] == "supervised_local_process" and process["exit_code"] == 0,
             "Supervised launch and observed process exit evidence missing")
        command = executor["command"]
        need(command == metadata["command"] and "test" in command
             and "-Dtest=" + ",".join(CLASSES) in command
             and GOAL not in command and not any(value.startswith("-Dsurefire.runOrder=") for value in command),
             "Unexpected nested Maven command or ordering control")
        need(_utc_ns(payload["recorded_at"]) <= _utc_ns(ranking["recorded_at"])
             < _utc_ns(process["started_at"]) <= _utc_ns(process["ended_at"])
             <= _utc_ns(run["observed_available_at"]), "Ranking was not saved before the real test process")
        need(metadata["process_started_at"] == process["started_at"]
             and metadata["process_ended_at"] == process["ended_at"], "Process timestamps disagree")
        need(ranking["model_sha256"] == MODEL_SHA, "Unexpected scoring model")
        expected = score_decision(read(MODEL), decision)
        need(all(ranking.get(key) == value for key, value in expected.items()), "Stored ranking cannot be reproduced")
        snapshot = directory / "before-test.sqlite"
        need(sha(snapshot) == ranking["snapshot_sha256"], "Pre-test snapshot digest mismatch")
        with closing(database_connection(snapshot)) as before:
            early = before.execute("SELECT state FROM runs WHERE run_id=?", (run_id,)).fetchone()
            need(early is not None and early["state"] == "begun", "Pre-test snapshot was taken after collection")
            early_decision = before.execute("SELECT payload_sha256 FROM decisions WHERE run_id=?", (run_id,)).fetchone()
            need(early_decision is not None and early_decision[0] == decision["payload_sha256"],
                 "Pre-test snapshot does not contain the scored decision")
        result = evaluate_run(connection, run_id)
        need(result["status"] == "evaluated" and not result["detection_metrics_available"],
             "Expected four complete passing class outcomes")
        counts = connection.execute(
            "SELECT SUM(o.testcase_count),SUM(o.failures),SUM(o.errors),SUM(o.skipped) "
            "FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=?", (run_id,)).fetchone()
        need(tuple(counts) == (11, 0, 0, 0), "Expected eleven passing cases with none skipped")
        for report in connection.execute("SELECT * FROM run_reports WHERE run_id=?", (run_id,)):
            archive = (database.parent / report["archive_relative_path"]).resolve(strict=True)
            need(archive.is_relative_to(database.parent) and sha(archive) == report["sha256"]
                 and archive.stat().st_size == report["bytes"], "Archived XML differs from registered evidence")
        log = Path(metadata["log"]["path"]).resolve(strict=True)
        need(log.is_relative_to(directory) and sha(log) == metadata["log"]["sha256"], "Supervised Maven log changed")
        return {"run_id": run_id, "history_count_per_class": index, "cases": 11,
                "decision_sha256": decision["payload_sha256"], "metadata_path": str(metadata_path),
                "ranking_path": str(ranking_path), "ranking": expected, "summary": summary}, ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--python", type=Path, default=DATA / "tools/rank-api-venv/Scripts/python.exe")
    parser.add_argument("--run-label", default="live-smoke-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    parser.add_argument("--timeout", type=int, default=600, help="Maximum seconds per outer Maven invocation")
    parser.add_argument("--online", action="store_true", help="Allow outer Maven dependency downloads")
    args = parser.parse_args()
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", args.run_label) and 1 <= args.timeout <= 1800,
         "Invalid run label or timeout")
    maven = _maven_executable(args.maven)
    python = args.python.resolve(strict=True)
    environment, _, java = _environment(args.java_home, 512)
    environment.pop("MAVEN_ARGS", None)
    source = SOURCE.resolve(strict=True)
    source_head = git(source, "rev-parse", "HEAD")
    need(not git(source, "status", "--porcelain=v1") and sha(MODEL) == MODEL_SHA,
         "Source checkout or frozen model changed")
    output = (DATA / "plugin-smoke" / args.run_label).resolve()
    work_root = (WORK / args.run_label).resolve()
    repository = work_root / "LittleProxy"
    need(output.is_relative_to(DATA.resolve()) and work_root.parent == WORK.resolve()
         and " " not in str(repository) and not output.exists() and not work_root.exists(),
         "Choose new dedicated output and workspace paths")
    output.mkdir(parents=True, exist_ok=False)
    work_root.mkdir(parents=True, exist_ok=False)
    run_root = output / "runs"
    run_root.mkdir()
    database = output / "live.sqlite"
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--no-hardlinks", "--no-checkout",
                    str(source), str(repository)], stdin=subprocess.DEVNULL, check=True, timeout=90)
    git(repository, "config", "core.autocrlf", "false")
    git(repository, "switch", "--detach", HEAD)
    need(git(repository, "rev-parse", "HEAD") == HEAD, "Fixture revision differs")
    print(f"Evidence: {output}", flush=True)
    captures, previous_ids = [], set()
    for index in range(2):
        label = f"capture-{index + 1:02d}"
        need((index > 0 or not os.path.lexists(repository / "target")) and not git(repository, "status", "--porcelain=v1"),
             "Execution clone is not clean before invocation")
        command = [str(maven), "--batch-mode", "--no-transfer-progress"]
        if not args.online:
            command.append("--offline")
        command += [GOAL, "-Dstyle.color=never", "-Dtestrank.python=" + str(python),
                    "-Dtestrank.home=" + str(ROOT), "-Dtestrank.project=adamfisk@LittleProxy",
                    "-Dtestrank.classes=" + ",".join(CLASSES), "-Dtestrank.database=" + str(database),
                    "-Dtestrank.outputDir=" + str(run_root)]
        log = output / (label + ".maven.log")
        with log.open("xb") as stream:
            process = _spawn(command, repository, environment, stream)
            try:
                exit_code = process.wait(timeout=args.timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                write_new(output / (label + "-termination.json"), _terminate_tree(process))
                raise
        need(exit_code == 0, f"Maven goal exited {exit_code}; see {log}")
        capture, previous_ids = verify_capture(database, run_root, repository, previous_ids, index)
        outcomes, xml = collect_reports(repository, CLASSES)
        need(sum(row["tests"] for row in outcomes.values()) == 11
             and all(row["failures"] == row["errors"] == row["skipped"] == 0 for row in outcomes.values()),
             "Working-tree XML does not contain eleven passing cases")
        need(git(repository, "rev-parse", "HEAD") == HEAD and not git(repository, "status", "--porcelain=v1"),
             "Maven changed the fixture checkout")
        capture.update({"outer_command": command, "outer_exit": exit_code, "outer_log": str(log),
                        "outer_log_sha256": sha(log), "outcomes": outcomes, "xml_sha256": xml,
                        "target_archive": archive_new_target(repository, work_root, output, label) if index else None})
        write_new(output / (label + ".json"), capture)
        captures.append(capture)
        print(json.dumps({"run_id": capture["run_id"], "history": index, "cases": 11}), flush=True)
    need(git(source, "rev-parse", "HEAD") == source_head and not git(source, "status", "--porcelain=v1")
         and sha(MODEL) == MODEL_SHA, "A source artifact changed during the smoke")
    second_directory = Path(captures[1]["ranking_path"]).parent
    for filename, digest in captures[0]["xml_sha256"].items():
        need(sha(second_directory / "previous-surefire-reports" / filename) == digest,
             "Prior XML was not archived automatically before the second capture")
    result = {"kind": "fresh_maven_plugin_supervised_smoke", "verified_at": datetime.now(timezone.utc).isoformat(),
              "head": HEAD, "repository": str(repository), "database": str(database), "java_home": str(java),
              "candidate_classes": CLASSES, "captures": captures, "total_cases": 22,
              "model_sha256": MODEL_SHA, "database_sha256": sha(database)}
    write_new(output / "results.json", result)
    print(json.dumps({"verified": True, "output": str(output), "captures": 2, "cases": 22}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
        sys.exit(f"Live plugin smoke failed: {exc}")
