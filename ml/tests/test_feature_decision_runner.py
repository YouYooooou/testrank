"""Pre-execution decisions use temporary repositories and a fake Maven only."""

from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch

from ml.scripts import prospective_features
from ml.scripts import run_maven_capture as runner
from ml.tests import test_run_maven_capture as runner_fixtures


class FeatureDecisionRunnerTests(unittest.TestCase):
    def setUp(self):
        # Composition keeps unittest from discovering the fixture's tests here.
        self.fixture = runner_fixtures.MavenCaptureTests(
            "test_lifecycle_preserves_failure_results_with_zero_process_exit"
        )
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def capture(self, **options):
        options.setdefault("tests", "example.A,example.B")
        options.setdefault("record_decision", True)
        return self.fixture.capture(**options)

    def decision_rows(self):
        # A fresh connection also proves the runner committed before spawning.
        with closing(sqlite3.connect(self.fixture.database)) as database:
            database.row_factory = sqlite3.Row
            return [dict(row) for row in database.execute(
                "SELECT * FROM decisions WHERE run_id=?", ("run-1",)
            )]

    def assert_decision_payload(self, result):
        decision = result["decision"]
        self.assertEqual(decision["run_id"], "run-1")
        self.assertRegex(decision["payload_sha256"], r"\A[0-9a-f]{64}\Z")
        payload = decision["payload"]
        self.assertEqual(payload["candidate_classes"], ["example.A", "example.B"])
        self.assertIs(payload["model_used"], False)
        self.assertIs(payload["ordering_applied"], False)
        self.assertIn("features", payload)
        self.assertEqual(len(self.decision_rows()), 1)
        return decision

    def test_decision_is_committed_and_immutable_before_executor_and_spawn(self):
        events = []
        saved_before_spawn = []
        real_spawn = runner._spawn
        real_provenance = runner._provenance

        def provenance(database, run_id, key, value):
            if key == "executor":
                self.assertEqual(len(self.decision_rows()), 1)
                events.append("decision-before-executor")
            return real_provenance(database, run_id, key, value)

        def spawn(*arguments, **options):
            saved_before_spawn.extend(self.decision_rows())
            self.assertEqual(len(saved_before_spawn), 1)
            self.assertEqual(self.fixture.query("SELECT state FROM runs"), [{"state": "begun"}])
            with closing(sqlite3.connect(self.fixture.database)) as database:
                for sql in (
                    "UPDATE decisions SET run_id=run_id WHERE run_id='run-1'",
                    "DELETE FROM decisions WHERE run_id='run-1'",
                ):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                        database.execute(sql)
                    database.rollback()
            events.append("decision-before-spawn")
            return real_spawn(*arguments, **options)

        with patch.object(runner, "record_feature_decision", wraps=prospective_features.record_decision) as record, \
             patch.object(runner, "_provenance", side_effect=provenance), \
             patch.object(runner, "_spawn", side_effect=spawn):
            result = self.capture()

        self.fixture.assert_recorded(result)
        self.assertEqual(result["status"], "collected")
        record.assert_called_once_with(
            self.fixture.database.resolve(), "run-1", ["example.A", "example.B"], candidate_selection=None
        )
        self.assertEqual(events, ["decision-before-executor", "decision-before-spawn"])
        self.assertEqual(self.decision_rows(), saved_before_spawn)
        self.assert_decision_payload(result)

    def test_recording_does_not_change_selector_or_claim_model_or_applied_order(self):
        result = self.capture()
        log = self.fixture.assert_recorded(result)
        self.assertEqual(result["status"], "collected")
        self.assert_decision_payload(result)
        self.assertEqual(result["command"][-1], "-Dtest=example.A,example.B")
        self.assertEqual(json.loads(log.splitlines()[0])["arguments"], result["command"][1:])
        self.assertIs(result["training_or_evaluation"], False)
        self.assertIs(result["ci_attestation"], False)

    def test_default_mode_still_accepts_simple_names_without_recording(self):
        with patch.object(runner, "record_feature_decision") as record:
            result = self.fixture.capture(tests="A,B")
        record.assert_not_called()
        self.assertEqual(result["status"], "collected")
        self.assertEqual(result["command"][-1], "-Dtest=A,B")
        self.assertIsNone(result.get("decision"))
        self.fixture.assert_recorded(result)

    def test_explicit_false_keeps_existing_default_suite_behavior(self):
        with patch.object(runner, "record_feature_decision") as record:
            result = self.fixture.capture(record_decision=False)
        record.assert_not_called()
        self.assertEqual(result["status"], "collected")
        self.assertFalse(any(argument.startswith("-Dtest=") for argument in result["command"]))
        self.assertIsNone(result.get("decision"))

    def test_recording_requires_unique_qualified_classes_before_begin_or_probes(self):
        invalid = (None, "A", "A,B", "example.A,B", "example.A,example.A",
                   "example.A,example.B,example.A", "example.A, example.B", "")
        with patch.object(runner, "_versions") as versions, \
             patch.object(runner, "record_feature_decision") as record, \
             patch.object(runner, "_spawn") as spawn:
            for selector in invalid:
                with self.subTest(selector=selector), self.assertRaises(ValueError):
                    self.capture(tests=selector)
        versions.assert_not_called()
        record.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])
        self.assertFalse(self.fixture.output.exists())

    def test_record_failure_aborts_before_executor_provenance_or_maven(self):
        with patch.object(runner, "record_feature_decision", side_effect=ValueError("decision fixture failed")) as record, \
             patch.object(runner, "_provenance") as provenance, \
             patch.object(runner, "_spawn") as spawn:
            result = self.capture()
        record.assert_called_once_with(
            self.fixture.database.resolve(), "run-1", ["example.A", "example.B"], candidate_selection=None
        )
        provenance.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["collector"]["state"], "aborted")
        self.assertIsNone(result["process_started_at"])
        self.assertIsNone(result["process_ended_at"])
        self.assertEqual(self.fixture.query("SELECT * FROM observations"), [])
        self.fixture.assert_recorded(result)

    def test_decision_survives_invalid_xml_and_abort_without_observations(self):
        self.fixture.mode.write_text("bad_xml", encoding="utf-8")
        result = self.capture()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["collector"]["state"], "aborted")
        self.assert_decision_payload(result)
        self.assertEqual(self.fixture.query("SELECT * FROM observations"), [])
        self.assertEqual(self.fixture.query("SELECT * FROM run_reports"), [])
        self.fixture.assert_recorded(result)

    def test_decision_survives_spawn_failure_without_claiming_execution(self):
        with patch.object(runner, "_spawn", side_effect=OSError("fake Maven could not start")):
            result = self.capture()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["collector"]["state"], "aborted")
        self.assert_decision_payload(result)
        self.assertIsNone(result["process_ended_at"])
        self.assertEqual(self.fixture.query("SELECT * FROM observations"), [])
        self.fixture.assert_recorded(result)

    def test_cli_record_decision_flag_reaches_runner(self):
        arguments = ["run_maven_capture.py", "--repository", str(self.fixture.repository),
                     "--project", "example@demo", "--run-id", "run-1", "--record-decision",
                     "--tests", "example.A,example.B"]
        with patch.object(runner.sys, "argv", arguments), \
             patch.object(runner, "run_maven_capture", return_value={"runner_exit_code": 0}) as capture, \
             patch("builtins.print"):
            self.assertEqual(runner.main(), 0)
        self.assertIs(capture.call_args.kwargs["record_decision"], True)
        self.assertEqual(capture.call_args.kwargs["tests"], "example.A,example.B")
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])


if __name__ == "__main__":
    unittest.main()
