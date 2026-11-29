"""Read fixed-commit diagnostic repeats without training or ranking tests.

Only baseline runs contribute to outcome variation. XML error types provide
timeout evidence; names, elapsed durations and process exit codes do not.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import sqlite3
import sys
import xml.etree.ElementTree as ET

if __package__:
    from .collect_prospective import MAX_REPORT_BYTES, MAX_REPORTS, MAX_TOTAL_BYTES, parse_surefire
    from .prospective_features import _begin_ns, _check_registry, _utc_ns, validate_classes
    from .target_snapshot import file_sha256, file_state, readonly_snapshot
else:
    from collect_prospective import MAX_REPORT_BYTES, MAX_REPORTS, MAX_TOTAL_BYTES, parse_surefire
    from prospective_features import _begin_ns, _check_registry, _utc_ns, validate_classes
    from target_snapshot import file_sha256, file_state, readonly_snapshot


ROOT = Path(__file__).resolve().parents[2]
POLICY = "fixed-commit-timeout-diagnostic-v1"
MODES = {"baseline", "full_stacktrace", "order_control"}
SUREFIRE_RUN_ORDERS = {"filesystem", "alphabetical", "reversealphabetical"}
STATUSES = {"no_failure_reported", "failure", "error", "skipped"}
TIMEOUT_TYPES = {"TestTimedOutException", "org.junit.runners.model.TestTimedOutException"}
MAX_PROTOCOL_BYTES = 1024 * 1024


def _json(text: str, purpose: str):
    try:
        return json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"Invalid {purpose} JSON") from exc


def _object(text: str, purpose: str) -> dict:
    value = _json(text, purpose)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a {purpose} JSON object")
    return value


def _protocol(path: Path) -> tuple[dict, str]:
    before = file_state(path)
    if path.is_symlink() or before is None or not path.is_file() or before[0] > MAX_PROTOCOL_BYTES:
        raise ValueError("Protocol must be a regular JSON file of at most 1 MiB")
    with path.open("rb") as source:
        data = source.read(MAX_PROTOCOL_BYTES + 1)
    if file_state(path) != before or len(data) != before[0]:
        raise ValueError("Protocol changed while reading")
    try:
        value = _object(data.decode("utf-8"), "protocol")
    except UnicodeDecodeError as exc:
        raise ValueError("Protocol must use UTF-8") from exc
    if type(value.get("schema_version")) is not int or value["schema_version"] != 1:
        raise ValueError("Unsupported diagnostic protocol schema")
    if value.get("kind") != "fixed_commit_timeout_diagnostic":
        raise ValueError("Unsupported diagnostic protocol kind")
    if not isinstance(value.get("project"), str) or not value["project"].strip():
        raise ValueError("Protocol requires a project")
    if not isinstance(value.get("head_sha"), str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value["head_sha"]):
        raise ValueError("Protocol requires a complete commit SHA")
    validate_classes(value.get("candidate_classes"))
    if type(value.get("method_timeout_ms")) is not int or value["method_timeout_ms"] <= 0:
        raise ValueError("Protocol requires a positive declared method_timeout_ms")
    runs = value.get("runs")
    if not isinstance(runs, list) or not 1 <= len(runs) <= 1000:
        raise ValueError("Protocol requires between 1 and 1000 planned runs")
    seen = set()
    for run in runs:
        if (not isinstance(run, dict) or not isinstance(run.get("run_id"), str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", run["run_id"])
                or not isinstance(run.get("mode"), str) or run["mode"] not in MODES or run["run_id"] in seen):
            raise ValueError("Protocol runs require unique valid IDs and supported diagnostic modes")
        full = run.get("full_test_stacktraces")
        order = run.get("surefire_run_order")
        if (type(full) is not bool or "surefire_run_order" not in run
                or (order is not None and (not isinstance(order, str) or order not in SUREFIRE_RUN_ORDERS))):
            raise ValueError("Each planned run requires explicit stacktrace and supported Surefire order settings")
        if ((run["mode"] == "baseline" and (full or order is not None))
                or (run["mode"] == "full_stacktrace" and (not full or order is not None))
                or (run["mode"] == "order_control" and order is None)):
            raise ValueError("Planned diagnostic mode conflicts with its stacktrace/order settings")
        seen.add(run["run_id"])
    return value, hashlib.sha256(data).hexdigest()


def _provenance(database: sqlite3.Connection, run: dict, planned: dict, classes: list[str]) -> dict:
    evidence = {row["key"]: _object(row["value_json"], "process evidence") for row in database.execute(
        "SELECT key,value_json FROM provenance WHERE scope=? AND key IN ('executor','process_exit')", (run["run_id"],))}
    executor, process = evidence.get("executor"), evidence.get("process_exit")
    if not executor or executor.get("kind") != "supervised_local_process" or not process:
        raise ValueError(f"Run {run['run_id']} has no supervised process evidence")
    if planned["mode"] == "baseline" and executor.get("phase_instrumentation") is not None:
        raise ValueError("A phase-instrumented diagnostic cannot be counted as an ordinary baseline")
    full, order = planned["full_test_stacktraces"], planned["surefire_run_order"]
    if (type(executor.get("full_test_stacktraces")) is not bool
            or "surefire_run_order" not in executor
            or executor["full_test_stacktraces"] != full or executor["surefire_run_order"] != order):
        raise ValueError(f"Run {run['run_id']} executor settings differ from the planned diagnostic mode")
    command = executor.get("command")
    expected = ["--batch-mode", "--no-transfer-progress", "test", "-DfailIfNoTests=true",
                "-Dsurefire.failIfNoSpecifiedTests=true", "-Dtest=" + ",".join(classes)]
    if full:
        expected.append("-DtrimStackTrace=false")
    if order is not None:
        expected.append("-Dsurefire.runOrder=" + order)
    # This protocol targets the fixed-argument local runner. An exact tail also
    # rejects duplicate selectors, alternate property spellings/overrides and
    # extra goals, instead of inferring an effective command after the fact.
    if (not isinstance(command, list) or not command or any(not isinstance(arg, str) for arg in command)
            or not command[0].strip() or command[1:] != expected):
        raise ValueError(f"Run {run['run_id']} command differs from the fixed planned test selector/settings")
    start, end = _utc_ns(process.get("started_at")), _utc_ns(process.get("ended_at"))
    observed, declared = _utc_ns(run["observed_available_at"]), _utc_ns(run["completion_declared_at"])
    if not _begin_ns(run) <= start <= end <= declared <= observed:
        raise ValueError(f"Run {run['run_id']} has inconsistent process chronology")
    if type(process.get("exit_code")) is not int or process["exit_code"] != run["exit_code"]:
        raise ValueError(f"Run {run['run_id']} has inconsistent process exit evidence")
    return {"started_at": process["started_at"], "ended_at": process["ended_at"], "exit_code": process["exit_code"],
            "full_test_stacktraces": full, "surefire_run_order": order, "command": command,
            "recorded_mode_and_command_verified": True}


def _archive(database_path: Path, report: dict) -> bytes:
    relative = report["archive_relative_path"]
    if (not isinstance(relative, str) or not relative or "\\" in relative
            or Path(relative).is_absolute() or PureWindowsPath(relative).drive or ".." in Path(relative).parts):
        raise ValueError("Archived XML path must stay inside the snapshot directory")
    root = database_path.parent
    path = root / relative
    current = root
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("Archived XML cannot use symlinks")
    if not path.resolve().is_relative_to(root) or not path.is_file():
        raise ValueError(f"Archived XML is missing or outside the snapshot: {relative}")
    before = file_state(path)
    if (type(report["bytes"]) is not int or not 0 <= report["bytes"] <= MAX_REPORT_BYTES
            or before[0] != report["bytes"]):
        raise ValueError("Archived XML size differs from its recorded size or exceeds its limit")
    with path.open("rb") as source:
        data = source.read(MAX_REPORT_BYTES + 1)
    if file_state(path) != before or len(data) != report["bytes"]:
        raise ValueError("Archived XML changed while reading")
    if hashlib.sha256(data).hexdigest() != report["sha256"]:
        raise ValueError("Archived XML SHA-256 does not match its recorded evidence")
    return data


def _tag(node) -> str:
    return node.tag.rsplit("}", 1)[-1]


def _xml(data: bytes) -> tuple[list[dict], dict]:
    # Reuse the collector's UTF-8, size, DTD/entity, counter and retry checks
    # before parsing error-type attributes from the same verified bytes.
    try:
        parsed = parse_surefire(data)
        root = ET.fromstring(data.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError, ET.ParseError) as exc:
        raise ValueError(f"Invalid archived Surefire XML: {exc}") from exc
    error_types = defaultdict(list)
    for suite_index, suite in enumerate(node for node in root.iter() if _tag(node) == "testsuite"):
        for case in suite:
            if _tag(case) != "testcase":
                continue
            errors = [child for child in case if _tag(child) == "error"]
            if len(errors) > 1:
                raise ValueError("A testcase has several error elements; timeout evidence is ambiguous")
            error_types[(suite_index, (case.get("classname") or "").strip())].append(
                errors[0].get("type") if errors else None)
    return parsed, error_types


def _cases(text: str) -> list[dict]:
    cases = _json(text, "testcases")
    if not isinstance(cases, list):
        raise ValueError("Stored testcases must be a JSON list")
    for case in cases:
        if (not isinstance(case, dict) or not isinstance(case.get("status"), str) or case["status"] not in STATUSES
                or "name" not in case or "duration_seconds" not in case):
            raise ValueError("Invalid stored method observation")
        duration = case["duration_seconds"]
        if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or duration < 0):
            raise ValueError("Invalid stored method duration")
    return cases


def _methods(database: sqlite3.Connection, path: Path, run: dict) -> tuple[list[dict], list[dict]]:
    reports = [dict(row) for row in database.execute(
        "SELECT * FROM run_reports WHERE run_id=? ORDER BY ordinal,report_id", (run["run_id"],))]
    if len(reports) != run["report_count"] or len(reports) > MAX_REPORTS:
        raise ValueError("Recorded report count differs from the run evidence")
    if any(type(report["bytes"]) is not int or not 0 <= report["bytes"] <= MAX_REPORT_BYTES for report in reports):
        raise ValueError("Invalid recorded XML size")
    if sum(report["bytes"] for report in reports) > MAX_TOTAL_BYTES:
        raise ValueError("Run XML evidence exceeds the total size limit")
    observations, methods = [], []
    for report in reports:
        parsed, types = _xml(_archive(path, report))
        source = {(item["suite_index"], item["classname"]): item for item in parsed}
        stored = [dict(row) for row in database.execute(
            "SELECT * FROM observations WHERE report_id=? ORDER BY suite_index,classname", (report["report_id"],))]
        if {(item["suite_index"], item["classname"]) for item in stored} != set(source):
            raise ValueError("Archived XML classes differ from the stored observations")
        for row in stored:
            key = (row["suite_index"], row["classname"])
            original, cases = source[key], _cases(row["testcases_json"])
            counts = {"testcase_count": len(cases), **{
                column: sum(case["status"] == status for case in cases)
                for column, status in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped"))}}
            if any(type(row[column]) is not int or row[column] != value for column, value in counts.items()):
                raise ValueError("Stored class counters differ from method JSON")
            if any(row[column] != original[column] for column in counts):
                raise ValueError("Stored class counters differ from archived XML")
            normalized = [{field: case[field] for field in ("name", "status", "duration_seconds")} for case in cases]
            if normalized != original["testcases"]:
                raise ValueError("Stored method JSON differs from archived XML")
            actual_duration = original["duration_seconds"]
            if row["duration_seconds"] is not None and (type(row["duration_seconds"]) not in (int, float)
                    or not math.isfinite(row["duration_seconds"]) or row["duration_seconds"] < 0):
                raise ValueError("Invalid stored class duration")
            if (row["duration_seconds"] is None) != (actual_duration is None):
                raise ValueError("Stored class duration differs from archived XML")
            if actual_duration is not None and not math.isclose(row["duration_seconds"], actual_duration, rel_tol=1e-12, abs_tol=1e-12):
                raise ValueError("Stored class duration differs from archived XML")
            observations.append(row)
            for case, error_type in zip(cases, types[key]):
                methods.append({"classname": row["classname"], "name": case["name"],
                                "status": case["status"], "duration_seconds": case["duration_seconds"],
                                "timeout": case["status"] == "error" and error_type in TIMEOUT_TYPES,
                                "error_type": error_type,
                                "report_sha256": report["sha256"], "observation_id": row["observation_id"]})
    if len(observations) != run["observation_count"]:
        raise ValueError("Recorded observation count differs from the run evidence")
    return observations, methods


def _result(database: sqlite3.Connection, path: Path, planned: dict, run: dict | None, classes: list[str]) -> dict:
    result = {"run_id": planned["run_id"], "mode": planned["mode"], "status": "not_evaluable",
              "state": run["state"] if run else None, "counts": None, "methods": []}
    if run is None:
        result["reason"] = "run_not_found"
        return result
    result["head_sha"], result["repository"] = run["head_sha"], run["repository"]
    if run["state"] != "finished_with_reports":
        result["reason"] = "run_not_finished_with_reports"
        return result
    result["process"] = _provenance(database, run, planned, classes)
    observations, methods = _methods(database, path, run)
    grouped = defaultdict(list)
    for observation in observations:
        grouped[observation["classname"]].append(observation)
    result["methods"] = methods
    result["counts"] = {"classes": len(observations), "methods": len(methods), **{
        column: sum(row[column] for row in observations) for column in ("failures", "errors", "skipped")}}
    coverage = {"missing": [name for name in classes if name not in grouped],
                "unexpected": sorted(set(grouped) - set(classes)),
                "repeated": [name for name in classes if len(grouped.get(name, [])) > 1],
                "all_skipped": [name for name in classes if grouped.get(name) and
                                all(row["testcase_count"] == row["skipped"] for row in grouped[name])]}
    result["coverage"] = coverage
    identities = Counter((method["classname"], method["name"]) for method in methods)
    result["method_coverage"] = {
        "unnamed": [{"classname": method["classname"], "name": method["name"]} for method in methods
                    if not isinstance(method["name"], str) or not method["name"].strip()],
        "repeated": [{"classname": key[0], "name": key[1], "occurrences": count}
                     for key, count in identities.items() if count > 1]}
    if any(coverage.values()):
        result["reason"] = "incomplete_or_ambiguous_class_population"
    elif any(result["method_coverage"].values()):
        result["reason"] = "ambiguous_method_identity"
    else:
        result["status"] = "complete"
    return result


def _variability(results: list[dict]) -> dict:
    planned = [run["run_id"] for run in results if run["mode"] == "baseline"]
    complete = [run for run in results if run["mode"] == "baseline" and run["status"] == "complete"]
    grouped = defaultdict(list)
    for run in complete:
        for method in run["methods"]:
            grouped[(method["classname"], method["name"])].append((run["run_id"], method))
    methods = []
    for (classname, name), values in sorted(grouped.items()):
        statuses = sorted({method["status"] for _, method in values})
        observed_runs = {run_id for run_id, _ in values}
        missing = [run_id for run_id in planned if run_id not in observed_runs]
        methods.append({"classname": classname, "name": name, "observations": len(values),
                        "expected_run_count": len(planned), "observed_run_ids": [run_id for run_id, _ in values],
                        "missing_run_ids": missing, "coverage_complete": not missing,
                        "observed_statuses": statuses, "outcome_variation": len(statuses) > 1,
                        "timeout_count": sum(method["timeout"] for _, method in values)})
    complete_ids = [run["run_id"] for run in complete]
    return {"planned_run_ids": planned, "complete_run_ids": complete_ids,
            "excluded_run_ids": [run_id for run_id in planned if run_id not in complete_ids], "methods": methods}


def audit_repeats(database_path: Path, protocol_path: Path, expected_sha256: str | None = None) -> dict:
    path, protocol_path = Path(database_path).resolve(), Path(protocol_path).resolve()
    protocol, protocol_hash = _protocol(protocol_path)
    if expected_sha256 is not None and (not isinstance(expected_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256)):
        raise ValueError("Expected database SHA-256 must be complete lowercase hexadecimal")
    with readonly_snapshot(path) as database:
        _check_registry(database)
        database_hash = file_sha256(path)
        if expected_sha256 is not None and expected_sha256 != database_hash:
            raise ValueError("Diagnostic database does not match expected SHA-256")
        repository, results = None, []
        for planned in protocol["runs"]:
            row = database.execute("SELECT * FROM runs WHERE run_id=?", (planned["run_id"],)).fetchone()
            run = dict(row) if row is not None else None
            if run is not None:
                if run["project"] != protocol["project"] or run["head_sha"] != protocol["head_sha"]:
                    raise ValueError(f"Run {run['run_id']} differs from the protocol project or commit")
                if repository is not None and run["repository"] != repository:
                    raise ValueError("Planned diagnostic runs use different repositories")
                repository = run["repository"]
            results.append(_result(database, path, planned, run, protocol["candidate_classes"]))
    if file_sha256(path) != database_hash or file_sha256(protocol_path) != protocol_hash:
        raise ValueError("Diagnostic database or protocol changed during audit")
    instrumented = [run for run in results if run["mode"] != "baseline"]
    return {"schema_version": 1, "kind": "fixed_commit_timeout_diagnostic_audit", "policy_version": POLICY,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source": {"database": str(path), "sha256": database_hash},
            "protocol": {"path": str(protocol_path), "sha256": protocol_hash, "specification": protocol},
            "repository": repository, "runs": results, "baseline_variability": _variability(results),
            "instrumentation": {"run_ids": [run["run_id"] for run in instrumented],
                                "modes": sorted({run["mode"] for run in instrumented}), "included_in_variability": False},
            "training_or_ranking": False, "model_used": False,
            "limits": [
                "Only complete baseline runs contribute observed method statuses; missing results are never invented.",
                "outcome_variation compares normalized status strings only: a timeout and another error both have status error; it is not proof of a flaky test, defect, or stability.",
                "Timeout flags require a TestTimedOutException error type in hash-verified archived XML.",
                "Recorded executor settings and command match the planned modes; they do not alone certify actual Surefire class order or the effective method_timeout_ms threshold.",
                "Instrumentation and order-control runs are reported separately and never pooled with baseline repeats.",
                "Reported method durations are not Maven/CI wall time; this diagnostic measures no ranking benefit.",
                "Pre-execution decisions are not required or used by this diagnostic; the full environment and suite exhaustiveness remain uncertified.",
            ]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if output in (args.database.resolve(), args.protocol.resolve()) or output.is_relative_to((ROOT / "data/raw").resolve()):
            raise ValueError("Audit output must be separate from its sources and outside data/raw")
        report = audit_repeats(args.database, args.protocol, args.expected_sha256)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\n") as destination:
            json.dump(report, destination, ensure_ascii=False, indent=2, allow_nan=False)
            destination.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Timeout repeat audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "runs": len(report["runs"]),
                      "complete_baselines": len(report["baseline_variability"]["complete_run_ids"]),
                      "training_or_ranking": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
