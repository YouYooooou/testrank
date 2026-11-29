"""Simulate only comparison orders recorded before a supervised local test run.

This is not an observed Surefire order, a wall-clock benchmark, or an ML model
evaluation. Incomplete populations and runs without failures have no detection
metrics; distinct-fault APFD is never inferred from class outcomes.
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
import sys

if __package__:
    from .prospective_features import canonical_json, validate_classes, _check_registry, _target, _utc_ns, _begin_ns
    from .target_snapshot import readonly_snapshot, file_sha256
else:
    from prospective_features import canonical_json, validate_classes, _check_registry, _target, _utc_ns, _begin_ns
    from target_snapshot import readonly_snapshot, file_sha256


ROOT = Path(__file__).resolve().parents[2]
POLICY = "recorded-class-order-simulation-v1"
PLAN_POLICY = "local-comparison-plan-v1"
ORDER_NAMES = ("selector_declared", "random_seeded", "history_failure_first",
               "short_history_duration_first", "changed_name_proximity_first")


def _permutation(order: list[str], classes: list[str]) -> None:
    if (not isinstance(order, list) or len(order) != len(classes)
            or any(not isinstance(name, str) for name in order)
            or len(set(order)) != len(order) or set(order) != set(classes)):
        raise ValueError("Each order must contain the entire candidate population exactly once")


def _outcome(value: dict) -> None:
    if not isinstance(value, dict) or type(value.get("failed")) is not bool or "duration_seconds" not in value:
        raise ValueError("An outcome requires an explicit boolean failed value and duration (or NULL)")
    duration = value.get("duration_seconds")
    if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0):
        raise ValueError("Outcome duration must be finite, nonnegative or NULL")


def evaluate_order(order: list[str], outcomes: dict) -> dict:
    if not isinstance(outcomes, dict) or not outcomes:
        raise ValueError("Provide a nonempty complete outcome population")
    validate_classes(list(outcomes))
    _permutation(order, list(outcomes))
    for value in outcomes.values():
        _outcome(value)
    failed_count = sum(value["failed"] for value in outcomes.values())
    found, first, recall = 0, None, {}
    for rank, name in enumerate(order, 1):
        if outcomes[name]["failed"]:
            found += 1
            if first is None:
                first = rank
        recall[str(rank)] = found / failed_count if failed_count else None
    prefix = None
    if first is not None:
        durations = [outcomes[name]["duration_seconds"] for name in order[:first]]
        if all(value is not None for value in durations):
            try:
                total = math.fsum(durations)
                prefix = total if math.isfinite(total) else None
            except OverflowError:
                pass
    return {"kind": "sequential_simulation", "class_count": len(order),
            "failed_class_count": failed_count, "recall_at_k": recall,
            "first_failing_class_rank": first,
            "reported_duration_prefix_to_first_failure_seconds": prefix}


def _json_object(value: str, purpose: str) -> dict:
    try:
        result = json.loads(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {purpose} JSON") from None
    if not isinstance(result, dict):
        raise ValueError(f"Expected a {purpose} JSON object")
    return result


def _decision(database: sqlite3.Connection, run: dict) -> dict | None:
    if not database.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decisions'").fetchone():
        return None
    row = database.execute("SELECT * FROM decisions WHERE run_id=?", (run["run_id"],)).fetchone()
    if row is None:
        return None
    payload = _json_object(row["payload_json"], "decision")
    if hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest() != row["payload_sha256"]:
        raise ValueError("Stored decision SHA-256 does not match its payload")
    if payload.get("comparison_plan") is None:
        return None
    if row["schema_version"] != 1 or payload.get("kind") != "pre_execution_feature_snapshot":
        raise ValueError("Unsupported pre-execution decision")
    expected = {key: run[key] for key in ("run_id", "project", "repository", "head_sha", "pom_sha256")}
    if payload.get("target") != expected or payload.get("cutoff") != run["begun_at"] or payload.get("cutoff_ns") != _begin_ns(run):
        raise ValueError("Decision context differs from the target run")
    if (payload.get("recorded_at") != row["recorded_at"]
            or payload.get("recorded_at_ns") != row["recorded_at_ns"]
            or abs(_utc_ns(row["recorded_at"]) - row["recorded_at_ns"]) > 1000
            or row["recorded_at_ns"] < _begin_ns(run)):
        raise ValueError("Decision recording timestamps are inconsistent")
    return payload


def evaluate_run(database: sqlite3.Connection, run_id: str) -> dict:
    _check_registry(database)
    run = _target(database, run_id)
    result = {"run_id": run_id, "policy_version": POLICY, "status": "not_evaluable",
              "ordering_applied": False, "model_used": False,
              "actual_execution_order_measured": False, "metrics": {},
              "apfd": None, "apfd_reason": "distinct_fault_mapping_absent"}
    payload = _decision(database, run)
    if payload is None:
        result["reason"] = "no_pre_execution_comparison_plan"
        return result
    classes = validate_classes(payload.get("candidate_classes"))
    plan = payload["comparison_plan"]
    if not isinstance(plan, dict) or plan.get("policy_version") != PLAN_POLICY:
        raise ValueError("Unsupported recorded comparison plan")
    if type(plan.get("seed")) is not int or not 0 <= plan["seed"] < 2**63:
        raise ValueError("Invalid recorded comparison seed")
    change = plan.get("change")
    if not isinstance(change, dict):
        raise ValueError("Missing recorded Git change")
    recorded_change = {key: value for key, value in change.items() if key != "snapshot_sha256"}
    if hashlib.sha256(canonical_json(recorded_change).encode("utf-8")).hexdigest() != change.get("snapshot_sha256"):
        raise ValueError("Recorded Git change SHA-256 does not match its snapshot")
    if (change.get("head_sha") != run["head_sha"] or change.get("base_meaning") != "exact_first_parent"
            or not isinstance(change.get("base_sha"), str)
            or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", change["base_sha"])):
        raise ValueError("Recorded Git change context differs from the run")
    if hashlib.sha256(canonical_json(payload.get("history_snapshot")).encode("utf-8")).hexdigest() != payload.get("history_sha256"):
        raise ValueError("Recorded history SHA-256 does not match its snapshot")
    orders = plan.get("orders")
    if not isinstance(orders, dict) or set(orders) != set(ORDER_NAMES):
        raise ValueError("A supported plan requires all five recorded orders")
    for order in orders.values():
        _permutation(order, classes)
    if orders["selector_declared"] != classes:
        raise ValueError("Declared order differs from the recorded candidate selector")
    if (payload.get("model_used") is not False or payload.get("ordering_applied") is not False
            or plan.get("model_used") is not False or plan.get("ordering_applied") is not False):
        raise ValueError("This simulator only supports unapplied, model-free comparison plans")
    result["orders"] = orders
    result["decision_sha256"] = database.execute(
        "SELECT payload_sha256 FROM decisions WHERE run_id=?", (run_id,)).fetchone()[0]
    if run["state"] != "finished_with_reports":
        result["reason"] = "run_not_finished_with_reports"
        return result
    provenance = {row["key"]: _json_object(row["value_json"], "executor evidence")
                  for row in database.execute("SELECT * FROM provenance WHERE scope=? AND key IN ('executor','process_exit')", (run_id,))}
    executor, exit_evidence = provenance.get("executor"), provenance.get("process_exit")
    if not executor or executor.get("kind") != "supervised_local_process" or not exit_evidence:
        raise ValueError("Recorded orders require supervised process evidence")
    if executor.get("phase_instrumentation") is not None:
        result.update({"reason": "phase_instrumented_diagnostic", "ordering_applied": None})
        return result
    if executor.get("applied_test_order") is not None:
        result.update({"reason": "model_order_applied", "ordering_applied": True, "model_used": True})
        return result
    if executor.get("surefire_run_order") is not None:
        result.update({"reason": "explicit_surefire_order_control", "ordering_applied": None,
                       "surefire_run_order_requested": executor["surefire_run_order"]})
        return result
    start, end = _utc_ns(exit_evidence.get("started_at")), _utc_ns(exit_evidence.get("ended_at"))
    if _utc_ns(payload["recorded_at"]) >= start or not start <= end <= _utc_ns(run["observed_available_at"]):
        raise ValueError("Orders were not recorded before the supervised run and result reception")
    if exit_evidence.get("exit_code") != run["exit_code"]:
        raise ValueError("Process exit evidence differs from the collected run")
    grouped = {}
    rows = database.execute(
        "SELECT o.* FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? "
        "ORDER BY o.observation_id", (run_id,))
    for row in rows:
        observation = dict(row)
        counts = [observation[key] for key in ("testcase_count", "failures", "errors", "skipped")]
        if (any(type(value) is not int or value < 0 for value in counts)
                or counts[0] <= 0 or sum(counts[1:]) > counts[0]):
            raise ValueError("Inconsistent class outcome counts")
        _outcome({"failed": bool(counts[1] or counts[2]), "duration_seconds": observation["duration_seconds"]})
        grouped.setdefault(observation["classname"], []).append(observation)
    coverage = {
        "missing": [name for name in classes if name not in grouped],
        "unexpected": sorted(set(grouped) - set(classes)),
        "repeated": [name for name in classes if len(grouped.get(name, [])) > 1],
        "all_skipped": [name for name in classes if grouped.get(name) and
                        all(value["testcase_count"] == value["skipped"] for value in grouped[name])],
    }
    result["coverage"] = coverage
    if any(coverage.values()):
        result["reason"] = "incomplete_or_ambiguous_population"
        return result
    outcomes = {name: {"failed": bool(grouped[name][0]["failures"] or grouped[name][0]["errors"]),
                       "duration_seconds": grouped[name][0]["duration_seconds"]} for name in classes}
    result.update({"status": "evaluated", "coverage_complete": True, "outcomes": outcomes,
                   "detection_metrics_available": any(value["failed"] for value in outcomes.values()),
                   "metrics": {name: evaluate_order(order, outcomes) for name, order in orders.items()}})
    result["limits"] = [
        "Recorded alternative orders are simulations; Surefire execution order was not controlled.",
        "Summed XML testcase durations have no certified fixture coverage and are not Maven/CI wall-clock time or measured speedup.",
        "Simulation reuses observed outcomes and durations under an unverified order-invariance assumption; changing order may change results.",
        "No distinct-fault mapping and no trained model are evaluated.",
    ]
    return result


def audit_comparisons(database_path: Path, expected_sha256: str | None = None) -> dict:
    path = Path(database_path).resolve()
    with readonly_snapshot(path) as database:
        _check_registry(database)
        digest = file_sha256(path)
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError("Comparison snapshot does not match expected SHA-256")
        runs = database.execute("SELECT run_id FROM runs ORDER BY begun_at,run_id").fetchall()
        evaluations = [evaluate_run(database, row[0]) for row in runs]
    return {"schema_version": 1, "policy_version": POLICY,
            "generated_at": datetime.now(timezone.utc).isoformat(), "kind": "recorded_order_simulation",
            "source": {"database": str(path), "sha256": digest}, "evaluations": evaluations,
            "complete_populations": sum(value["status"] == "evaluated" for value in evaluations),
            "predictive_model_evaluated": False, "actual_execution_order_measured": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output == args.database.resolve() or output.is_relative_to((ROOT / "data/raw").resolve()):
            raise ValueError("Output must be separate from the database and outside data/raw")
        report = audit_comparisons(args.database, args.expected_sha256)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\n") as stream:
            json.dump(report, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Comparison audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "complete_populations": report["complete_populations"],
                      "predictive_model_evaluated": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
