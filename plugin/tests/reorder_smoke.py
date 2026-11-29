"""Verify two real JUnit4 rankings with progressive history in a fresh registry."""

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

from live_smoke import (
    CLASSES, DATA, HEAD, MODEL, MODEL_SHA, ROOT, SOURCE, WORK,
    database_connection, verified_json,
)
from smoke import archive_new_target, git, need, read, sha, write_new

from ml.scripts.collect_prospective import parse_surefire
from ml.scripts.prospective_features import canonical_json, _utc_ns
from ml.scripts.qualify_prospective import qualify_snapshot
from ml.scripts.rank_tests import score_decision
from ml.scripts.run_maven_capture import _environment, _maven_executable, _spawn, _terminate_tree


GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run"
SELECTOR = "io.testrank.generated.TestRankOrderedTests"
SHADOW = DATA / "plugin-smoke/rank-report-smoke-20261114/results.json"


def shadow_reference(path):
    document = read(path)
    need(document["commit"] == HEAD and document["candidate_classes"] == CLASSES
         and document["model_sha256"] == MODEL_SHA, "Historical shadow fixture differs")
    scenario = document["scenarios"][0]
    log = Path(scenario["log"]).resolve(strict=True)
    need(sha(log) == scenario["log_sha256"], "Historical shadow log changed")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", log.read_text(encoding="utf-8", errors="replace"))
    order = re.findall(r"^(?:\[INFO\]\s+)?Running ([\w.$]+)\s*$", text, re.M)
    need(order == scenario["surefire_running_order"] and len(order) == 4 and set(order) == set(CLASSES),
         "Historical shadow order is not confirmed by its Maven log")
    return {"results_path": str(path), "results_sha256": sha(path), "log_path": str(log),
            "log_sha256": sha(log), "order": order,
            "comparison_meaning": "archived shadow execution at the same commit; no new paired shadow run"}


def verify_trace(plan, directory, repository, process):
    evidence = plan["evidence"]
    trace = Path(evidence["trace_path"]).resolve(strict=True)
    need(trace.is_relative_to(directory) and trace.is_file(), "Order trace leaves this capture")
    entries = [line.split("\t") for line in trace.read_text(encoding="utf-8").splitlines()]
    need(len(entries) == 2 * len(CLASSES) and all(len(row) == 5 for row in entries), "Incomplete class event trace")
    observed, times = [], []
    for index, classname in enumerate(plan["order"], 1):
        start, end = entries[2 * (index - 1):2 * index]
        need(start[:4] == ["class_start", str(index), classname, plan["decision_sha256"]]
             and end[:4] == ["class_end", str(index), classname, plan["decision_sha256"]],
             "Observed class dispatch differs from the pre-test ranking")
        need(start[4].isdigit() and end[4].isdigit(), "Invalid trace timestamp")
        times.extend((int(start[4]), int(end[4])))
        observed.append(start[2])
    need(times == sorted(times)
         and _utc_ns(process["started_at"]) // 1_000_000 <= times[0]
         and times[-1] <= (_utc_ns(process["ended_at"]) + 999_999) // 1_000_000,
         "Class events leave the supervised process interval")
    artifacts = []
    for kind in ("source_files", "class_files"):
        need(isinstance(evidence[kind], list) and evidence[kind], "Runner source or bytecode manifest is missing")
        for entry in evidence[kind]:
            path = Path(entry["path"]).resolve(strict=True)
            need(path.is_relative_to(directory) or path.is_relative_to(repository / "target"),
                 "Runner artifact leaves this capture or generated target")
            need(path.is_file() and sha(path) == entry["sha256"], "Injected runner artifact changed")
            if "injected_path" in entry:
                injected = Path(entry["injected_path"]).resolve()
                need(injected.is_relative_to(repository / "target/test-classes") and not injected.exists(),
                     "Generated runner was not removed after execution")
            artifacts.append({"path": str(path), "sha256": entry["sha256"]})
    compiler_log = evidence["compiler_log"]
    path = Path(compiler_log["path"]).resolve(strict=True)
    need(path.is_relative_to(directory) and sha(path) == compiler_log["sha256"], "Compiler evidence changed")
    return {"path": str(trace), "sha256": sha(trace), "observed_order": observed, "artifacts": artifacts}


def verify_capture(database, run_root, repository, previous_ids, index):
    with closing(database_connection(database)) as connection:
        connection.execute("BEGIN")
        need(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
             and not connection.execute("PRAGMA foreign_key_check").fetchall(), "Capture database is inconsistent")
        runs = [dict(row) for row in connection.execute("SELECT * FROM runs ORDER BY begun_at_ns,run_id")]
        ids = {row["run_id"] for row in runs}
        need(len(runs) == index + 1 and len(ids - previous_ids) == 1 and previous_ids < ids,
             "Expected exactly one additional run")
        run_id = (ids - previous_ids).pop()
        run = next(row for row in runs if row["run_id"] == run_id)
        directory = (run_root / run_id).resolve(strict=True)
        need(directory.parent == run_root, "Unexpected run directory")
        summary = read(directory / "summary.json")
        metadata_path, metadata = verified_json(summary["metadata_path"], directory)
        ranking_path, ranking = verified_json(summary["ranking_path"], directory)
        need(summary["run_id"] == metadata["run_id"] == ranking["run_id"] == run_id,
             "Capture receipts disagree about identity")
        need(run["repository"] == str(repository) and run["head_sha"] == HEAD
             and run["project"] == "adamfisk@LittleProxy" and run["state"] == "finished_with_reports"
             and run["exit_code"] == metadata["process_exit_code"] == summary["runner_exit_code"] == 0
             and metadata["status"] == summary["status"] == "collected", "Successful capture missing")
        stored = connection.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        need(stored is not None, "Decision is absent")
        decision = {"run_id": run_id, "payload_sha256": stored["payload_sha256"],
                    "payload": json.loads(stored["payload_json"])}
        need(canonical_json(decision) == canonical_json(metadata["decision"]), "Decision receipt differs from SQL")
        payload = decision["payload"]
        need(payload["candidate_classes"] == CLASSES
             and [row["classname"] for row in payload["features"]] == CLASSES
             and all(row["history_count"] == index for row in payload["features"])
             and set(payload["history_snapshot"]["available_run_ids"]) == previous_ids,
             "Expected the original candidates with history zero, then one")
        expected = score_decision(read(MODEL), decision)
        need(ranking["status"] == "ranked" and ranking["model_sha256"] == MODEL_SHA
             and all(ranking.get(key) == value for key, value in expected.items()), "Recorded scores cannot be reproduced")
        provenance = {row["key"]: json.loads(row["value_json"]) for row in connection.execute(
            "SELECT key,value_json FROM provenance WHERE scope=?", (run_id,))}
        executor, process = provenance["executor"], provenance["process_exit"]
        plan = summary["applied_order"]
        need(plan["kind"] == "junit4-suite-v1" and plan["selector"] == SELECTOR
             and plan["run_id"] == run_id and plan["decision_sha256"] == decision["payload_sha256"]
             and plan["candidate_classes"] == CLASSES and plan["order"] == ranking["order"]
             and plan == metadata["applied_test_order"] == executor["applied_test_order"],
             "Applied order provenance differs from the sealed ranking")
        command = executor["command"]
        need(command == metadata["command"] and executor["kind"] == "supervised_local_process"
             and "test" in command and "-Dtest=" + SELECTOR in command and GOAL not in command,
             "The supervised process did not select the ordered JUnit suite")
        need(_utc_ns(payload["recorded_at"]) <= _utc_ns(ranking["recorded_at"])
             < _utc_ns(process["started_at"]) <= _utc_ns(process["ended_at"])
             <= _utc_ns(run["observed_available_at"]), "Ranking was recorded after execution began")
        snapshot = directory / "before-test.sqlite"
        need(sha(snapshot) == ranking["snapshot_sha256"], "Pre-test snapshot changed")
        with closing(database_connection(snapshot)) as before:
            need(before.execute("SELECT state FROM runs WHERE run_id=?", (run_id,)).fetchone()[0] == "begun"
                 and before.execute("SELECT payload_sha256 FROM decisions WHERE run_id=?", (run_id,)).fetchone()[0]
                 == decision["payload_sha256"]
                 and not before.execute("SELECT 1 FROM provenance WHERE scope=? AND key='executor'", (run_id,)).fetchone(),
                 "Snapshot was not taken before launch intent")
        trace = verify_trace(plan, directory, repository, process)
        need(summary["observed_order"] == trace["observed_order"] == ranking["order"],
             "Summary observed order differs from the actual class events")
        reports = list(connection.execute("SELECT * FROM run_reports WHERE run_id=?", (run_id,)))
        need(run["report_count"] == len(reports) and 1 <= len(reports) <= len(CLASSES)
             and run["observation_count"] == len(CLASSES),
             "Expected one to four XML reports containing four distinct original classes")
        observations, xml = [], {}
        for report in reports:
            archive = (database.parent / report["archive_relative_path"]).resolve(strict=True)
            need(archive.is_relative_to(database.parent) and sha(archive) == report["sha256"]
                 and archive.stat().st_size == report["bytes"], "Archived XML changed")
            current = repository / report["source_relative_path"]
            need(current.resolve().is_relative_to(repository / "target") and sha(current) == report["sha256"]
                 and current.name not in xml, "Working-tree XML differs from the collector archive")
            xml[current.name] = report["sha256"]
            parsed = parse_surefire(archive.read_bytes())
            stored_rows = list(connection.execute("SELECT * FROM observations WHERE report_id=?", (report["report_id"],)))
            saved = {(row["suite_index"], row["classname"]): dict(row) for row in stored_rows}
            need(len(stored_rows) == len(saved) == len(parsed), "XML observation population differs from SQL")
            for observation in parsed:
                row = saved.get((observation["suite_index"], observation["classname"]))
                need(row is not None and all(row[key] == observation[key] for key in (
                    "testcase_count", "failures", "errors", "skipped", "duration_seconds"))
                    and json.loads(row["testcases_json"]) == observation["testcases"],
                    "Registered methods differ from suite XML")
            observations.extend(parsed)
        need(len(observations) == 4 and {row["classname"] for row in observations} == set(CLASSES)
             and sum(row["testcase_count"] for row in observations) == 11
             and all(row["failures"] == row["errors"] == row["skipped"] == 0 for row in observations),
             "Suite XML does not contain exactly the eleven expected passing cases")
        log = Path(metadata["log"]["path"]).resolve(strict=True)
        need(log.is_relative_to(directory) and sha(log) == metadata["log"]["sha256"], "Supervised Maven log changed")
        return {"run_id": run_id, "history_count_per_class": index, "cases": 11, "summary": summary,
                "ranking": expected, "metadata_path": str(metadata_path), "ranking_path": str(ranking_path),
                "trace": trace, "xml_sha256": xml}, ids


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--python", type=Path, default=DATA / "tools/rank-api-venv/Scripts/python.exe")
    parser.add_argument("--run-label", default="reorder-smoke-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--online", action="store_true", help="Allow Maven dependency downloads")
    args = parser.parse_args()
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", args.run_label) and 1 <= args.timeout <= 1800,
         "Invalid run label or timeout")
    maven, python = _maven_executable(args.maven), args.python.resolve(strict=True)
    environment, _, java = _environment(args.java_home, 512)
    environment.pop("MAVEN_ARGS", None)
    source = SOURCE.resolve(strict=True)
    source_head = git(source, "rev-parse", "HEAD")
    need(not git(source, "status", "--porcelain=v1") and sha(MODEL) == MODEL_SHA, "Source or model changed")
    shadow = shadow_reference(SHADOW)
    output = (DATA / "plugin-smoke" / args.run_label).resolve()
    work_root = (WORK / args.run_label).resolve()
    repository, run_root, database = work_root / "LittleProxy", output / "runs", output / "reorder.sqlite"
    need(output.is_relative_to(DATA.resolve()) and work_root.parent == WORK.resolve()
         and " " not in str(repository) and not output.exists() and not work_root.exists(), "Choose new dedicated paths")
    run_root.mkdir(parents=True, exist_ok=False)
    work_root.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--no-hardlinks", "--no-checkout", str(source), str(repository)],
                   stdin=subprocess.DEVNULL, check=True, timeout=90)
    git(repository, "config", "core.autocrlf", "false")
    git(repository, "switch", "--detach", HEAD)
    need(git(repository, "rev-parse", "HEAD") == HEAD, "Fixture revision differs")
    pins = {relative: sha(repository / relative) for relative in ["pom.xml", *[
        "src/test/java/" + classname.replace(".", "/") + ".java" for classname in CLASSES]]}
    write_new(output / "plan.json", {"goal": GOAL, "mode": "reorder", "commit": HEAD, "model_sha256": MODEL_SHA,
              "candidate_classes": CLASSES, "capture_count": 2, "history_policy": "progressive_within_dedicated_reorder_registry",
              "source_sha256": pins, "historical_shadow_reference": shadow})
    print(f"Evidence: {output}", flush=True)
    captures, previous_ids = [], set()
    for index in range(2):
        label = f"capture-{index + 1:02d}"
        need(not git(repository, "status", "--porcelain=v1"), "Execution checkout is not clean")
        command = [str(maven), "--batch-mode", "--no-transfer-progress"]
        if not args.online:
            command.append("--offline")
        command += [GOAL, "-Dstyle.color=never", "-Dtestrank.mode=reorder", "-Dtestrank.python=" + str(python),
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
        need(git(repository, "rev-parse", "HEAD") == HEAD and not git(repository, "status", "--porcelain=v1")
             and all(sha(repository / relative) == expected for relative, expected in pins.items()), "Fixture source changed")
        capture.update({"outer_command": command, "outer_exit": exit_code, "outer_log": str(log), "outer_log_sha256": sha(log)})
        write_new(output / (label + ".json"), capture)
        captures.append(capture)
        print(json.dumps({"run_id": capture["run_id"], "history": index, "observed_order": capture["trace"]["observed_order"]}), flush=True)
    need(any(capture["trace"]["observed_order"] != shadow["order"] for capture in captures),
         "The integration fixture did not demonstrate a changed class dispatch order")
    qualification = qualify_snapshot(database, sha(database))
    need(len(qualification["records"]) == 8 and all(not row["eligible_for_future_dataset"]
         and any(reason == "model_order_applied" or reason.endswith(":model_order_applied")
                 for reason in row["reasons"]) for row in qualification["records"]),
         "Ordered runs leaked into the ordinary training population")
    write_new(output / "qualification.json", qualification)
    archive = archive_new_target(repository, work_root, output, "final")
    need(git(source, "rev-parse", "HEAD") == source_head and not git(source, "status", "--porcelain=v1")
         and sha(MODEL) == MODEL_SHA, "An original artifact changed")
    second_directory = Path(captures[1]["ranking_path"]).parent
    for filename, digest in captures[0]["xml_sha256"].items():
        need(sha(second_directory / "previous-surefire-reports" / filename) == digest, "Previous suite XML was not archived")
    result = {"kind": "applied_junit4_model_order_smoke", "verified_at": datetime.now(timezone.utc).isoformat(),
              "head": HEAD, "repository": str(repository), "database": str(database), "database_sha256": sha(database),
              "java_home": str(java), "model_sha256": MODEL_SHA, "candidate_classes": CLASSES,
              "historical_shadow_reference": shadow, "captures": captures, "total_cases": 22,
              "final_target_archive": archive, "ordinary_training_rows_added": 0}
    write_new(output / "results.json", result)
    print(json.dumps({"verified": True, "output": str(output), "captures": 2, "cases": 22}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as exc:
        sys.exit(f"Reorder plugin smoke failed: {exc}")
