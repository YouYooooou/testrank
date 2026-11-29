"""Verify completed dashboard jobs against their SQLite and pre-test evidence."""

from contextlib import closing
from datetime import datetime, timezone
import argparse
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from urllib.request import ProxyHandler, build_opener
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ml.scripts.rank_tests import score_decision

PINS = {
    "data/processed/expansion/2026-11-13-model/prospective-snapshot-model-2026-11-13.sqlite": "6b9d64cc0c69ce2032eedd48e308a009e942dc16a3230b548cf7de5ff30d7f81",
    "data/processed/models/2026-11-13/logistic.json": "7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df",
    "data/processed/temporal-splits/2026-11-09-balanced/split.json": "657564601f6dff1f5ca6966142cd9493fdf64628b17faee2761bfe4072030f7b",
}


def sha(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(job, model):
    job_id = job["id"]
    require(str(UUID(job_id)) == job_id, "Unexpected job identifier")
    directory = ROOT / "data/processed/web-jobs" / job_id
    request, stored, result = (read(directory / name) for name in ("request.json", "job.json", "result.json"))
    require(job["result"] == result and job["status"] == result["status"] == stored["status"], "Persisted result differs from the HTTP result")
    require(stored["requestSha256"] == sha(directory / "request.json"), "Execution request changed")
    require(request["jobId"] == job_id and request["profile"]["id"] == job["profileId"], "Request profile differs")
    require(job["status"] in ("succeeded", "tests_failed", "cancelled") and not job["manualCleanupRequired"], "This verification expects a finalized job with confirmed cleanup")
    require(job["exitCode"] == (0 if job["status"] == "succeeded" else 130 if job["status"] == "cancelled" else 1), "Worker exit differs from its result")
    require(job["counts"] == result["counts"], "API counters differ")
    profile = request["profile"]
    lock = subprocess.check_output(["git", "--no-optional-locks", "-C", profile["repository"], "rev-parse", "--git-path", "testrank-capture.lock"], encoding="utf-8", timeout=30).strip()
    lock = Path(lock) if Path(lock).is_absolute() else Path(profile["repository"]) / lock
    require(not lock.exists(), "Repository lock remains after a confirmed completion")
    dirty = subprocess.check_output(["git", "--no-optional-locks", "-C", profile["repository"], "status", "--porcelain=v1", "--untracked-files=no"], timeout=30)
    require(not dirty, "Tracked sources changed during the job")
    run_id = result["runId"]
    evidence = {"jobId": job_id, "status": job["status"], "runId": run_id, "counts": result["counts"],
                "requestSha256": sha(directory / "request.json"), "resultSha256": sha(directory / "result.json"),
                "logSha256": sha(directory / "worker.log"), "preExecutionRankingVerified": False}
    if run_id is None:
        require(job["status"] == "cancelled" and result["counts"]["tests"] == 0, "Only a pre-launch cancellation may have no capture")
        return evidence
    database = Path(request["database"]).resolve()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        run = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        require(run is not None and run["project"] == profile["project"] and Path(run["repository"]) == Path(profile["repository"]), "Capture identifies another project")
        expected_state = "aborted" if job["status"] == "cancelled" else "finished_with_reports"
        require(run["state"] == expected_state, "Unexpected final registry state")
        rows = list(connection.execute("SELECT o.* FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=?", (run_id,)))
        counts = {"observations": len(rows), **{key: sum(row[column] for row in rows) for key, column in
                  (("tests", "testcase_count"), ("failures", "failures"), ("errors", "errors"), ("skipped", "skipped"))}}
        require(counts == result["counts"], "Registered observations differ from the result")
        if job["status"] != "cancelled":
            require(len(rows) == len(profile["classes"]) and {row["classname"] for row in rows} == set(profile["classes"]), "Every selected class must be reported once")
        require(not connection.execute("SELECT 1 FROM runs WHERE repository=? AND state='begun'", (profile["repository"],)).fetchone(), "A capture remains active after confirmed completion")
        for report in connection.execute("SELECT * FROM run_reports WHERE run_id=?", (run_id,)):
            require(sha(database.parent / report["archive_relative_path"]) == report["sha256"], "Archived XML differs from SQLite")
        output = Path(request["outputDir"]) / run_id
        metadata = read(output / (run_id + ".json"))
        require(sha(output / (run_id + ".json")) == result["evidence"]["metadataSha256"], "Capture metadata changed")
        ranking = result["ranking"]
        if ranking is not None and ranking["status"] == "ranked":
            decision = connection.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
            require(decision is not None and sha(output / "ranking.json") == result["evidence"]["rankingSha256"], "Ranking receipt changed")
            payload = json.loads(decision["payload_json"])
            require(hashlib.sha256(decision["payload_json"].encode()).hexdigest() == decision["payload_sha256"], "Decision digest differs")
            expected = score_decision(model, {"run_id": run_id, "payload_sha256": decision["payload_sha256"], "payload": payload})
            require(ranking["scores"] == expected["scores"] and ranking["order"] == expected["order"], "Saved ranking cannot be reproduced")
            require(ranking["kind"] == "pre_execution" and ranking["decisionSha256"] == decision["payload_sha256"], "Ranking identifies another decision")
            require(sha(output / "before-test.sqlite") == result["evidence"]["preTestSnapshotSha256"], "Pre-test snapshot changed")
            if metadata["process_started_at"]:
                times = [datetime.fromisoformat(value) for value in (decision["recorded_at"], ranking["recordedAt"], metadata["process_started_at"])]
                require(times[0] <= times[1] < times[2], "Ranking was not recorded before Maven tests")
            evidence["preExecutionRankingVerified"] = True
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("job_ids", nargs="+")
    parser.add_argument("--url", default="http://127.0.0.1:8091")
    args = parser.parse_args()
    require(args.url.startswith("http://127.0.0.1:") and "/" not in args.url.removeprefix("http://127.0.0.1:"), "Use a loopback API URL")
    for path, digest in PINS.items():
        require(sha(ROOT / path) == digest, "A historical input changed")
    model = read(ROOT / "data/processed/models/2026-11-13/logistic.json")
    client = build_opener(ProxyHandler({}))
    results = []
    for identifier in args.job_ids:
        require(str(UUID(identifier)) == identifier, "Invalid job ID")
        with client.open(args.url + "/api/jobs/" + identifier, timeout=10) as response:
            results.append(verify(json.load(response), model))
    with client.open(args.url + "/api/overview", timeout=10) as response:
        overview = json.load(response)
    require(overview["runCount"] == 36 and overview["testCount"] == 1438, "Historical and live captures were mixed")
    for path, digest in PINS.items():
        require(sha(ROOT / path) == digest, "A historical input changed during inspection")
    print(json.dumps({"verified": True, "verifiedAt": datetime.now(timezone.utc).isoformat(), "jobs": results,
                      "historicalInputsPreserved": PINS, "historicalRunCount": overview["runCount"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError) as error:
        raise SystemExit(f"Execution verification failed: {error}")
