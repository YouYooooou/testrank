"""Verify propagation and collection of a known, unchanged LittleProxy failure."""

from contextlib import closing
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from live_smoke import (
    DATA, GOAL, MODEL, MODEL_SHA, ROOT, SOURCE, WORK, database_connection, verified_json,
    _environment, _maven_executable, _spawn, _terminate_tree, _utc_ns, canonical_json,
    score_decision,
)
from smoke import archive_new_target, collect_reports, git, need, read, sha, write_new


HEAD = "70625387d556caf85a437fa59888f5fade14fc75"
CLASSES = ["org.littleshoot.proxy.impl.ProxyUtilsTest",
           "org.littleshoot.proxy.impl.ProxyToServerConnectionUtilsTest"]


def verify(database, run_root, repository):
    with closing(database_connection(database)) as db:
        db.execute("BEGIN")
        rows = [dict(row) for row in db.execute("SELECT * FROM runs")]
        need(len(rows) == 1, "Expected exactly one newly generated capture")
        run = rows[0]
        run_id = run["run_id"]
        directory = (run_root / run_id).resolve(strict=True)
        need(directory.parent == run_root, "Unexpected capture output path")
        summary = read(directory / "summary.json")
        need(summary["run_id"] == run_id, "Summary identifies another run")
        _, metadata = verified_json(summary["metadata_path"], directory)
        _, ranking = verified_json(summary["ranking_path"], directory)
        need(run["state"] == "finished_with_reports" and run["exit_code"] != 0
             and run["report_count"] == run["observation_count"] == 2,
             "Failed tests were not retained as a complete capture")
        need(run["repository"] == str(repository) and run["head_sha"] == HEAD
             and run["project"] == "adamfisk@LittleProxy", "Captured fixture context differs")
        need(metadata["run_id"] == run_id and metadata["status"] == "collected"
             and metadata["process_exit_code"] != 0 and metadata["process_pid"] > 0,
             "Nested Maven did not report the observed test failure")
        stored = db.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        need(stored is not None, "Decision was not recorded")
        decision = {"run_id": run_id, "payload_sha256": stored["payload_sha256"],
                    "payload": json.loads(stored["payload_json"])}
        need(canonical_json(decision) == canonical_json(metadata["decision"]), "Decision receipt differs from SQL")
        payload = decision["payload"]
        need(payload["candidate_classes"] == CLASSES
             and all(row["history_count"] == 0 for row in payload["features"])
             and not payload["history_snapshot"]["available_run_ids"], "Unexpected population or prior history")
        evidence = {row["key"]: json.loads(row["value_json"]) for row in db.execute(
            "SELECT key,value_json FROM provenance WHERE scope=?", (run_id,))}
        executor, process = evidence["executor"], evidence["process_exit"]
        applied = summary.get("applied_order")
        selector = applied["selector"] if applied else ",".join(CLASSES)
        need(executor["kind"] == "supervised_local_process" and process["exit_code"] == run["exit_code"]
             == metadata["process_exit_code"] and executor["command"] == metadata["command"]
             and "-Dtest=" + selector in executor["command"], "Supervised process evidence differs")
        need(_utc_ns(payload["recorded_at"]) <= _utc_ns(ranking["recorded_at"])
             < _utc_ns(process["started_at"]) <= _utc_ns(process["ended_at"])
             <= _utc_ns(run["observed_available_at"]), "Ranking was not saved before the test process")
        expected = score_decision(read(MODEL), decision)
        need(ranking["model_sha256"] == MODEL_SHA
             and all(ranking.get(key) == value for key, value in expected.items()), "Ranking cannot be reproduced")
        if summary["mode"] == "reorder":
            from ml.scripts.junit4_order import verify_order
            need(applied and applied == executor["applied_test_order"] == metadata["applied_test_order"]
                 and summary["observed_order"] == expected["order"] == verify_order(applied, decision["payload_sha256"]),
                 "Known failure did not retain the applied class order")
        need(sha(directory / "before-test.sqlite") == ranking["snapshot_sha256"], "Pre-test snapshot changed")
        counts = db.execute("SELECT SUM(o.testcase_count),SUM(o.failures),SUM(o.errors),SUM(o.skipped) "
                            "FROM observations o JOIN run_reports p USING(report_id)").fetchone()
        need(tuple(counts) == (8, 1, 0, 0), "Expected eight cases with one failure and no error or skip")
        for report in db.execute("SELECT * FROM run_reports"):
            archive = (database.parent / report["archive_relative_path"]).resolve(strict=True)
            need(archive.is_relative_to(database.parent) and sha(archive) == report["sha256"], "Archived XML changed")
        log = Path(metadata["log"]["path"]).resolve(strict=True)
        need(log.is_relative_to(directory) and sha(log) == metadata["log"]["sha256"], "Nested Maven log changed")
        return {"run_id": run_id, "summary": summary, "decision_sha256": decision["payload_sha256"],
                "nested_exit": run["exit_code"], "ranking": expected}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--python", type=Path, default=DATA / "tools/rank-api-venv/Scripts/python.exe")
    parser.add_argument("--run-label", default="failure-smoke-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--mode", choices=("shadow", "reorder"), default="shadow")
    args = parser.parse_args()
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", args.run_label) and 1 <= args.timeout <= 1800,
         "Invalid run label or timeout")
    maven, python = _maven_executable(args.maven), args.python.resolve(strict=True)
    environment, _, java = _environment(args.java_home, 512)
    environment.pop("MAVEN_ARGS", None)
    source = SOURCE.resolve(strict=True)
    source_head = git(source, "rev-parse", "HEAD")
    need(not git(source, "status", "--porcelain=v1") and sha(MODEL) == MODEL_SHA, "Source or model changed")
    output = (DATA / "plugin-smoke" / args.run_label).resolve()
    work_root = (WORK / args.run_label).resolve()
    repository, run_root, database = work_root / "LittleProxy", output / "runs", output / "live.sqlite"
    need(output.is_relative_to(DATA.resolve()) and work_root.parent == WORK.resolve()
         and " " not in str(repository) and not output.exists() and not work_root.exists(), "Choose new dedicated paths")
    run_root.mkdir(parents=True, exist_ok=False)
    work_root.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--no-hardlinks", "--no-checkout", str(source), str(repository)],
                   stdin=subprocess.DEVNULL, check=True, timeout=90)
    git(repository, "config", "core.autocrlf", "false")
    git(repository, "switch", "--detach", HEAD)
    need(git(repository, "rev-parse", "HEAD") == HEAD and not os.path.lexists(repository / "target"), "Unexpected fixture state")
    command = [str(maven), "--batch-mode", "--no-transfer-progress", "--offline", GOAL, "-Dstyle.color=never",
               "-Dtestrank.mode=" + args.mode,
               "-Dtestrank.python=" + str(python), "-Dtestrank.home=" + str(ROOT),
               "-Dtestrank.project=adamfisk@LittleProxy", "-Dtestrank.classes=" + ",".join(CLASSES),
               "-Dtestrank.database=" + str(database), "-Dtestrank.outputDir=" + str(run_root)]
    log = output / "failure.maven.log"
    print(f"Evidence: {output}", flush=True)
    with log.open("xb") as stream:
        process = _spawn(command, repository, environment, stream)
        try:
            exit_code = process.wait(timeout=args.timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            write_new(output / "termination.json", _terminate_tree(process))
            raise
    need(exit_code != 0, "Outer Maven must propagate the nested test failure")
    result = verify(database, run_root, repository)
    outcomes, xml = collect_reports(repository, CLASSES)
    need(sum(row["tests"] for row in outcomes.values()) == 8
         and outcomes[CLASSES[0]]["failures"] == 1 and outcomes[CLASSES[1]]["failures"] == 0
         and all(row["errors"] == row["skipped"] == 0 for row in outcomes.values()), "Unexpected Surefire outcomes")
    failed = [method["name"] for row in outcomes.values() for method in row["methods"] if method["status"] == "failure"]
    need(failed == ["testRemoveSdchEncoding"], "Observed failure differs from the known assertion")
    need(not git(repository, "status", "--porcelain=v1") and git(repository, "rev-parse", "HEAD") == HEAD
         and git(source, "rev-parse", "HEAD") == source_head and not git(source, "status", "--porcelain=v1")
         and sha(MODEL) == MODEL_SHA, "Source context changed during execution")
    result.update({"kind": "known_failure_propagation_smoke", "prediction_validation": False,
                   "verified_at": datetime.now(timezone.utc).isoformat(), "head": HEAD, "outer_exit": exit_code,
                   "outer_command": command, "outer_log": str(log), "outer_log_sha256": sha(log),
                   "java_home": str(java), "database": str(database), "outcomes": outcomes, "xml_sha256": xml,
                   "target_archive": archive_new_target(repository, work_root, output, "failure")})
    write_new(output / "results.json", result)
    print(json.dumps({"verified": True, "output": str(output), "cases": 8, "failures": 1, "outer_exit": exit_code}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Failure propagation smoke failed: {exc}")
