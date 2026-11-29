"""Exercise current-decision ranking with a temporary repository and fake Maven."""

from contextlib import closing, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
from urllib.error import URLError

from ml.tests import test_run_maven_capture as fixtures


ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "data/processed/models/2026-11-13/logistic.json"
MODEL_SHA256 = "7a51b9387a7b922ecb43ab6329c5ae78237f92a37c0f508a95a0d5a28b7df2df"
HAS_API = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "uvicorn"))


@unittest.skipUnless(HAS_API, "Optional local ranking service dependencies are not installed")
class CurrentMavenRankingTests(unittest.TestCase):
    # Reuse fixture setup without inheriting and rediscovering its existing tests.
    git = fixtures.MavenCaptureTests.git
    query = fixtures.MavenCaptureTests.query

    def setUp(self):
        if not MODEL.is_file():
            self.skipTest("Local Nov 13 model artifact is unavailable")
        from ml.scripts import run_maven_ranking
        from ml.scripts.rank_tests import score_decision

        self.bridge = run_maven_ranking
        self.score_decision = score_decision
        fixtures.MavenCaptureTests.setUp(self)
        self.git("-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid",
                 "commit", "--allow-empty", "-qm", "current decision fixture")
        self.classes = ["example.A", "example.B"]
        self.java_home = self.root / "fake jdk"
        java = self.java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
        java.parent.mkdir(parents=True)
        java.write_bytes(b"")
        self.console = io.StringIO()
        self.decisions = []

    def capture(self, **kwargs):
        options = {"model": MODEL, "model_sha256": MODEL_SHA256,
                   "output_dir": self.output, "timeout_seconds": 20}
        options.update(kwargs)
        with redirect_stdout(self.console):
            return self.bridge.capture_current(
                self.database, self.repository, "example@demo", self.classes,
                self.maven, self.java_home, **options,
            )

    def ranking(self, model, model_sha256, snapshot, snapshot_sha256, decision):
        """Inspect the actual pre-test snapshot at the HTTP boundary."""
        self.assertEqual(hashlib.sha256(snapshot.read_bytes()).hexdigest(), snapshot_sha256)
        with closing(sqlite3.connect(snapshot.resolve().as_uri() + "?mode=ro", uri=True)) as database:
            run_id = decision["run_id"]
            self.assertEqual(database.execute("SELECT state FROM runs WHERE run_id=?", (run_id,)).fetchone(),
                             ("begun",))
            stored = database.execute("SELECT payload_sha256,payload_json FROM decisions WHERE run_id=?", (run_id,)).fetchone()
            self.assertEqual(stored[0], decision["payload_sha256"])
            self.assertEqual(json.loads(stored[1]), decision["payload"])
            self.assertEqual(database.execute(
                "SELECT count(*) FROM provenance WHERE scope=? AND key IN ('executor','process_exit')", (run_id,)
            ).fetchone()[0], 0)
            self.assertEqual(database.execute("SELECT count(*) FROM run_reports WHERE run_id=?", (run_id,)).fetchone()[0], 0)
        self.assertFalse((self.repository / "target/surefire-reports").exists())
        self.decisions.append(decision)
        return {"schema_version": 1, "model_sha256": model_sha256, "snapshot_sha256": snapshot_sha256,
                **self.score_decision(json.loads(model.read_text(encoding="utf-8")), decision)}

    def read_ranking(self, summary):
        return json.loads(Path(summary["ranking_path"]).read_text(encoding="utf-8"))

    def test_sealed_current_decision_and_rank_receipt_precede_process(self):
        spawn = fixtures.runner._spawn

        def checked_spawn(command, repository, environment, log):
            self.assertEqual(len(self.decisions), 1)
            receipt = json.loads(next(self.output.glob("*/ranking.json")).read_text(encoding="utf-8"))
            self.assertEqual(receipt["status"], "ranked")
            self.assertEqual(receipt["decision_sha256"], self.decisions[0]["payload_sha256"])
            self.assertEqual(set(receipt["order"]), set(self.classes))
            self.assertEqual(environment["MAVEN_ARGS"], "-Dtestrank.skip=true")
            self.assertIn("-Dtest=example.A,example.B", command)
            self.assertFalse(any(argument.startswith("-Dsurefire.runOrder=") for argument in command))
            return spawn(command, repository, environment, log)

        with patch.dict(os.environ, {"MAVEN_ARGS": "-Dfixture.original=true"}), \
                patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking) as rank, \
                patch.object(fixtures.runner, "_spawn", side_effect=checked_spawn):
            summary = self.capture()
            self.assertEqual(os.environ["MAVEN_ARGS"], "-Dfixture.original=true")
        rank.assert_called_once()
        self.assertEqual(summary["status"], "collected")
        self.assertEqual(summary["process_exit_code"], 0)
        self.assertEqual(summary["counts"], {"observations": 2, "tests": 2, "failures": 1, "errors": 0, "skipped": 0})
        receipt = self.read_ranking(summary)
        metadata = json.loads(Path(summary["metadata_path"]).read_text(encoding="utf-8"))
        from ml.scripts.prospective_features import _utc_ns
        self.assertLess(_utc_ns(self.decisions[0]["payload"]["recorded_at"]), _utc_ns(receipt["recorded_at"]))
        self.assertLess(_utc_ns(receipt["recorded_at"]), _utc_ns(metadata["process_started_at"]))
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "finished_with_reports"}])

    def test_history_is_zero_then_one_from_prior_collected_run(self):
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            first = self.capture()
            second = self.capture()
        previous = Path(second["ranking_path"]).parent / "previous-surefire-reports/TEST-fixture.xml"
        self.assertTrue(previous.is_file())
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertEqual([summary["status"] for summary in (first, second)], ["collected", "collected"])
        before = {row["classname"]: row for row in self.decisions[0]["payload"]["features"]}
        after = {row["classname"]: row for row in self.decisions[1]["payload"]["features"]}
        for name in self.classes:
            self.assertEqual(before[name]["history_count"], 0)
            self.assertIsNone(before[name]["failure_rate"])
            self.assertEqual(after[name]["history_count"], 1)
            self.assertEqual(after[name]["duration_count"], 1)
        self.assertEqual(after["example.A"]["failed_history_count"], 0)
        self.assertEqual(after["example.B"]["failed_history_count"], 1)
        self.assertEqual(after["example.B"]["failure_rate"], 1)
        self.assertEqual(after["example.B"]["last_label"], 1)
        self.assertAlmostEqual(after["example.A"]["mean_duration_seconds"], 0.1)
        self.assertAlmostEqual(after["example.B"]["mean_duration_seconds"], 0.2)
        self.assertEqual(len(self.query("SELECT * FROM observations")), 4)

    def test_old_reports_outside_current_selection_are_archived_before_begin(self):
        old = self.repository / "target/surefire-reports/TEST-old.xml"
        old.parent.mkdir(parents=True)
        old.write_text('<testsuite tests="1"><testcase classname="old.Test" name="old"/></testsuite>', encoding="utf-8")
        original = old.read_bytes()
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            summary = self.capture()
        archived = Path(summary["ranking_path"]).parent / "previous-surefire-reports/TEST-old.xml"
        self.assertEqual(archived.read_bytes(), original)
        self.assertEqual(summary["counts"]["observations"], 2)
        self.assertEqual(summary["status"], "collected")
        self.assertNotIn("old.Test", [row["classname"] for row in self.query("SELECT classname FROM observations")])

    def test_concurrent_plugin_capture_does_not_remove_another_owners_lock(self):
        lock = self.repository / ".git/testrank-capture.lock"
        lock.write_text("another process\n", encoding="utf-8")
        with patch.object(fixtures.runner, "_spawn") as spawn, self.assertRaisesRegex(ValueError, "Another TestRank"):
            self.capture()
        self.assertEqual(lock.read_text(encoding="utf-8"), "another process\n")
        spawn.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_wrong_model_pin_creates_no_run_and_launches_no_process(self):
        with patch.object(self.bridge, "_rank_over_http") as rank, patch.object(fixtures.runner, "_spawn") as spawn:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.capture(model_sha256="0" * 64)
        rank.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(self.query("SELECT * FROM runs"), [])
        self.assertFalse(self.output.exists())

    def test_unavailable_api_receipt_precedes_tests_and_failures_are_collected(self):
        spawn = fixtures.runner._spawn

        def checked_spawn(*args):
            receipt = json.loads(next(self.output.glob("*/ranking.json")).read_text(encoding="utf-8"))
            self.assertEqual(receipt["status"], "unavailable")
            self.assertNotIn("scores", receipt)
            self.assertNotIn("order", receipt)
            self.assertEqual(receipt["decision_sha256"], self.query("SELECT payload_sha256 FROM decisions")[0]["payload_sha256"])
            return spawn(*args)

        with patch.object(self.bridge, "_rank_over_http", side_effect=URLError("fixture offline")), \
                patch.object(fixtures.runner, "_spawn", side_effect=checked_spawn):
            summary = self.capture()
        self.assertEqual(summary["status"], "collected")
        self.assertEqual(summary["counts"]["failures"], 1)
        self.assertEqual(summary["runner_exit_code"], 0)
        self.assertEqual(self.read_ranking(summary)["status"], "unavailable")
        self.assertIn("classement indisponible", self.console.getvalue())
        self.assertEqual(self.query("SELECT classname,failures FROM observations ORDER BY classname"),
                         [{"classname": "example.A", "failures": 0}, {"classname": "example.B", "failures": 1}])

    def test_nonzero_test_process_preserves_xml_and_failure_exit(self):
        self.fake_python.write_text(fixtures.FAKE_MAVEN + "\nsys.exit(1)\n", encoding="utf-8")
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            summary = self.capture()
        self.assertEqual(summary["status"], "collected")
        self.assertEqual(summary["process_exit_code"], 1)
        self.assertEqual(summary["runner_exit_code"], 1)
        self.assertEqual(summary["counts"]["failures"], 1)
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "finished_with_reports"}])

    def test_infrastructure_exit_without_reports_creates_no_observations(self):
        self.mode.write_text("nonzero_empty", encoding="utf-8")
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            summary = self.capture()
        self.assertEqual(summary["process_exit_code"], 7)
        self.assertEqual(summary["runner_exit_code"], 1)
        self.assertEqual(summary["counts"]["observations"], 0)
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "no_reports_nonzero_exit"}])
        self.assertEqual(self.query("SELECT * FROM observations"), [])

    def test_reorder_api_unavailable_keeps_original_selector(self):
        with patch.object(self.bridge, "_rank_over_http", side_effect=URLError("offline")), \
                patch.object(self.bridge, "compile_ordered_suite") as compile_suite:
            summary = self.capture(mode="reorder")
        compile_suite.assert_not_called()
        metadata = json.loads(Path(summary["metadata_path"]).read_text(encoding="utf-8"))
        self.assertIn("-Dtest=example.A,example.B", metadata["command"])
        self.assertNotIn("applied_test_order", metadata)
        self.assertIsNone(summary["applied_order"])

    def test_reorder_preparation_failure_preserves_normal_tests(self):
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking), \
                patch.object(self.bridge, "compile_ordered_suite", side_effect=ValueError("unsupported JUnit")):
            summary = self.capture(mode="reorder")
        self.assertEqual(summary["status"], "collected")
        self.assertIsNone(summary["applied_order"])
        self.assertEqual(summary["counts"]["tests"], 2)
        self.assertTrue((Path(summary["ranking_path"]).parent / "order-unavailable.json").is_file())

    def test_applied_order_is_recorded_and_excluded_from_training(self):
        def make_suite(repository, output, java_home, classpath, decision, ranking):
            return {"kind": "junit4-suite-v1", "selector": "io.testrank.generated.TestRankOrderedTests",
                    "run_id": decision["run_id"], "decision_sha256": decision["payload_sha256"],
                    "candidate_classes": self.classes, "order": ranking["order"], "evidence": {}}

        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking), \
                patch.object(self.bridge, "compile_ordered_suite", side_effect=make_suite), \
                patch.object(self.bridge, "verify_order", return_value=self.classes), \
                patch.object(self.bridge, "remove_injected_suite"):
            summary = self.capture(mode="reorder")
        metadata = json.loads(Path(summary["metadata_path"]).read_text(encoding="utf-8"))
        self.assertIn("-Dtest=io.testrank.generated.TestRankOrderedTests", metadata["command"])
        self.assertNotIn("-Dtest=example.A,example.B", metadata["command"])
        self.assertIn("-Dparallel=none", metadata["command"])
        self.assertEqual(summary["observed_order"], self.classes)
        executor = json.loads(self.query("SELECT value_json FROM provenance WHERE key='executor'")[0]["value_json"])
        self.assertEqual(executor["applied_test_order"], summary["applied_order"])
        from ml.scripts.qualify_prospective import qualify_snapshot
        qualified = qualify_snapshot(self.database)
        self.assertEqual(qualified["counts"]["eligible_class_rows"], 0)
        self.assertTrue(all("comparison_context_not_evaluable:model_order_applied" in row["reasons"]
                            for row in qualified["records"]))
        with self.assertRaisesRegex(ValueError, "separate registries"):
            self.capture(mode="shadow")


if __name__ == "__main__":
    unittest.main()
