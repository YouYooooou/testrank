"""Execute one backend-approved shadow capture and publish its owned results."""

from __future__ import annotations

import argparse
import codecs
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import sqlite3
import sys
from threading import Event, Thread
from uuid import UUID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from ml.scripts.junit4_order import _regular_path
from ml.scripts.prospective_features import _utc_ns, validate_classes
from ml.scripts.run_maven_capture import CaptureCancelled, check_cancelled
from ml.scripts.run_maven_ranking import DEFAULT_MODEL_SHA256, capture_current
from ml.scripts.target_snapshot import file_sha256


REQUEST_FIELDS = {"schemaVersion", "jobId", "testrankHome", "profile", "database", "outputDir", "timeoutSeconds"}
PROFILE_FIELDS = {"id", "label", "description", "project", "repository", "javaHome", "maven", "classes", "offline"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(pairs):
    document = {}
    for key, value in pairs:
        if key in document:
            raise ValueError("Duplicate JSON field")
        document[key] = value
    return document


def _json(path):
    _regular_path(path)
    _require(path.is_file() and path.stat().st_size <= 8 * 1024 * 1024, "Missing or oversized job evidence")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_object)


def _path(value):
    _require(isinstance(value, str) and Path(value).is_absolute(), "Job paths must be absolute")
    path = Path(value)
    _regular_path(path)
    return path.resolve()


def _request(request_path, job_dir, home):
    _require(request_path == job_dir / "request.json", "The worker only accepts its job request.json")
    _require(request_path.stat().st_size <= 1024 * 1024, "Job request exceeds the size limit")
    request = _json(request_path)
    _require(isinstance(request, dict) and set(request) == REQUEST_FIELDS
             and type(request["schemaVersion"]) is int and request["schemaVersion"] == 1,
             "Invalid dashboard request schema")
    _require(isinstance(request["jobId"], str) and str(UUID(request["jobId"])) == request["jobId"]
             and request["jobId"] == job_dir.name, "Job identity does not match its directory")
    _require(_path(request["testrankHome"]) == home, "The job refers to a different TestRank checkout")
    _require(_path(request["database"]) == home / "data/processed/web-runs/shadow.sqlite",
             "Dashboard jobs require the dedicated shadow registry")
    _require(_path(request["outputDir"]) == home / "data/processed/web-runs/evidence" / request["jobId"],
             "Dashboard evidence must use the dedicated output directory")
    _require(type(request["timeoutSeconds"]) is int and 1 <= request["timeoutSeconds"] <= 86400,
             "Invalid job timeout")
    profile = request["profile"]
    _require(isinstance(profile, dict) and set(profile) == PROFILE_FIELDS, "Invalid execution profile")
    for key in ("id", "label", "description", "project"):
        _require(isinstance(profile[key], str) and len(profile[key]) <= 2000, "Invalid profile text")
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", profile["id"])
             and profile["label"].strip() and profile["project"].strip() == profile["project"]
             and 1 <= len(profile["project"]) <= 200, "Invalid profile identity")
    _require(type(profile["offline"]) is bool, "Profile offline must be boolean")
    validate_classes(profile["classes"])
    for key in ("repository", "javaHome", "maven"):
        path = _path(profile[key])
        _require(path.is_file() if key == "maven" else path.is_dir(), "A configured profile path is missing")
    return request


def _empty_result(status, message):
    return {"schemaVersion": 1, "status": status, "runId": None, "message": message,
            "manualCleanupRequired": False, "summary": None,
            "counts": {"observations": 0, "tests": 0, "failures": 0, "errors": 0, "skipped": 0},
            "observations": [], "ranking": None, "decisionRecordedAt": None, "processStartedAt": None}


@contextmanager
def _mirror_maven_logs(output):
    """Stream only this job's captured Maven output, retaining the source logs."""
    _regular_path(output)
    output = output.resolve()
    stop = Event()
    offsets, decoders, failures = {}, {}, []

    def drain():
        for path in sorted(output.glob("*/*.maven.log")):
            _regular_path(path)
            _require(path.resolve().is_relative_to(output) and path.is_file(), "Unexpected Maven log path")
            position = offsets.get(path, 0)
            limit = path.stat().st_size
            _require(limit >= position, "Owned Maven log was truncated")
            decoder = decoders.setdefault(path, codecs.getincrementaldecoder("utf-8")("replace"))
            with path.open("rb") as stream:
                stream.seek(position)
                while position < limit:
                    chunk = stream.read(min(65536, limit - position))
                    if not chunk:
                        break
                    position += len(chunk)
                    sys.stdout.write(decoder.decode(chunk))
                    sys.stdout.flush()
            offsets[path] = position

    def pump():
        try:
            while not stop.wait(0.2):
                drain()
            drain()
            for decoder in decoders.values():
                sys.stdout.write(decoder.decode(b"", final=True))
            sys.stdout.flush()
        except Exception as error:
            failures.append(type(error).__name__)

    thread = Thread(target=pump, name="dashboard-maven-log-mirror", daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(timeout=5)
        _require(not thread.is_alive(), "Maven log streaming thread did not stop")
        if failures:
            print("[TestRank] miroir du journal indisponible (" + failures[0] + "). Le fichier original est conservé.", flush=True)


def _observations(connection, run_id):
    observations = []
    for stored in connection.execute(
            "SELECT o.* FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? "
            "ORDER BY o.classname,o.observation_id", (run_id,)):
        row = dict(stored)
        cases = json.loads(row["testcases_json"])
        translated = {"failure": "failed", "error": "error", "skipped": "skipped", "no_failure_reported": "passed"}
        _require(all(case.get("status") in translated for case in cases), "Unknown stored testcase status")
        observations.append({
            "classname": row["classname"], "testCount": row["testcase_count"], "failures": row["failures"],
            "errors": row["errors"], "skipped": row["skipped"], "durationSeconds": row["duration_seconds"],
            "status": "failed" if row["failures"] or row["errors"] else "skipped" if row["testcase_count"] == row["skipped"] else "passed",
            "testcases": [{"name": case["name"], "status": translated[case["status"]],
                           "durationSeconds": case["duration_seconds"]} for case in cases],
        })
    return observations


def _collected_result(request, summary):
    result = _empty_result("failed", "L’exécution n’a pas produit de résultat de tests complet.")
    result["summary"] = summary
    result["manualCleanupRequired"] = bool(summary.get("manual_cleanup_required"))
    run_id = summary["run_id"]
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", run_id), "Invalid returned capture identity")
    directory = Path(request["outputDir"]).resolve() / run_id
    metadata_path = directory / (run_id + ".json")
    ranking_path = directory / "ranking.json"
    _require(_path(summary["metadata_path"]) == metadata_path and _path(summary["ranking_path"]) == ranking_path,
             "Capture evidence does not belong to this job run")
    metadata = _json(metadata_path)
    _require(metadata["run_id"] == run_id and metadata["status"] == summary["status"], "Capture receipts disagree")
    result["evidence"] = {"metadataSha256": file_sha256(metadata_path), "rankingSha256": None,
                          "preTestSnapshotSha256": None}
    database = Path(request["database"]).resolve()
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA query_only=ON")
        connection.execute("BEGIN")
        run = connection.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run is not None:
            _require(run["project"] == request["profile"]["project"]
                     and Path(run["repository"]) == Path(request["profile"]["repository"]).resolve(), "Returned run belongs to a different profile")
            result["runId"] = run_id
            result["observations"] = _observations(connection, run_id)
        else:
            _require(metadata.get("process_pid") is None, "A launched capture has no registered run")
        decision = None if run is None else connection.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        if decision is not None:
            digest = hashlib.sha256(decision["payload_json"].encode("utf-8")).hexdigest()
            payload = json.loads(decision["payload_json"])
            _require(digest == decision["payload_sha256"] and payload["target"]["run_id"] == run_id
                     and payload["candidate_classes"] == request["profile"]["classes"], "Stored decision does not match this job")
            _require(metadata["decision"]["payload_sha256"] == digest, "Metadata decision differs from SQLite")
            result["decisionRecordedAt"] = decision["recorded_at"]
        if metadata.get("process_pid") is not None:
            result["processStartedAt"] = metadata["process_started_at"]
        if ranking_path.exists():
            ranking = _json(ranking_path)
            _require(decision is not None and ranking["run_id"] == run_id and ranking["decision_sha256"] == decision["payload_sha256"]
                     and ranking["model_sha256"] == DEFAULT_MODEL_SHA256
                     and ranking["status"] in ("ranked", "unavailable"), "Ranking identifies a different decision or model")
            snapshot = directory / "before-test.sqlite"
            _regular_path(snapshot)
            _require(file_sha256(snapshot) == ranking["snapshot_sha256"], "Pre-test snapshot digest differs")
            _require(_utc_ns(decision["recorded_at"]) <= _utc_ns(ranking["recorded_at"]), "Ranking receipt predates its decision")
            if result["processStartedAt"] is not None:
                _require(_utc_ns(ranking["recorded_at"]) < _utc_ns(result["processStartedAt"]), "Ranking was recorded after the test process started")
            order, scores = ranking.get("order", []), ranking.get("scores", [])
            if ranking["status"] == "ranked":
                _require(len(order) == len(request["profile"]["classes"]) and set(order) == set(request["profile"]["classes"])
                         and [row["classname"] for row in scores] == order, "Ranking is not a complete class permutation")
            else:
                _require(not order and not scores, "Unavailable ranking unexpectedly contains scores")
            result["ranking"] = {"kind": "pre_execution", "runId": run_id, "decisionSha256": ranking["decision_sha256"],
                                 "modelSha256": ranking["model_sha256"], "recordedAt": ranking["recorded_at"],
                                 "status": ranking["status"], "scores": scores, "order": order}
            result["evidence"].update(rankingSha256=file_sha256(ranking_path), preTestSnapshotSha256=ranking["snapshot_sha256"])
        counts = result["counts"]
        counts["observations"] = len(result["observations"])
        for key, source in (("tests", "testCount"), ("failures", "failures"), ("errors", "errors"), ("skipped", "skipped")):
            counts[key] = sum(row[source] for row in result["observations"])
        _require(counts == summary["counts"], "Job counters disagree with its registered observations")
        if result["manualCleanupRequired"]:
            result.update(status="interrupted", message="L’arrêt de tous les processus reste à confirmer avant une nouvelle exécution.")
        elif summary["status"] == "cancelled":
            _require(summary["runner_exit_code"] == 130 and (run is None or run["state"] == "aborted"),
                     "Cancellation was not confirmed and finalized")
            result.update(status="cancelled", message="Exécution annulée et processus arrêtés.")
        elif summary["status"] == "interrupted":
            result.update(status="interrupted", message="L’exécution a été interrompue.")
        elif summary["status"] == "collected" and run is not None and run["state"] == "finished_with_reports":
            complete = [row["classname"] for row in result["observations"]]
            if len(complete) != len(request["profile"]["classes"]) or set(complete) != set(request["profile"]["classes"]):
                result["message"] = "Les rapports ne couvrent pas exactement toutes les classes demandées."
            elif counts["failures"] or counts["errors"]:
                result.update(status="tests_failed", message="Les tests ont terminé et leurs échecs sont conservés.")
            elif summary["runner_exit_code"] == 0 and summary["process_exit_code"] == 0:
                result.update(status="succeeded", message="Exécution terminée et résultats collectés.")
    return result


def run_job(request_path, job_dir):
    """Publish one immutable final result for a backend-owned job directory."""
    home, job_dir = ROOT.resolve(), Path(job_dir).absolute()
    _regular_path(job_dir)
    job_dir = job_dir.resolve(strict=True)
    _require(job_dir.parent == home / "data/processed/web-jobs" and str(UUID(job_dir.name)) == job_dir.name,
             "Job directory must belong to this dashboard")
    _require(not (job_dir / "result.json").exists(), "This job already has a result")
    with (job_dir / "worker.claim").open("x", encoding="ascii") as claim:
        claim.write(str(os.getpid()) + "\n")
    result = _empty_result("failed", "La demande d’exécution est invalide.")
    summary = None
    try:
        request_path = Path(request_path).absolute()
        _regular_path(request_path)
        request = _request(request_path.resolve(strict=True), job_dir, home)
        cancel_file = job_dir / "cancel.request"
        _regular_path(cancel_file)
        check_cancelled(cancel_file)
        profile = request["profile"]
        with _mirror_maven_logs(Path(request["outputDir"])):
            summary = capture_current(
                Path(request["database"]), Path(profile["repository"]), profile["project"], profile["classes"],
                Path(profile["maven"]), Path(profile["javaHome"]),
                model=home / "data/processed/models/2026-11-13/logistic.json", model_sha256=DEFAULT_MODEL_SHA256,
                output_dir=Path(request["outputDir"]), timeout_seconds=request["timeoutSeconds"],
                offline=profile["offline"], mode="shadow", cancel_file=cancel_file,
            )
        result = _collected_result(request, summary)
    except CaptureCancelled:
        result = _empty_result("cancelled", "Exécution annulée avant le lancement des tests.")
    except (Exception, KeyboardInterrupt) as error:
        manual = bool(getattr(error, "manual_cleanup_required", False) or (summary or {}).get("manual_cleanup_required"))
        result["summary"] = summary
        result.update(status="interrupted" if manual or isinstance(error, KeyboardInterrupt) else "failed",
                      message="Préparation ou lecture des résultats impossible. " + type(error).__name__ + ": " + str(error)[:1000],
                      manualCleanupRequired=manual)
    result["finishedAt"] = datetime.now(timezone.utc).isoformat()
    pending = job_dir / "result.pending.json"
    with pending.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(pending, job_dir / "result.json")
    print("[TestRank] dashboard job " + result["status"], flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--job-dir", type=Path, required=True)
    args = parser.parse_args()
    def interrupted(signum, frame):
        raise KeyboardInterrupt("Dashboard worker termination requested")
    signal.signal(signal.SIGTERM, interrupted)
    result = run_job(args.request, args.job_dir)
    return 0 if result["status"] == "succeeded" else 130 if result["status"] == "cancelled" else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as error:
        sys.exit(f"Dashboard worker failed: {error}")
