"""Freeze diff and comparison orders before a fake Maven process only."""

from contextlib import closing
import hashlib
import json
import sqlite3
import subprocess
import unittest
from unittest.mock import patch

from ml.scripts import run_maven_capture as runner
from ml.scripts.evaluate_comparisons import evaluate_run
from ml.tests import test_run_maven_capture as fixtures


class ComparisonRunnerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.MavenCaptureTests("test_lifecycle_preserves_failure_results_with_zero_process_exit")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.base = self.git_output("rev-parse", "HEAD")
        source = self.fixture.repository / "src/test/java/example/A.java"
        source.parent.mkdir(parents=True)
        source.write_text("package example; public class A {}\n", encoding="utf-8")
        self.fixture.git("add", ".")
        self.fixture.git("-c", "user.name=Comparison Fixture", "-c", "user.email=fixture@example.invalid",
                         "commit", "-qm", "add a Java test source")
        self.head = self.git_output("rev-parse", "HEAD")

    def git_output(self, *arguments):
        return subprocess.check_output(["git", "-C", str(self.fixture.repository), *arguments], text=True).strip()

    def capture(self, **options):
        defaults = {"tests": "example.B,example.A", "record_decision": True,
                    "change_base": self.base, "comparison_seed": 123}
        defaults.update(options)
        return self.fixture.capture(**defaults)

    def test_comparisons_are_committed_before_spawn_and_evaluate_recorded_orders(self):
        real_spawn = runner._spawn
        observed = []
        def spawn(*args, **kwargs):
            with closing(sqlite3.connect(self.fixture.database)) as database:
                raw, sha = database.execute("SELECT payload_json,payload_sha256 FROM decisions").fetchone()
                payload = json.loads(raw)
                observed.append(payload)
                canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
                self.assertEqual(hashlib.sha256(canonical.encode()).hexdigest(), sha)
                self.assertEqual(payload["comparison_plan"]["change"]["base_sha"], self.base)
                self.assertEqual(payload["comparison_plan"]["change"]["head_sha"], self.head)
                self.assertEqual(len(payload["comparison_plan"]["orders"]), 5)
                self.assertEqual(database.execute("SELECT count(*) FROM provenance WHERE key='executor'").fetchone()[0], 1)
            return real_spawn(*args, **kwargs)
        with patch.object(runner, "_spawn", side_effect=spawn):
            result = self.capture()
        self.assertEqual(result["status"], "collected")
        self.assertEqual(result["decision"]["payload"], observed[0])
        self.fixture.assert_recorded(result)
        with closing(sqlite3.connect(self.fixture.database)) as database:
            database.row_factory = sqlite3.Row
            evaluation = evaluate_run(database, "run-1")
        self.assertEqual(evaluation["status"], "evaluated")
        self.assertEqual(evaluation["orders"]["selector_declared"], ["example.B", "example.A"])
        self.assertEqual(evaluation["orders"]["changed_name_proximity_first"], ["example.A", "example.B"])
        self.assertEqual(evaluation["metrics"]["selector_declared"]["first_failing_class_rank"], 1)
        self.assertEqual(evaluation["metrics"]["changed_name_proximity_first"]["first_failing_class_rank"], 2)
        self.assertFalse(evaluation["ordering_applied"])

    def test_wrong_first_parent_prevents_executor_and_fake_maven(self):
        with patch.object(runner, "_spawn") as spawn, patch.object(runner, "_provenance") as provenance:
            result = self.capture(change_base=self.head)
        spawn.assert_not_called()
        provenance.assert_not_called()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["collector"]["state"], "aborted")
        self.assertIsNone(result["decision"])
        with closing(sqlite3.connect(self.fixture.database)) as database:
            self.assertEqual(database.execute("SELECT count(*) FROM sqlite_master WHERE name='decisions'").fetchone()[0], 0)

    def test_invalid_options_fail_before_versions_or_begin(self):
        with patch.object(runner, "_versions") as versions, patch.object(runner, "_spawn") as spawn:
            for options in ({"record_decision": False}, {"change_base": "HEAD^"}, {"change_base": "abc123"},
                            {"comparison_seed": -1}, {"comparison_seed": True}, {"comparison_seed": 2**63},
                            {"change_base": None, "comparison_seed": 123}):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    self.capture(**options)
        versions.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])
        self.assertFalse(self.fixture.output.exists())

    def test_old_feature_decisions_do_not_gain_comparison_plans(self):
        result = self.capture(change_base=None, comparison_seed=20261101)
        self.assertEqual(result["status"], "collected")
        self.assertNotIn("comparison_plan", result["decision"]["payload"])
        with closing(sqlite3.connect(self.fixture.database)) as database:
            database.row_factory = sqlite3.Row
            evaluation = evaluate_run(database, "run-1")
        self.assertEqual(evaluation["reason"], "no_pre_execution_comparison_plan")

    def test_cli_passes_base_and_seed(self):
        arguments = ["run_maven_capture.py", "--repository", str(self.fixture.repository), "--project", "example@demo",
                     "--run-id", "run-1", "--tests", "example.A,example.B", "--record-decision",
                     "--change-base", self.base, "--comparison-seed", "123"]
        with patch.object(runner.sys, "argv", arguments), patch("builtins.print"), \
             patch.object(runner, "run_maven_capture", return_value={"runner_exit_code": 0}) as capture:
            self.assertEqual(runner.main(), 0)
        self.assertEqual(capture.call_args.kwargs["change_base"], self.base)
        self.assertEqual(capture.call_args.kwargs["comparison_seed"], 123)


if __name__ == "__main__":
    unittest.main()
