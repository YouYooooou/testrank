"""Diagnostic Surefire options use isolated temporary repositories and fake Maven."""

import io
import json
import unittest
from unittest.mock import patch

from ml.scripts import run_maven_capture as runner
from ml.tests import test_run_maven_capture as fixtures


class TimeoutRunnerOptionTests(unittest.TestCase):
    def setUp(self):
        # Composition avoids rediscovering all of the fixture's existing tests.
        self.fixture = fixtures.MavenCaptureTests("test_lifecycle_preserves_failure_results_with_zero_process_exit")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def assert_process_arguments_and_metadata(self, result):
        self.assertEqual(result["status"], "collected")
        raw = self.fixture.assert_recorded(result)
        actual = json.loads(raw.splitlines()[0])["arguments"]
        self.assertEqual(actual, result["command"][1:])
        executor = json.loads(self.fixture.query(
            "SELECT value_json FROM provenance WHERE scope=? AND key='executor'", ("run-1",)
        )[0]["value_json"])
        self.assertEqual(executor["command"], result["command"])
        self.assertEqual(executor["full_test_stacktraces"], result["full_test_stacktraces"])
        self.assertEqual(executor["surefire_run_order"], result["surefire_run_order"])
        return actual

    def test_defaults_preserve_original_command_and_are_explicit_in_metadata(self):
        result = self.fixture.capture(tests="example.A,example.B")
        actual = self.assert_process_arguments_and_metadata(result)
        self.assertEqual(actual, ["--batch-mode", "--no-transfer-progress", "test", "-DfailIfNoTests=true",
                                  "-Dsurefire.failIfNoSpecifiedTests=true", "-Dtest=example.A,example.B"])
        self.assertIs(result["full_test_stacktraces"], False)
        self.assertIsNone(result["surefire_run_order"])

    def test_full_traces_and_reverse_order_reach_fake_maven_and_provenance(self):
        result = self.fixture.capture(tests="example.A,example.B", full_test_stacktraces=True,
                                      surefire_run_order="reversealphabetical")
        actual = self.assert_process_arguments_and_metadata(result)
        self.assertEqual(actual[-3:], ["-Dtest=example.A,example.B", "-DtrimStackTrace=false",
                                      "-Dsurefire.runOrder=reversealphabetical"])
        self.assertIs(result["full_test_stacktraces"], True)
        self.assertEqual(result["surefire_run_order"], "reversealphabetical")
        self.assertFalse(result["training_or_evaluation"])

    def test_stacktrace_flag_alone_does_not_request_a_run_order(self):
        result = self.fixture.capture(full_test_stacktraces=True, record_decision=True,
                                      tests="example.A,example.B")
        actual = self.assert_process_arguments_and_metadata(result)
        self.assertEqual(actual[-1], "-DtrimStackTrace=false")
        self.assertFalse(any(argument.startswith("-Dsurefire.runOrder=") for argument in actual))
        self.assertIsNone(result["surefire_run_order"])
        self.assertIsNotNone(result["decision"])
        self.assertIs(result["decision"]["payload"]["ordering_applied"], False)

    def test_explicit_order_and_feature_decision_are_rejected_before_probes_or_output(self):
        with patch.object(runner, "_versions") as versions, patch.object(runner, "begin_run") as begin, \
             patch.object(runner, "record_feature_decision") as decision, patch.object(runner, "_spawn") as spawn:
            for order in runner.SUREFIRE_RUN_ORDERS:
                for full_traces in (False, True):
                    with self.subTest(order=order, full_traces=full_traces), self.assertRaises(ValueError):
                        self.fixture.capture(record_decision=True, tests="example.A,example.B",
                                             surefire_run_order=order, full_test_stacktraces=full_traces)
        versions.assert_not_called()
        begin.assert_not_called()
        decision.assert_not_called()
        spawn.assert_not_called()
        self.assertFalse(self.fixture.output.exists())
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])

    def test_cli_rejects_explicit_order_with_decision_before_capture_side_effects(self):
        arguments = ["run_maven_capture.py", "--database", str(self.fixture.database),
                     "--repository", str(self.fixture.repository), "--project", "example@demo",
                     "--run-id", "run-1", "--maven", str(self.fixture.maven),
                     "--output-dir", str(self.fixture.output), "--record-decision",
                     "--tests", "example.A,example.B", "--surefire-run-order", "reversealphabetical"]
        with patch.object(runner.sys, "argv", arguments), patch("sys.stderr", io.StringIO()), \
             patch.object(runner, "_versions") as versions, patch.object(runner, "begin_run") as begin, \
             patch.object(runner, "_spawn") as spawn:
            self.assertEqual(runner.main(), 1)
        versions.assert_not_called()
        begin.assert_not_called()
        spawn.assert_not_called()
        self.assertFalse(self.fixture.output.exists())
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])

    def test_invalid_diagnostic_values_fail_before_any_process_or_output(self):
        invalid = [{"full_test_stacktraces": value} for value in (None, 0, 1, "true", [], {})]
        invalid += [{"surefire_run_order": value} for value in (
            "", "random", "balanced", "ALPHABETICAL", "alphabetical ", "filesystem\n", "filesystem;echo x", True, 0, [], {})]
        with patch.object(runner, "_versions") as versions, patch.object(runner, "begin_run") as begin, \
             patch.object(runner, "_spawn") as spawn, patch.object(runner, "_provenance") as provenance:
            for options in invalid:
                with self.subTest(options=options), self.assertRaises(ValueError):
                    self.fixture.capture(**options)
        versions.assert_not_called()
        begin.assert_not_called()
        spawn.assert_not_called()
        provenance.assert_not_called()
        self.assertFalse(self.fixture.output.exists())
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])

    def test_cli_forwards_defaults_and_only_the_three_supported_orders(self):
        base = ["run_maven_capture.py", "--repository", str(self.fixture.repository),
                "--project", "example@demo", "--run-id", "run-1"]
        for order in (None, "filesystem", "alphabetical", "reversealphabetical"):
            arguments = base if order is None else base + ["--full-test-stacktraces", "--surefire-run-order", order]
            with self.subTest(order=order), patch.object(runner.sys, "argv", arguments), \
                 patch.object(runner, "run_maven_capture", return_value={"runner_exit_code": 0}) as capture, \
                 patch("builtins.print"):
                self.assertEqual(runner.main(), 0)
            self.assertIs(capture.call_args.kwargs["full_test_stacktraces"], order is not None)
            self.assertEqual(capture.call_args.kwargs["surefire_run_order"], order)
        for order in ("random", "balanced", "alphabetical;echo"):
            with self.subTest(rejected_order=order), patch.object(runner.sys, "argv", base + ["--surefire-run-order", order]), \
                 patch.object(runner, "run_maven_capture") as capture, patch("sys.stderr", io.StringIO()), \
                 self.assertRaises(SystemExit) as error:
                runner.main()
            self.assertEqual(error.exception.code, 2)
            capture.assert_not_called()
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])


if __name__ == "__main__":
    unittest.main()
