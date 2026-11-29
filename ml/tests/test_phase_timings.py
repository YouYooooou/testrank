"""Synthetic monotonic phase traces and mocked XML audits; never launch Maven."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts import audit_phase_timings as audit


def digest(data):
    return hashlib.sha256(data).hexdigest()


def document(methods=None, *, pid=1234, origin=1000):
    events = []
    for index, name in enumerate(audit.METHODS if methods is None else methods):
        start = origin + index * 1000
        timeline = [
            (0, "method_enter"), (10, "proxy_start_enter"),
            (20, "hostname_enter"), (30, "hostname_exit"), (50, "proxy_start_exit"),
            (60, "http_enter"), (65, "http_client_build_enter"),
            (70, "http_client_build_exit"), (80, "http_execute_enter"),
            (100, "http_execute_exit"), (110, "http_consume_enter"),
            (130, "http_consume_exit"), (140, "http_client_close_enter"),
            (150, "http_client_close_exit"), (160, "http_exit"), (180, "method_return"),
        ]
        for offset, phase in timeline:
            events.append({"sequence": len(events) + 1, "nano_time": start + offset,
                           "thread_id": 11 + index, "invocation_id": f"{pid}-{index + 1}",
                           "method": name, "phase": phase})
    return {
        "schema_version": 1, "kind": "testrank-phase-events", "pid": pid,
        "transformations": [{"classname": audit.DIRECT_CLASS,
                             "input_sha256": "a" * 64, "output_sha256": "b" * 64}],
        "dropped_events": 0, "instrumentation_errors": [], "events": events,
    }


def renumber(value):
    for index, event in enumerate(value["events"], 1):
        event["sequence"] = index
    return value


class PhaseTimingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="phase-audit-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / "registry-snapshot.sqlite"
        self.database.write_bytes(b"Synthetic database placeholder; SQLite/XML verified by mocked audit.")
        self.protocol = self.root / "protocol.json"
        self.events_root = self.root / "events"
        self.plans, self.xml_runs = [], []

    def write_events(self, value, run_id="one", *, filename=None):
        directory = self.events_root / run_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / (filename or f"events-{value['pid']}.json")
        path.write_text(json.dumps(value, allow_nan=False), encoding="utf-8")
        return path

    def add_run(self, run_id="one", context="first", *, events=True):
        self.plans.append({"run_id": run_id, "phase_context": context, "mode": "order_control",
                           "full_test_stacktraces": True,
                           "surefire_run_order": "alphabetical" if context == "first" else "reversealphabetical"})
        self.xml_runs.append({"run_id": run_id, "mode": "order_control", "status": "complete",
                              "methods": [{"classname": audit.DIRECT_CLASS, "name": name,
                                           "status": "no_failure_reported", "duration_seconds": 0.2,
                                           "timeout": False, "error_type": None}
                                          for name in audit.METHODS]})
        if events:
            self.write_events(document(), run_id)

    def base_audit(self):
        specification = {"schema_version": 1, "kind": "fixed_commit_timeout_diagnostic",
                         "project": "example@diagnostic", "head_sha": "c" * 40,
                         "candidate_classes": [audit.DIRECT_CLASS],
                         "method_timeout_ms": 5000, "runs": self.plans}
        self.protocol.write_text(json.dumps(specification), encoding="utf-8")
        return {"source": {"database": str(self.database), "sha256": digest(self.database.read_bytes())},
                "protocol": {"path": str(self.protocol), "sha256": digest(self.protocol.read_bytes()),
                             "specification": specification},
                "runs": deepcopy(self.xml_runs), "model_used": False}

    def read(self, *, expected=None):
        base = self.base_audit()
        with patch.object(audit, "audit_repeats", return_value=base) as checked_xml:
            result = audit.audit_phases(self.database, self.protocol, self.events_root, expected)
        checked_xml.assert_called_once_with(self.database.resolve(), self.protocol.resolve(), expected)
        return result

    def summary(self, report, phase, context="first"):
        return next(item for item in report["summaries"]
                    if item["phase"] == phase and item["phase_context"] == context)

    def test_exact_phase_intervals_and_signed_nano_time_origin(self):
        value = document([audit.METHODS[0]], origin=-1000)
        path = self.write_events(value)
        parsed = audit.parse_events(path, digest(path.read_bytes()))
        invocation = parsed["invocations"][0]
        self.assertEqual(invocation["body_ns"], 180)
        self.assertEqual(invocation["method_enter_ns"], -1000)
        self.assertEqual(invocation["phases"]["proxy_start"]["durations_ns"], [40])
        self.assertEqual(invocation["phases"]["hostname"]["sample_ns"], 10)
        self.assertEqual(invocation["phases"]["http"]["sample_ns"], 100)
        self.assertEqual(parsed["source"]["sha256"], digest(path.read_bytes()))

    def test_late_body_normal_return_does_not_change_xml_timeout(self):
        self.add_run()
        first_xml = self.xml_runs[0]["methods"][0]
        first_xml.update(status="error", timeout=True,
                         error_type="org.junit.runners.model.TestTimedOutException")
        value = document()
        returned = next(event for event in value["events"]
                        if event["method"] == audit.METHODS[0] and event["phase"] == "method_return")
        returned["nano_time"] = 6_000_001_000
        self.write_events(value)
        report = self.read(expected="d" * 64)
        method = report["runs"][0]["methods"][0]
        self.assertEqual(method["xml_status"], "error")
        self.assertTrue(method["timeout"])
        self.assertTrue(method["body_complete"])
        self.assertEqual(method["body_ns"], 6_000_000_000)
        self.assertFalse(report["training_or_ranking"])

    def test_expected_http_exception_is_censored_even_when_body_returns(self):
        self.add_run()
        value = document()
        name = audit.METHODS[2]
        value["events"] = [event for event in value["events"] if not (
            event["method"] == name and event["phase"] in {
                "http_execute_exit", "http_consume_enter", "http_consume_exit",
                "http_client_close_enter", "http_client_close_exit", "http_exit"})]
        self.write_events(renumber(value))
        report = self.read()
        method = report["runs"][0]["methods"][2]
        self.assertTrue(method["body_complete"])
        self.assertEqual(method["xml_status"], "no_failure_reported")
        self.assertEqual(method["phases"]["http_execute"]["open_count"], 1)
        self.assertIsNone(method["phases"]["http_execute"]["sample_ns"])
        summary = self.summary(report, "http_execute")
        self.assertEqual((summary["sample_count"], summary["censored_count"]), (3, 1))

    def test_missing_phase_is_absent_not_a_zero_duration(self):
        self.add_run()
        value = document()
        value["events"] = [event for event in value["events"] if not event["phase"].startswith("hostname_")]
        self.write_events(renumber(value))
        report = self.read()
        phase = report["runs"][0]["methods"][0]["phases"]["hostname"]
        self.assertFalse(phase["observed"])
        self.assertEqual(phase["durations_ns"], [])
        self.assertIsNone(phase["sample_ns"])
        summary = self.summary(report, "hostname")
        self.assertEqual((summary["sample_count"], summary["absent_count"]), (0, 4))
        self.assertIsNone(summary["median_ns"])

    def test_missing_and_multiple_output_files_are_not_evaluable(self):
        self.add_run("missing", events=False)
        self.add_run("multiple", "last")
        self.write_events(document(pid=5678), "multiple")
        report = self.read()
        self.assertEqual(report["runs"][0]["reasons"], ["phase_event_file_missing"])
        self.assertEqual(report["runs"][1]["reasons"], ["several_phase_event_files"])
        self.assertTrue(all(run["status"] == "not_evaluable" for run in report["runs"]))
        self.assertEqual(self.summary(report, "body")["not_evaluable_count"], 4)

    def test_dropped_events_or_instrumentation_errors_exclude_samples(self):
        self.add_run()
        value = document()
        value.update(dropped_events=1, instrumentation_errors=["Synthetic transformer failure"])
        self.write_events(value)
        report = self.read()
        run = report["runs"][0]
        self.assertEqual(run["status"], "not_evaluable")
        self.assertEqual(run["reasons"], ["dropped_events", "instrumentation_errors"])
        self.assertEqual(self.summary(report, "body")["sample_count"], 0)
        self.assertIsNotNone(run["methods"][0]["body_ns"])

    def test_open_body_preserves_completed_fragments_without_imputed_total(self):
        self.add_run()
        value = document()
        name = audit.METHODS[0]
        value["events"] = [event for event in value["events"] if not (
            event["method"] == name and event["nano_time"] > 1080)]
        self.write_events(renumber(value))
        report = self.read()
        method = report["runs"][0]["methods"][0]
        self.assertFalse(method["body_complete"])
        self.assertIsNone(method["body_ns"])
        self.assertEqual(method["phases"]["proxy_start"]["sample_ns"], 40)
        self.assertEqual(method["phases"]["http_execute"]["open_count"], 1)
        self.assertEqual(self.summary(report, "body")["censored_count"], 1)

    def test_duplicate_sequences_negative_durations_and_unmatched_exit_fail(self):
        for problem in ("sequence", "negative", "unmatched"):
            with self.subTest(problem=problem):
                value = document([audit.METHODS[0]])
                if problem == "sequence":
                    value["events"][1]["sequence"] = 1
                elif problem == "negative":
                    value["events"][3]["nano_time"] = 1001
                else:
                    value["events"][1]["phase"] = "proxy_start_exit"
                with self.assertRaises(ValueError):
                    audit.parse_events(self.write_events(value))

    def test_invocation_cannot_switch_method_or_thread_or_omit_enter(self):
        for problem in ("method", "thread", "enter"):
            with self.subTest(problem=problem):
                value = document([audit.METHODS[0]])
                if problem == "method":
                    value["events"][1]["method"] = audit.METHODS[1]
                elif problem == "thread":
                    value["events"][1]["thread_id"] += 1
                else:
                    value["events"][0]["phase"] = "proxy_start_enter"
                with self.assertRaises(ValueError):
                    audit.parse_events(self.write_events(value))

    def test_duplicate_method_enter_and_events_after_return_fail(self):
        for problem in ("enter", "after_return"):
            with self.subTest(problem=problem):
                value = document([audit.METHODS[0]])
                if problem == "enter":
                    value["events"][1]["phase"] = "method_enter"
                else:
                    extra = deepcopy(value["events"][-1])
                    extra.update(sequence=17, nano_time=1200, phase="proxy_start_enter")
                    value["events"].append(extra)
                with self.assertRaises(ValueError):
                    audit.parse_events(self.write_events(value))

    def test_malformed_json_utf8_hash_and_size_limits_fail(self):
        path = self.write_events(document())
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            audit.parse_events(path, "e" * 64)
        for data in (b'{"pid":1,"pid":2}', b'\xff', b'{"x":NaN}'):
            with self.subTest(data=data):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    audit.parse_events(path)
        self.write_events(document())
        with patch.object(audit, "MAX_EVENT_FILE_BYTES", 10):
            with self.assertRaises(ValueError):
                audit.parse_events(path)

    def test_schema_types_and_pid_identity_are_strict(self):
        for field, value in (("schema_version", True), ("pid", True), ("dropped_events", -1),
                             ("instrumentation_errors", "failure"), ("transformations", [])):
            with self.subTest(field=field):
                data = document()
                data[field] = value
                with self.assertRaises(ValueError):
                    audit.parse_events(self.write_events(data, filename="events-1234.json"))
        with self.assertRaisesRegex(ValueError, "pid"):
            audit.parse_events(self.write_events(document(), filename="events-9999.json"))
        value = document()
        value["events"][0]["phase"] = []
        with self.assertRaises(ValueError):
            audit.parse_events(self.write_events(value))

    def test_multiple_invocations_or_xml_identity_gaps_are_not_arbitrarily_joined(self):
        self.add_run()
        value = document()
        repeated = document([audit.METHODS[0]], origin=10000)["events"]
        for event in repeated:
            event["invocation_id"] = "1234-extra"
        value["events"].extend(repeated)
        self.write_events(renumber(value))
        report = self.read()
        method = report["runs"][0]["methods"][0]
        self.assertEqual(method["invocation_count"], 2)
        self.assertIsNone(method["body_ns"])
        self.assertEqual(len(method["ambiguous_invocations"]), 2)
        self.assertEqual(report["runs"][0]["status"], "not_evaluable")
        self.write_events(document())
        self.xml_runs[0]["methods"].pop()
        report = self.read()
        self.assertIn("missing_or_ambiguous_direct_request_xml_methods", report["runs"][0]["reasons"])

    def test_context_medians_keep_one_sample_per_method_and_zero_is_real(self):
        self.add_run("first")
        self.add_run("last", "last")
        first = document()
        # Two consecutive hostname calls in the first method count as one
        # run/method sample (sum 15), not two independent replicates.
        more = deepcopy(first["events"][3])
        more.update(phase="hostname_enter", nano_time=1035)
        end = deepcopy(more)
        end.update(phase="hostname_exit", nano_time=1040)
        first["events"][4:4] = [more, end]
        self.write_events(renumber(first), "first")
        last = document()
        for event in last["events"]:
            if event["phase"] == "hostname_exit":
                event["nano_time"] -= 10
        self.write_events(last, "last")
        report = self.read()
        first_summary = self.summary(report, "hostname")
        self.assertEqual(first_summary["sample_count"], 4)
        self.assertEqual(first_summary["completed_interval_count"], 5)
        self.assertEqual(first_summary["by_method"][0]["median_ns"], 15)
        last_summary = self.summary(report, "hostname", "last")
        self.assertEqual(last_summary["sample_count"], 4)
        self.assertEqual(last_summary["median_ns"], 0)

    def test_context_must_match_command_and_event_hash_can_be_preregistered(self):
        self.add_run()
        self.plans[0]["phase_events_sha256"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.read()
        del self.plans[0]["phase_events_sha256"]
        self.plans[0]["phase_context"] = "last"
        with self.assertRaisesRegex(ValueError, "consistent"):
            self.read()

    def test_cli_creates_exclusive_json_and_protects_sources(self):
        self.add_run()
        base = self.base_audit()
        output = self.root / "reports" / "phase.json"
        arguments = ["audit_phase_timings", "--database", str(self.database), "--protocol", str(self.protocol),
                     "--events-root", str(self.events_root), "--output", str(output)]
        with patch.object(audit, "audit_repeats", return_value=base), patch.object(sys, "argv", arguments), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main(), 0)
            before = output.read_bytes()
            self.assertEqual(audit.main(), 1)
            self.assertEqual(output.read_bytes(), before)
        self.assertEqual(json.loads(output.read_text())["kind"], "diagnostic_phase_timing_audit")
        for protected in (self.database, self.protocol, self.events_root / "new.json"):
            arguments[-1] = str(protected)
            with (patch.object(sys, "argv", arguments),
                  patch.object(audit, "audit_repeats") as read,
                  redirect_stderr(io.StringIO())):
                self.assertEqual(audit.main(), 1)
                read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
