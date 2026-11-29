"""Audit diagnostic JVM phase events without changing XML outcomes or training data.

An exit records a normal return only. Missing exits remain censored intervals;
neither a late body return nor a short phase can turn a JUnit error into success.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from statistics import median
import sys

if __package__:
    from .audit_timeout_repeats import audit_repeats
    from .target_snapshot import file_sha256, file_state
else:
    from audit_timeout_repeats import audit_repeats
    from target_snapshot import file_sha256, file_state


ROOT = Path(__file__).resolve().parents[2]
DIRECT_CLASS = "org.littleshoot.proxy.DirectRequestTest"
METHODS = (
    "testAnswerBadRequestInsteadOfEndlessLoop",
    "testAnswerFromFilterShouldBeServed",
    "testHttpsShouldCancelConnection",
    "testAllowRequestToOriginServerWithOverride",
)
PHASES = (
    "proxy_start", "hostname", "http", "http_client_build", "http_execute",
    "http_consume", "http_client_close",
)
EVENT_PHASES = {"method_enter", "method_return"} | {
    name + suffix for name in PHASES for suffix in ("_enter", "_exit")
}
MAX_EVENT_FILE_BYTES = 16 * 1024 * 1024
MAX_EVENTS = 100_000
MAX_TRANSFORMATIONS = 128
SHA256 = re.compile(r"[0-9a-f]{64}")
CLASSNAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)+")
RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}")
EVENT_FILENAME = re.compile(r"events-([1-9][0-9]*)\.json")


def _integer(value, purpose: str, minimum: int, maximum: int) -> int:
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError(f"Invalid {purpose}")
    return value


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"Non-finite JSON number: {value}")


def _no_symlinks(path: Path) -> None:
    for component in (path, *path.parents):
        if component.is_symlink():
            raise ValueError("Phase evidence cannot use symlinks")


def _phase_result(durations: list[int], enters: int, open_count: int) -> dict:
    return {
        "observed": enters > 0,
        "enter_count": enters,
        "durations_ns": durations,
        "open_count": open_count,
        # A missing phase is not a zero-duration phase. Completed subintervals
        # of a censored phase are retained, but are not its complete cost.
        "sample_ns": sum(durations) if enters and not open_count else None,
    }


def parse_events(path: Path, expected_sha256: str | None = None) -> dict:
    """Read one bounded, hashable JVM event document and reconstruct invocations.

    Raw nanoTime values are signed Java longs. Only differences within the same
    invocation are used; they are neither wall-clock dates nor CI timestamps.
    """
    path = Path(path).absolute()
    _no_symlinks(path)
    if expected_sha256 is not None and (
        not isinstance(expected_sha256, str) or not SHA256.fullmatch(expected_sha256)
    ):
        raise ValueError("Expected event SHA-256 must be complete lowercase hexadecimal")
    before = file_state(path)
    if before is None or not path.is_file() or before[0] > MAX_EVENT_FILE_BYTES:
        raise ValueError("Phase events must be a regular JSON file of at most 16 MiB")
    with path.open("rb") as source:
        data = source.read(MAX_EVENT_FILE_BYTES + 1)
    if file_state(path) != before or len(data) != before[0]:
        raise ValueError("Phase events changed while reading")
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise ValueError("Phase event SHA-256 does not match its expected evidence")
    try:
        document = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object,
                              parse_constant=_invalid_constant)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Phase events must contain valid UTF-8 JSON") from exc
    if (not isinstance(document, dict)
            or type(document.get("schema_version")) is not int
            or document["schema_version"] != 1
            or document.get("kind") != "testrank-phase-events"):
        raise ValueError("Unsupported phase event schema")
    pid = _integer(document.get("pid"), "JVM pid", 1, (1 << 63) - 1)
    filename = EVENT_FILENAME.fullmatch(path.name)
    if not filename or int(filename.group(1)) != pid:
        raise ValueError("Phase event filename must match its JVM pid")
    dropped = _integer(document.get("dropped_events"), "dropped_events", 0, (1 << 63) - 1)
    errors = document.get("instrumentation_errors")
    if (not isinstance(errors, list) or len(errors) > 1024
            or any(not isinstance(error, str) or not error or len(error) > 4096 for error in errors)):
        raise ValueError("Invalid instrumentation_errors")
    transformations = document.get("transformations")
    if not isinstance(transformations, list) or len(transformations) > MAX_TRANSFORMATIONS:
        raise ValueError("Invalid transformation inventory")
    seen_classes = set()
    for transformation in transformations:
        if (not isinstance(transformation, dict)
                or not isinstance(transformation.get("classname"), str)
                or not CLASSNAME.fullmatch(transformation["classname"])
                or transformation["classname"] in seen_classes
                or any(not isinstance(transformation.get(key), str)
                       or not SHA256.fullmatch(transformation[key])
                       for key in ("input_sha256", "output_sha256"))):
            raise ValueError("Invalid or ambiguous transformed-class evidence")
        seen_classes.add(transformation["classname"])
    events = document.get("events")
    if not isinstance(events, list) or len(events) > MAX_EVENTS:
        raise ValueError("Invalid or excessive phase event population")
    if events and not transformations:
        raise ValueError("Phase events require transformed-class evidence")

    invocations = {}
    last_sequence = 0
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("Invalid phase event")
        sequence = _integer(event.get("sequence"), "event sequence", 1, (1 << 63) - 1)
        if sequence <= last_sequence:
            raise ValueError("Event sequences must be unique and strictly increasing")
        last_sequence = sequence
        nano = _integer(event.get("nano_time"), "nano_time", -(1 << 63), (1 << 63) - 1)
        thread = _integer(event.get("thread_id"), "thread_id", 1, (1 << 63) - 1)
        token, raw_method, phase = event.get("invocation_id"), event.get("method"), event.get("phase")
        if not isinstance(token, str) or not token or len(token) > 256:
            raise ValueError("Invalid invocation_id")
        if not isinstance(raw_method, str):
            raise ValueError("Invalid method identity")
        name = raw_method.removeprefix(DIRECT_CLASS + ".")
        if name not in METHODS or not isinstance(phase, str) or phase not in EVENT_PHASES:
            raise ValueError("Unexpected method or phase identity")
        if token not in invocations:
            if phase != "method_enter":
                raise ValueError("Each invocation must begin with method_enter")
            invocations[token] = {
                "invocation_id": token, "name": name, "raw_method": raw_method,
                "thread_id": thread, "method_enter_ns": nano, "method_return_ns": None,
                "last_nano_time": nano, "stacks": defaultdict(list),
                "durations": defaultdict(list), "enters": defaultdict(int),
            }
            continue
        invocation = invocations[token]
        if invocation["thread_id"] != thread or invocation["raw_method"] != raw_method:
            raise ValueError("An invocation must retain its method and body thread")
        if nano < invocation["last_nano_time"]:
            raise ValueError("Invocation time moved backwards; phase duration would be negative")
        invocation["last_nano_time"] = nano
        if invocation["method_return_ns"] is not None:
            raise ValueError("Invocation event occurs after method_return")
        if phase == "method_enter":
            raise ValueError("An invocation has several method_enter events")
        if phase == "method_return":
            invocation["method_return_ns"] = nano
            continue
        prefix, direction = phase.rsplit("_", 1)
        if direction == "enter":
            invocation["stacks"][prefix].append(nano)
            invocation["enters"][prefix] += 1
        else:
            if not invocation["stacks"][prefix]:
                raise ValueError("Phase exit has no matching enter")
            start = invocation["stacks"][prefix].pop()
            invocation["durations"][prefix].append(nano - start)

    reconstructed = []
    for invocation in invocations.values():
        returned = invocation["method_return_ns"]
        reconstructed.append({
            "invocation_id": invocation["invocation_id"], "name": invocation["name"],
            "thread_id": invocation["thread_id"],
            "method_enter_ns": invocation["method_enter_ns"], "method_return_ns": returned,
            "body_complete": returned is not None,
            "body_ns": None if returned is None else returned - invocation["method_enter_ns"],
            "phases": {phase: _phase_result(invocation["durations"][phase],
                                               invocation["enters"][phase],
                                               len(invocation["stacks"][phase])) for phase in PHASES},
        })
    return {
        "source": {"path": str(path), "sha256": digest, "bytes": len(data)},
        "pid": pid, "transformations": transformations, "event_count": len(events),
        "dropped_events": dropped, "instrumentation_errors": errors,
        "health_reasons": (["dropped_events"] if dropped else [])
                          + (["instrumentation_errors"] if errors else []),
        "invocations": reconstructed,
    }


def _event_files(directory: Path) -> list[Path]:
    _no_symlinks(directory)
    if not directory.exists():
        return []
    if not directory.is_dir():
        raise ValueError("Each run requires a phase event directory")
    entries = list(directory.iterdir())
    if len(entries) > 1024:
        raise ValueError("Excessive phase event directory inventory")
    candidates = []
    for path in entries:
        if path.name.startswith("events-") and path.suffix == ".json":
            if not EVENT_FILENAME.fullmatch(path.name):
                raise ValueError("Invalid phase event filename")
            _no_symlinks(path)
            candidates.append(path)
    return sorted(candidates)


def _empty_method(name: str, xml: dict | None) -> dict:
    return {
        "name": name, "xml_status": xml["status"] if xml else None,
        "timeout": xml["timeout"] if xml else None,
        "xml_duration_seconds": xml["duration_seconds"] if xml else None,
        "xml_error_type": xml.get("error_type") if xml else None,
        "body_complete": False, "body_ns": None, "invocation_count": 0,
        "phases": {phase: _phase_result([], 0, 0) for phase in PHASES},
    }


def _summary(runs: list[dict], context: str, phase: str, method: str | None = None) -> dict:
    samples, censored, absent, excluded, intervals, open_intervals = [], 0, 0, 0, 0, 0
    expected = 0
    for run in runs:
        if run["phase_context"] != context:
            continue
        for observation in run["methods"]:
            if method is not None and observation["name"] != method:
                continue
            expected += 1
            if run["status"] != "complete":
                excluded += 1
                continue
            if phase == "body":
                observed = observation["invocation_count"] == 1
                opened = int(observed and not observation["body_complete"])
                values = [] if observation["body_ns"] is None else [observation["body_ns"]]
                value = observation["body_ns"]
            else:
                detail = observation["phases"][phase]
                observed, opened, values, value = (detail["observed"], detail["open_count"],
                                                   detail["durations_ns"], detail["sample_ns"])
            intervals += len(values)
            open_intervals += opened
            if opened:
                censored += 1
            elif not observed:
                absent += 1
            elif value is not None:
                samples.append({"run_id": run["run_id"], "name": observation["name"],
                                "value_ns": value, "completed_intervals": len(values)})
    return {
        "expected_method_observations": expected,
        "sample_count": len(samples), "censored_count": censored, "absent_count": absent,
        "not_evaluable_count": excluded, "completed_interval_count": intervals,
        "open_interval_count": open_intervals,
        "median_ns": median([sample["value_ns"] for sample in samples]) if samples else None,
        "samples": samples,
    }


def audit_phases(database_path: Path, protocol_path: Path, events_root: Path,
                 expected_sha256: str | None = None) -> dict:
    """Join strict phase evidence with independently hash-verified XML outcomes."""
    database_path, protocol_path = Path(database_path).resolve(), Path(protocol_path).resolve()
    events_root = Path(events_root).absolute()
    _no_symlinks(events_root)
    if events_root.exists() and not events_root.is_dir():
        raise ValueError("events_root must be a directory")
    outcome_audit = audit_repeats(database_path, protocol_path, expected_sha256)
    specification = outcome_audit["protocol"]["specification"]
    planned = specification["runs"]
    by_id = {run["run_id"]: run for run in outcome_audit["runs"]}
    results, inventories, event_sources = [], {}, []
    for plan in planned:
        run_id, context = plan["run_id"], plan.get("phase_context")
        if (not isinstance(run_id, str) or not RUN_ID.fullmatch(run_id)
                or context not in ("first", "last") or plan["mode"] != "order_control"
                or plan["full_test_stacktraces"] is not True
                or plan["surefire_run_order"] != {
                    "first": "alphabetical", "last": "reversealphabetical"
                }[context]):
            raise ValueError("Each phase run requires a consistent explicit first/last order control")
        original = by_id[run_id]
        reasons = [] if original["status"] == "complete" else ["xml_run_not_complete"]
        xml_groups = defaultdict(list)
        for method in original["methods"]:
            if method["classname"] == DIRECT_CLASS:
                xml_groups[method["name"]].append(method)
        if set(xml_groups) != set(METHODS) or any(len(value) != 1 for value in xml_groups.values()):
            reasons.append("missing_or_ambiguous_direct_request_xml_methods")
        methods = [_empty_method(name, xml_groups[name][0] if len(xml_groups[name]) == 1 else None)
                   for name in METHODS]
        result = {"run_id": run_id, "phase_context": context, "status": "not_evaluable",
                  "xml_run_status": original["status"], "methods": methods,
                  "events": None, "reasons": reasons}
        directory = events_root / run_id
        paths = _event_files(directory)
        inventories[directory] = paths
        if not paths:
            reasons.append("phase_event_file_missing")
        elif len(paths) != 1:
            reasons.append("several_phase_event_files")
        else:
            parsed = parse_events(paths[0], plan.get("phase_events_sha256"))
            result["events"] = {key: value for key, value in parsed.items() if key != "invocations"}
            event_sources.append(parsed["source"])
            reasons.extend(parsed["health_reasons"])
            grouped = defaultdict(list)
            for invocation in parsed["invocations"]:
                grouped[invocation["name"]].append(invocation)
            for method in methods:
                invocations = grouped[method["name"]]
                method["invocation_count"] = len(invocations)
                if len(invocations) == 1:
                    method.update({key: value for key, value in invocations[0].items() if key != "name"})
                elif not invocations:
                    reasons.append("method_invocation_missing:" + method["name"])
                else:
                    method["ambiguous_invocations"] = invocations
                    reasons.append("several_method_invocations:" + method["name"])
        result["status"] = "complete" if not reasons else "not_evaluable"
        results.append(result)

    for directory, paths in inventories.items():
        if _event_files(directory) != paths:
            raise ValueError("Phase event inventory changed during audit")
    for source in event_sources:
        path = Path(source["path"])
        if file_sha256(path) != source["sha256"] or path.stat().st_size != source["bytes"]:
            raise ValueError("Phase events changed during audit")
    if (file_sha256(database_path) != outcome_audit["source"]["sha256"]
            or file_sha256(protocol_path) != outcome_audit["protocol"]["sha256"]):
        raise ValueError("Diagnostic database or protocol changed during phase audit")
    summaries = []
    for context in ("first", "last"):
        for phase in ("body", *PHASES):
            summaries.append({"phase_context": context, "phase": phase,
                              **_summary(results, context, phase),
                              "by_method": [{"name": name, **_summary(results, context, phase, name)}
                                            for name in METHODS]})
    return {
        "schema_version": 1, "kind": "diagnostic_phase_timing_audit",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source": outcome_audit["source"], "protocol": outcome_audit["protocol"],
        "events_root": str(events_root), "runs": results, "summaries": summaries,
        "xml_outcome_audit": outcome_audit,
        "model_used": False, "training_or_ranking": False,
        "limits": [
            "All times are monotonic JVM nanoTime differences, not wall-clock dates or certified CI phase boundaries.",
            "Normal body return never overrides the XML status or its timeout evidence; it may occur after the declared 5000 ms budget.",
            "No synthetic timeout instant is inferred from method_enter plus the declared budget.",
            "Exit events record normal returns only. An open interval can reflect an exception, timeout, or incomplete execution; it does not alone prove a hang.",
            "Absent and censored phases have no duration sample; completed fragments of an open phase are never substituted for its full cost.",
            "Each summary uses at most one sample per run, method and phase: the sum of its completed intervals only when no interval remains open.",
            "Pooled medians are descriptive; per-method samples and missing/censored counts remain visible. No causal effect, CI gain, failure rate, or predictive accuracy is estimated.",
            "The first/last context is declared and command-verified by the outcome audit; actual Surefire Running order requires separate log verification.",
            "An event file is assigned by its run directory; its schema does not independently attest run identity or effective agent injection.",
            "HTTP execute exit means a response object is available; consume and client close are separate. Proxy stop or actual Netty termination are not measured by these body-only hooks.",
            "Instrumentation may change timings, class initialization and timeout outcomes. JVM/OS/dependency caches and machine load remain potential influences.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--events-root", type=Path, required=True)
    parser.add_argument("--expected-sha256")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        output = args.output.resolve()
        if (output in (args.database.resolve(), args.protocol.resolve())
                or output.is_relative_to(args.events_root.resolve())
                or output.is_relative_to((ROOT / "data/raw").resolve())
                or any(parent.name.endswith(".reports") for parent in output.parents)):
            raise ValueError("Phase audit output must be separate from sources and outside raw/events/XML archives")
        report = audit_phases(args.database, args.protocol, args.events_root, args.expected_sha256)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8", newline="\n") as destination:
            json.dump(report, destination, ensure_ascii=False, indent=2, allow_nan=False)
            destination.write("\n")
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Phase timing audit failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"output": str(output), "runs": len(report["runs"]),
                      "complete": sum(run["status"] == "complete" for run in report["runs"]),
                      "training_or_ranking": False}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
