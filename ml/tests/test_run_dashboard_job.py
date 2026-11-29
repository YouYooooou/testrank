"""Run dashboard jobs against temporary profiles and a supervised fake Maven."""

from contextlib import redirect_stdout
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from uuid import uuid4

from ml.tests import test_run_maven_capture as fixtures
from ml.tests import test_run_maven_ranking as ranking_fixtures


HAS_API = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "uvicorn"))


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@unittest.skipUnless(HAS_API, "Optional local ranking service dependencies are not installed")
class DashboardJobTests(unittest.TestCase):
    git = fixtures.MavenCaptureTests.git
    query = fixtures.MavenCaptureTests.query
    ranking = ranking_fixtures.CurrentMavenRankingTests.ranking

    def setUp(self):
        ranking_fixtures.CurrentMavenRankingTests.setUp(self)
        from ml.scripts import run_dashboard_job

        self.worker = run_dashboard_job
        self.home = self.root / "isolated testrank"
        self.job_id = str(uuid4())
        self.job_dir = self.home / "data/processed/web-jobs" / self.job_id
        self.job_dir.mkdir(parents=True)
        self.database = self.home / "data/processed/web-runs/shadow.sqlite"
        self.output = self.home / "data/processed/web-runs/evidence" / self.job_id
        self.model = self.home / "data/processed/models/2026-11-13/logistic.json"
        self.model.parent.mkdir(parents=True)
        shutil.copyfile(ranking_fixtures.MODEL, self.model)
        self.home_patch = patch.object(self.worker, "ROOT", self.home)
        self.home_patch.start()
        self.addCleanup(self.home_patch.stop)
        self.request = {
            "schemaVersion": 1, "jobId": self.job_id, "testrankHome": str(self.home),
            "profile": {
                "id": "fixture-profile", "label": "Fixture tests", "description": "Local fake Maven fixture",
                "project": "example@demo", "repository": str(self.repository), "javaHome": str(self.java_home),
                "maven": str(self.maven), "classes": self.classes, "offline": True,
            },
            "database": str(self.database), "outputDir": str(self.output), "timeoutSeconds": 20,
        }
        self.request_path = self.job_dir / "request.json"

    def write_request(self):
        self.request_path.write_text(json.dumps(self.request), encoding="utf-8")

    def run_job(self, request_path=None):
        self.write_request()
        with patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking), redirect_stdout(self.console):
            return self.worker.run_job(request_path or self.request_path, self.job_dir)

    def assert_published(self, result):
        path = self.job_dir / "result.json"
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), result)
        self.assertFalse((self.job_dir / "result.pending.json").exists())
        self.assertEqual(result["schemaVersion"], 1)
        self.assertTrue(result["finishedAt"])

    def assert_empty_run(self, result):
        self.assertIsNone(result["runId"])
        self.assertIsNone(result["ranking"])
        self.assertEqual(result["observations"], [])
        self.assertEqual(result["counts"], {"observations": 0, "tests": 0, "failures": 0, "errors": 0, "skipped": 0})
        self.assertFalse(self.database.exists())
        self.assertEqual(self.decisions, [])
        self.assert_published(result)

    def assert_collected(self, result, failures):
        from ml.scripts.prospective_features import _utc_ns

        self.assert_published(result)
        self.assertFalse(result["manualCleanupRequired"])
        self.assertEqual(result["counts"], {"observations": 2, "tests": 2, "failures": failures, "errors": 0, "skipped": 0})
        self.assertEqual(len(self.decisions), 1)
        decision = self.decisions[0]
        run_id = result["runId"]
        self.assertEqual(run_id, decision["run_id"])
        self.assertEqual(self.query("SELECT run_id,state,exit_code FROM runs"),
                         [{"run_id": run_id, "state": "finished_with_reports", "exit_code": 0}])
        self.assertEqual(len(self.query("SELECT * FROM observations")), 2)
        observed = {row["classname"]: row for row in result["observations"]}
        self.assertEqual(set(observed), set(self.classes))
        self.assertEqual(observed["example.A"]["status"], "passed")
        self.assertEqual(observed["example.A"]["testcases"], [{"name": "one", "status": "passed", "durationSeconds": 0.1}])
        self.assertEqual(observed["example.B"]["status"], "failed" if failures else "passed")
        self.assertEqual(observed["example.B"]["testcases"], [{"name": "two", "status": "failed" if failures else "passed", "durationSeconds": 0.2}])
        ranking = result["ranking"]
        self.assertEqual(ranking["kind"], "pre_execution")
        self.assertEqual(ranking["status"], "ranked")
        self.assertEqual(ranking["runId"], run_id)
        self.assertEqual(ranking["decisionSha256"], decision["payload_sha256"])
        self.assertEqual(ranking["modelSha256"], ranking_fixtures.MODEL_SHA256)
        expected = self.score_decision(json.loads(self.model.read_text(encoding="utf-8")), decision)
        self.assertEqual(ranking["scores"], expected["scores"])
        self.assertEqual(ranking["order"], expected["order"])
        self.assertLessEqual(_utc_ns(result["decisionRecordedAt"]), _utc_ns(ranking["recordedAt"]))
        self.assertLess(_utc_ns(ranking["recordedAt"]), _utc_ns(result["processStartedAt"]))
        summary = result["summary"]
        metadata = Path(summary["metadata_path"])
        receipt = Path(summary["ranking_path"])
        self.assertTrue(metadata.resolve().is_relative_to(self.output.resolve()))
        self.assertTrue(receipt.resolve().is_relative_to(self.output.resolve()))
        self.assertEqual(result["evidence"]["metadataSha256"], sha(metadata))
        self.assertEqual(result["evidence"]["rankingSha256"], sha(receipt))
        self.assertEqual(result["evidence"]["preTestSnapshotSha256"], sha(receipt.parent / "before-test.sqlite"))
        self.assertEqual(sha(self.model), ranking_fixtures.MODEL_SHA256)
        self.assertIn("Fake test process completed.", self.console.getvalue())

    def test_observed_failure_is_tests_failed_even_when_process_exit_is_zero(self):
        result = self.run_job()
        self.assertEqual(result["status"], "tests_failed", result)
        self.assert_collected(result, failures=1)

    def test_passing_results_are_published_as_succeeded(self):
        script = fixtures.FAKE_MAVEN.replace('failures="1"', 'failures="0"').replace(
            '<testcase classname="example.B" name="two" time="0.2"><failure/></testcase>',
            '<testcase classname="example.B" name="two" time="0.2"/>',
        )
        self.assertNotEqual(script, fixtures.FAKE_MAVEN)
        self.fake_python.write_text(script, encoding="utf-8")
        result = self.run_job()
        self.assertEqual(result["status"], "succeeded", result)
        self.assert_collected(result, failures=0)

    def test_unknown_request_field_fails_before_capture_database_exists(self):
        self.request["unexpected"] = True
        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.run_job()
        self.assertEqual(result["status"], "failed")
        spawn.assert_not_called()
        self.assert_empty_run(result)

    def test_preexisting_cancellation_publishes_cancelled_without_a_run(self):
        (self.job_dir / "cancel.request").write_text("cancel\n", encoding="utf-8")
        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.run_job()
        self.assertEqual(result["status"], "cancelled")
        spawn.assert_not_called()
        self.assert_empty_run(result)

    def test_worker_accepts_only_its_owned_request_filename(self):
        alternate = self.job_dir / "alternate.json"
        alternate.write_text(json.dumps(self.request), encoding="utf-8")
        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.run_job(request_path=alternate)
        self.assertEqual(result["status"], "failed")
        spawn.assert_not_called()
        self.assert_empty_run(result)

    def test_job_cannot_publish_capture_evidence_under_another_job(self):
        self.request["outputDir"] = str(self.output.parent / str(uuid4()))
        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.run_job()
        self.assertEqual(result["status"], "failed")
        spawn.assert_not_called()
        self.assert_empty_run(result)


if __name__ == "__main__":
    unittest.main()
