"""Versioned local history features and an append-only pre-execution journal.

Only the prospective registry is supported. Historical RTPTorrent labels are
never mixed into this policy. Offline audits are explicitly retrospective.
"""

from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import stat
import sys

if __package__:
    from .collect_prospective import _connect, _now, _registry_path, POLICY as COLLECTOR_POLICY
    from .target_snapshot import readonly_snapshot, file_sha256
else:
    from collect_prospective import _connect, _now, _registry_path, POLICY as COLLECTOR_POLICY
    from target_snapshot import readonly_snapshot, file_sha256


ROOT = Path(__file__).resolve().parents[2]
POLICY = "prospective-class-history-v1"
QUALIFIED_CLASS = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+\Z")
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def canonical_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def validate_classes(classes: list[str]) -> list[str]:
    if not isinstance(classes, (list, tuple)) or not 1 <= len(classes) <= 1000:
        raise ValueError("Provide between 1 and 1000 explicit qualified class names")
    if any(not isinstance(name, str) or len(name) > 500 or not QUALIFIED_CLASS.fullmatch(name) for name in classes):
        raise ValueError("Decision candidates require qualified ASCII Java class names")
    if len(set(classes)) != len(classes):
        raise ValueError("Decision candidates must be unique")
    return list(classes)


def _candidate_selection(selection: dict, classes: list[str]) -> dict:
    """Bind a supported automatic inventory to the immutable decision payload."""
    fields = {"kind", "policy_version", "candidate_classes", "manifest_path", "manifest_sha256"}
    if not isinstance(selection, dict) or set(selection) != fields:
        raise ValueError("Candidate selection requires the exact automatic-discovery reference fields")
    if (selection["kind"] != "automatic_junit4_bytecode_discovery"
            or selection["policy_version"] != "junit4-default-surefire-discovery-v1"):
        raise ValueError("Unsupported automatic candidate selection policy")
    if type(selection["candidate_classes"]) is not list or selection["candidate_classes"] != classes:
        raise ValueError("Automatic candidate selection differs from the decision candidates")
    path_value, expected = selection["manifest_path"], selection["manifest_sha256"]
    if not isinstance(path_value, str) or not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise ValueError("Candidate selection requires an absolute manifest path and SHA-256")
    path = Path(path_value)
    if not path.is_absolute() or not path.is_file():
        raise ValueError("Candidate selection manifest must be an absolute regular file without links")
    for current in (path, *path.parents):
        if current.is_symlink() or getattr(current.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("Candidate selection manifest must be an absolute regular file without links")
    before = path.stat()
    if not 0 < before.st_size <= 16 * 1024 * 1024:
        raise ValueError("Candidate selection manifest must be nonempty and at most 16 MiB")
    raw = path.read_bytes()
    after = path.stat()
    if ((before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns)
            or hashlib.sha256(raw).hexdigest() != expected):
        raise ValueError("Candidate selection manifest SHA-256 changed before the decision")
    try:
        manifest = json.loads(raw)
    except (ValueError, UnicodeError) as error:
        raise ValueError("Candidate selection manifest is not valid JSON") from error
    if (not isinstance(manifest, dict)
            or any(manifest.get(key) != selection[key] for key in ("kind", "policy_version", "candidate_classes"))):
        raise ValueError("Candidate selection manifest differs from its reference")
    # Copy the list as well: later caller mutation cannot change the returned
    # decision object independently from the JSON bytes stored in SQLite.
    return {**selection, "candidate_classes": list(classes)}


def _utc_ns(value: str) -> int:
    if not isinstance(value, str):
        raise ValueError("An explicit UTC timestamp is required")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid UTC timestamp") from None
    if stamp.tzinfo is None or stamp.utcoffset().total_seconds() != 0:
        raise ValueError("Timestamp must explicitly use UTC")
    delta = stamp - EPOCH
    return (delta.days * 86400 + delta.seconds) * 1_000_000_000 + delta.microseconds * 1000


def _begin_ns(run: dict) -> int:
    textual = _utc_ns(run["begun_at"])
    precise = run["begun_at_ns"]
    if type(precise) is not int or abs(textual - precise) > 1000:
        raise ValueError("Inconsistent stored begin timestamps")
    # The old collector serializes timestamps to microseconds. Never round a
    # cutoff forward across that resolution boundary.
    return min(textual, precise)


def _check_registry(database: sqlite3.Connection) -> None:
    if database.execute("PRAGMA user_version").fetchone()[0] != 1:
        raise ValueError("Not a supported prospective registry")
    row = database.execute("SELECT value_json FROM provenance WHERE scope='registry' AND key='policy'").fetchone()
    try:
        version = json.loads(row[0])["version"] if row else None
    except (ValueError, TypeError, KeyError):
        version = None
    if version != COLLECTOR_POLICY:
        raise ValueError("Unsupported prospective collection policy")


def _target(database: sqlite3.Connection, run_id: str) -> dict:
    row = database.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if row is None:
        raise ValueError("Target run not found")
    result = dict(row)
    _begin_ns(result)
    return result


def _observations(database: sqlite3.Connection, run_id: str, classes: set[str]) -> list[dict]:
    rows = database.execute(
        "SELECT o.*,p.run_id,p.sha256 AS report_sha256,p.source_relative_path "
        "FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? "
        "ORDER BY o.classname,o.observation_id", (run_id,))
    result = []
    for row in rows:
        value = dict(row)
        if value["classname"] not in classes:
            continue
        counts = [value[key] for key in ("testcase_count", "failures", "errors", "skipped")]
        if (any(type(count) is not int or count < 0 for count in counts)
                or counts[0] <= 0 or sum(counts[1:]) > counts[0]):
            raise ValueError("Inconsistent historical observation counts")
        duration = value["duration_seconds"]
        if duration is not None and (not isinstance(duration, (float, int)) or not math.isfinite(duration) or duration < 0):
            raise ValueError("Invalid historical class duration")
        # Preserve the entire row needed for these calculations. The archived
        # XML hash also links it to its original, more detailed evidence.
        value["testcases_sha256"] = hashlib.sha256(value.pop("testcases_json").encode("utf-8")).hexdigest()
        result.append(value)
    return result


def calculate_features(database: sqlite3.Connection, target_run_id: str, classes: list[str]) -> dict:
    """Calculate deterministically inside the caller's consistent transaction.

    This function alone cannot attest when it was invoked. record_decision()
    supplies that journal for the supervised path; audits remain retrospective.
    """
    classes = validate_classes(classes)
    _check_registry(database)
    target = _target(database, target_run_id)
    cutoff = _begin_ns(target)
    available, groups, excluded = [], [], []
    accepted = {name: [] for name in classes}
    runs = database.execute("SELECT * FROM runs WHERE project=? AND repository=? AND run_id<>? ORDER BY run_id",
                            (target["project"], target["repository"], target_run_id)).fetchall()
    for row in runs:
        run = dict(row)
        if run["state"] != "finished_with_reports":
            excluded.append({"run_id": run["run_id"], "reason": "not_finished_with_reports"})
            continue
        # A missing or malformed timestamp must not silently become a usable
        # old observation. Missing availability is explicitly excluded.
        if run["observed_available_at"] is None:
            excluded.append({"run_id": run["run_id"], "reason": "missing_availability"})
            continue
        available_ns = _utc_ns(run["observed_available_at"])
        started_ns = _begin_ns(run)
        declared_ns = _utc_ns(run["completion_declared_at"])
        if not started_ns <= declared_ns <= available_ns:
            raise ValueError("Inconsistent historical availability chronology")
        if available_ns >= cutoff:
            excluded.append({"run_id": run["run_id"], "reason": "not_strictly_before_cutoff"})
            continue
        context = {key: run[key] for key in ("run_id", "project", "repository", "head_sha", "pom_sha256",
                                             "begun_at", "observed_available_at", "exit_code", "completion_kind")}
        available.append(context)
        by_class = {name: [] for name in classes}
        for observation in _observations(database, run["run_id"], set(classes)):
            by_class[observation["classname"]].append(observation)
        for name in classes:
            observations = by_class[name]
            if not observations:
                continue
            reasons = []
            if len(observations) != 1:
                reasons.append("repeated_class_in_run")
            if all(obs["testcase_count"] - obs["skipped"] == 0 for obs in observations):
                reasons.append("no_reported_non_skipped_methods")
            group = {"run_id": run["run_id"], "classname": name,
                     "status": "review" if reasons else "eligible", "reasons": reasons,
                     "observed_available_at": run["observed_available_at"], "observations": observations}
            groups.append(group)
            if not reasons:
                observation = observations[0]
                accepted[name].append({"available_ns": available_ns, "observation": observation,
                                       "label": int(observation["failures"] > 0 or observation["errors"] > 0)})
    available.sort(key=lambda run: (_utc_ns(run["observed_available_at"]), run["run_id"]))
    groups.sort(key=lambda group: (group["run_id"], group["classname"]))
    snapshot = {"available_run_ids": [run["run_id"] for run in available], "runs": available,
                "groups": groups, "excluded_runs": excluded}
    features = []
    for name in classes:
        history = accepted[name]
        count = len(history)
        failures = sum(item["label"] for item in history)
        durations = [item["observation"]["duration_seconds"] for item in history
                     if item["observation"]["duration_seconds"] is not None]
        last_time = max((item["available_ns"] for item in history), default=None)
        latest = [item for item in history if item["available_ns"] == last_time]
        last = latest[0] if len(latest) == 1 else None
        last_failure = max((item["available_ns"] for item in history if item["label"]), default=None)
        # Divide first to avoid overflowing a finite mean of many large durations.
        mean = math.fsum(value / len(durations) for value in durations) if durations else None
        features.append({"classname": name, "history_count": count, "failed_history_count": failures,
                         "failure_rate": failures / count if count else None,
                         "duration_count": len(durations), "mean_duration_seconds": mean,
                         "last_label": last["label"] if last else None,
                         "last_duration_seconds": last["observation"]["duration_seconds"] if last else None,
                         "last_observation_ambiguous": len(latest) > 1,
                         "seconds_since_last_observation": (cutoff - last_time) / 1e9 if last_time is not None else None,
                         "seconds_since_last_failure": (cutoff - last_failure) / 1e9 if last_failure is not None else None})
    return {"schema_version": 1, "policy_version": POLICY,
            "target": {key: target[key] for key in ("run_id", "project", "repository", "head_sha", "pom_sha256")},
            "cutoff": target["begun_at"], "cutoff_ns": cutoff, "candidate_classes": classes,
            "features": features, "history_snapshot": snapshot, "history_sha256": _digest(snapshot),
            "model_used": False, "ordering_applied": False, "suite_exhaustiveness_certified": False,
            "duration_meaning": "sum of reported testcase durations, not Maven wall time"}


def _ensure_journal(database: sqlite3.Connection) -> None:
    """Add an optional extension without changing the collector's v1 tables."""
    database.execute(
        "CREATE TABLE IF NOT EXISTS decisions("
        "run_id TEXT PRIMARY KEY REFERENCES runs(run_id),schema_version INTEGER NOT NULL CHECK(schema_version=1),"
        "recorded_at TEXT NOT NULL,recorded_at_ns INTEGER NOT NULL,policy_version TEXT NOT NULL,"
        "payload_json TEXT NOT NULL,payload_sha256 TEXT NOT NULL)")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_insert_guard BEFORE INSERT ON decisions "
        "WHEN COALESCE((SELECT state FROM runs WHERE run_id=NEW.run_id),'')<>'begun' "
        "OR EXISTS(SELECT 1 FROM decisions WHERE run_id=NEW.run_id) "
        "OR EXISTS(SELECT 1 FROM provenance WHERE scope=NEW.run_id AND key IN ('executor','process_exit')) "
        "BEGIN SELECT RAISE(ABORT,'decision requires an unlaunched active run and is write-once'); END")
    for operation in ("UPDATE", "DELETE"):
        database.execute(f"CREATE TRIGGER IF NOT EXISTS decision_no_{operation.lower()} BEFORE {operation} ON decisions "
                         "BEGIN SELECT RAISE(ABORT,'decision is immutable'); END")
    # The runner's executor row is the launch intent: committed before _spawn.
    # It cannot be erased or renamed to make a late decision look early.
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_executor_update BEFORE UPDATE ON provenance "
        "WHEN (OLD.key='executor' AND EXISTS(SELECT 1 FROM decisions WHERE run_id=OLD.scope)) "
        "OR (NEW.key='executor' AND EXISTS(SELECT 1 FROM decisions WHERE run_id=NEW.scope)) "
        "BEGIN SELECT RAISE(ABORT,'decision launch intent is immutable'); END")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_executor_delete BEFORE DELETE ON provenance "
        "WHEN OLD.key='executor' AND EXISTS(SELECT 1 FROM decisions WHERE run_id=OLD.scope) "
        "BEGIN SELECT RAISE(ABORT,'decision launch intent is immutable'); END")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_executor_replace BEFORE INSERT ON provenance "
        "WHEN NEW.key='executor' AND EXISTS(SELECT 1 FROM decisions WHERE run_id=NEW.scope) "
        "AND EXISTS(SELECT 1 FROM provenance WHERE scope=NEW.scope AND key='executor') "
        "BEGIN SELECT RAISE(ABORT,'decision launch intent is write-once'); END")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_context_update BEFORE UPDATE OF "
        "run_id,project,repository,head_sha,pom_sha256,begun_at,begun_at_ns ON runs "
        "WHEN EXISTS(SELECT 1 FROM decisions WHERE run_id=OLD.run_id) "
        "BEGIN SELECT RAISE(ABORT,'decision context is immutable'); END")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_context_delete BEFORE DELETE ON runs "
        "WHEN EXISTS(SELECT 1 FROM decisions WHERE run_id=OLD.run_id) "
        "BEGIN SELECT RAISE(ABORT,'decision context cannot be removed'); END")
    database.execute(
        "CREATE TRIGGER IF NOT EXISTS decision_context_replace BEFORE INSERT ON runs "
        "WHEN EXISTS(SELECT 1 FROM decisions WHERE run_id=NEW.run_id) "
        "BEGIN SELECT RAISE(ABORT,'decision context cannot be replaced'); END")


def record_decision(database_path: Path, run_id: str, classes: list[str], *,
                    change_base: str | None = None, comparison_seed: int = 20261101,
                    candidate_selection: dict | None = None) -> dict:
    """Commit features before the supervisor writes its launch intent.

    No historical dates can be supplied. A canonical logical snapshot of the
    rows actually read is embedded and hashed, inside the same transaction.
    """
    classes = validate_classes(classes)
    path = _registry_path(database_path)
    with closing(_connect(path)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        _check_registry(database)
        target = _target(database, run_id)
        if target["state"] != "begun":
            raise ValueError("A decision requires an active, unlaunched run")
        if database.execute("SELECT 1 FROM provenance WHERE scope=? AND key IN ('executor','process_exit')", (run_id,)).fetchone():
            raise ValueError("A decision cannot be added after launch intent")
        _ensure_journal(database)
        if database.execute("SELECT 1 FROM decisions WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError("A decision already exists for this run")
        read_started_at, read_started_ns = _now()
        if read_started_ns < _begin_ns(target):
            raise ValueError("Local clock moved backwards before decision")
        payload = calculate_features(database, run_id, classes)
        if change_base is not None:
            # An independently versioned optional contract enriches new
            # decisions only; historical feature semantics and old rows stay v1.
            if __package__:
                from .comparison_plan import prepare_comparison_plan
            else:
                from comparison_plan import prepare_comparison_plan
            payload["comparison_plan"] = prepare_comparison_plan(
                Path(target["repository"]), change_base, target["head_sha"],
                target["pom_sha256"], classes, payload["features"], comparison_seed)
        selection_reference = (_candidate_selection(candidate_selection, classes)
                               if candidate_selection is not None else None)
        recorded_at, recorded_ns = _now()
        if recorded_ns < read_started_ns or abs(_utc_ns(recorded_at) - recorded_ns) > 1000:
            raise ValueError("Local clock moved backwards or is inconsistent during decision")
        payload.update({"kind": "pre_execution_feature_snapshot", "recorded_at": recorded_at,
                        "recorded_at_ns": recorded_ns, "history_read_started_at": read_started_at,
                        "history_read_completed_at": recorded_at,
                        "candidate_population_source": "explicit_pre_execution_selector",
                        "requested_selector_order": classes,
                        "ordering_meaning": "selector declaration only; Surefire execution order is not controlled"})
        if selection_reference is not None:
            payload["candidate_selection"] = selection_reference
            payload["candidate_population_source"] = "automatic_junit4_bytecode_discovery"
        payload_json = canonical_json(payload)
        digest = _digest(payload)
        database.execute("INSERT INTO decisions VALUES(?,?,?,?,?,?,?)",
                         (run_id, 1, recorded_at, recorded_ns, POLICY, payload_json, digest))
    return {"run_id": run_id, "payload_sha256": digest, "payload": payload}


def audit_history(database_path: Path, expected_sha256: str | None = None) -> dict:
    """Reconstruct old feature values; never write decisions to old runs."""
    path = Path(database_path).resolve()
    generated_at, _ = _now()
    with readonly_snapshot(path) as database:
        _check_registry(database)
        digest = file_sha256(path)
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError("Prospective snapshot does not match expected SHA-256")
        targets = [dict(row) for row in database.execute("SELECT * FROM runs WHERE state='finished_with_reports'")]
        targets.sort(key=lambda run: (_begin_ns(run), run["run_id"]))
        replays = []
        for target in targets:
            classes = [row[0] for row in database.execute(
                "SELECT DISTINCT o.classname FROM observations o JOIN run_reports p USING(report_id) "
                "WHERE p.run_id=? ORDER BY o.classname", (target["run_id"],))]
            if not classes:
                continue
            payload = calculate_features(database, target["run_id"], classes)
            payload.update({"kind": "retrospective_reconstruction",
                            "candidate_population_source": "classes_reported_after_execution",
                            "pre_execution_decision_proven": False})
            replays.append(payload)
    return {"schema_version": 1, "kind": "retrospective_feature_audit", "generated_at": generated_at,
            "policy_version": POLICY, "source": {"database": str(path), "sha256": digest},
            "pre_execution_decisions_created": 0, "training_or_evaluation": False, "replays": replays}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True, help="Closed prospective SQLite snapshot")
    parser.add_argument("--expected-sha256")
    parser.add_argument("--output", type=Path, required=True, help="New retrospective JSON; never overwritten")
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output == args.database.resolve() or output.is_relative_to((ROOT / "data/raw").resolve()):
            raise ValueError("Audit output must be separate from its source and outside data/raw")
        report = audit_history(args.database, args.expected_sha256)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Feature audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "replayed_runs": len(report["replays"]),
                      "decisions_created": 0, "training_or_evaluation": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
