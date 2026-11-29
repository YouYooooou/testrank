"""Cancel supervised fake Maven trees and preserve uncertain captures for cleanup."""

from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch
from urllib.error import URLError

from ml.tests import test_run_maven_capture as fixtures
from ml.tests import test_run_maven_ranking as ranking_fixtures


HAS_API = all(importlib.util.find_spec(name) is not None for name in ("fastapi", "uvicorn"))


@contextmanager
def cancel_when_descendant_starts(test):
    """Wait for the real fixture tree before requesting its cancellation."""
    stop = Event()
    observed_pids, errors = [], []
    path = test.repository / "target/child-pids.json"

    def request():
        deadline = time.monotonic() + 10
        while not stop.is_set():
            try:
                pids = json.loads(path.read_text(encoding="utf-8"))
                if len(pids) == 2 and all(fixtures.alive(pid) for pid in pids):
                    observed_pids.extend(pids)
                    with test.cancel_file.open("x", encoding="utf-8") as stream:
                        stream.write("Cancellation requested by the test.\n")
                    return
            except (FileNotFoundError, json.JSONDecodeError):
                pass
            except Exception as error:
                errors.append(str(error))
                return
            if time.monotonic() >= deadline:
                errors.append("The fake Maven parent and descendant did not become observable")
                return
            stop.wait(0.02)

    worker = Thread(target=request, name="fixture-cancellation-request", daemon=True)
    worker.start()
    try:
        yield observed_pids
    finally:
        stop.set()
        worker.join(timeout=3)
        test.assertFalse(worker.is_alive(), "The cancellation request thread did not stop")
        test.assertEqual(errors, [])


class MavenCancellationTests(unittest.TestCase):
    git = fixtures.MavenCaptureTests.git
    query = fixtures.MavenCaptureTests.query
    capture = fixtures.MavenCaptureTests.capture

    def setUp(self):
        fixtures.MavenCaptureTests.setUp(self)
        self.cancel_file = self.root / "cancel.request"

    def test_preexisting_cancellation_prevents_version_probes_and_run_creation(self):
        self.cancel_file.write_text("cancel\n", encoding="utf-8")
        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.capture(cancel_file=self.cancel_file)
        self.assertEqual(result["status"], "cancelled")
        self.assertEqual(result["runner_exit_code"], 130)
        fixtures.runner._versions.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(self.query("SELECT * FROM runs"), [])
        self.assertEqual(self.query("SELECT * FROM observations"), [])

    def test_runtime_cancellation_stops_parent_and_descendant_and_aborts(self):
        self.mode.write_text("sleep", encoding="utf-8")
        with cancel_when_descendant_starts(self) as observed_pids:
            result = self.capture(cancel_file=self.cancel_file, timeout_seconds=20)
        self.assertEqual(len(observed_pids), 2)
        self.assertEqual(result["status"], "cancelled", result)
        self.assertEqual(result["runner_exit_code"], 130)
        self.assertFalse(result.get("manual_cleanup_required", False))
        fixtures.MavenCaptureTests._assert_owned_tree_stopped(self, result)
        self.assertFalse(any(fixtures.alive(pid) for pid in observed_pids))

    def test_unconfirmed_cancellation_keeps_run_active_without_claiming_completion(self):
        process = Mock(pid=12345, returncode=None)
        process.poll.return_value = None
        with patch.object(fixtures.runner, "_spawn", return_value=process), \
                patch.object(fixtures.runner, "_wait_for_process", side_effect=fixtures.runner.CaptureCancelled("fixture cancellation")), \
                patch.object(fixtures.runner, "_terminate_tree", return_value={"tree_stop_confirmed": False}):
            result = self.capture(cancel_file=self.cancel_file)
        self.assertIn(result["status"], ("failed", "interrupted"))
        self.assertTrue(result["manual_cleanup_required"])
        self.assertNotIn("abort", result)
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "begun"}])
        self.assertEqual(self.query("SELECT * FROM observations"), [])

    def test_wait_without_cancellation_preserves_existing_wait_contract(self):
        process = Mock()
        process.wait.return_value = 7
        self.assertEqual(fixtures.runner._wait_for_process(process, 3, cancel_file=None), 7)
        process.wait.assert_called_once_with(timeout=3)

    def test_cancellation_from_pretest_callback_preserves_decision_without_launch(self):
        base = subprocess.check_output(
            ["git", "-C", str(self.repository), "rev-parse", "HEAD"], text=True,
        ).strip()
        self.git("-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid",
                 "commit", "--allow-empty", "-qm", "pretest cancellation fixture")

        def cancel_after_decision(decision):
            self.assertEqual(self.query("SELECT payload_sha256 FROM decisions"),
                             [{"payload_sha256": decision["payload_sha256"]}])
            self.assertFalse(self.query("SELECT 1 FROM provenance WHERE key='executor'"))
            self.cancel_file.write_text("cancel\n", encoding="utf-8")
            return None

        with patch.object(fixtures.runner, "_spawn") as spawn:
            result = self.capture(
                tests="example.A,example.B", record_decision=True, change_base=base,
                before_test=cancel_after_decision, cancel_file=self.cancel_file,
            )
        self.assertEqual(result["status"], "cancelled", result)
        self.assertEqual(result["runner_exit_code"], 130)
        spawn.assert_not_called()
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "aborted"}])
        self.assertEqual(len(self.query("SELECT * FROM decisions")), 1)
        self.assertEqual(self.query("SELECT * FROM observations"), [])


@unittest.skipUnless(HAS_API, "Optional local ranking service dependencies are not installed")
class RankingCancellationTests(unittest.TestCase):
    git = fixtures.MavenCaptureTests.git
    query = fixtures.MavenCaptureTests.query
    capture = ranking_fixtures.CurrentMavenRankingTests.capture

    def setUp(self):
        ranking_fixtures.CurrentMavenRankingTests.setUp(self)
        self.cancel_file = self.root / "cancel.request"
        self.lock_file = self.repository / ".git/testrank-capture.lock"

    def test_confirmed_cancellation_aborts_and_releases_repository_lock(self):
        self.mode.write_text("sleep", encoding="utf-8")
        with patch.object(self.bridge, "_rank_over_http", side_effect=URLError("fixture API unavailable")), \
                cancel_when_descendant_starts(self) as observed_pids:
            summary = self.capture(cancel_file=self.cancel_file)
        self.assertEqual(len(observed_pids), 2)
        self.assertEqual(summary["status"], "cancelled")
        self.assertEqual(summary["runner_exit_code"], 130)
        self.assertFalse(summary["manual_cleanup_required"])
        self.assertFalse(self.lock_file.exists())
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "aborted"}])
        self.assertEqual(self.query("SELECT * FROM observations"), [])
        metadata = json.loads(Path(summary["metadata_path"]).read_text(encoding="utf-8"))
        fixtures.MavenCaptureTests._assert_owned_tree_stopped(self, metadata)
        self.assertFalse(any(fixtures.alive(pid) for pid in observed_pids))

    def test_unconfirmed_cancellation_preserves_repository_lock_and_active_run(self):
        process = Mock(pid=12345, returncode=None)
        process.poll.return_value = None
        with patch.object(self.bridge, "_rank_over_http", side_effect=URLError("fixture API unavailable")), \
                patch.object(fixtures.runner, "_spawn", return_value=process), \
                patch.object(fixtures.runner, "_wait_for_process", side_effect=fixtures.runner.CaptureCancelled("fixture cancellation")), \
                patch.object(fixtures.runner, "_terminate_tree", return_value={"tree_stop_confirmed": False}):
            summary = self.capture(cancel_file=self.cancel_file)
        self.assertIn(summary["status"], ("failed", "interrupted"))
        self.assertTrue(summary["manual_cleanup_required"])
        self.assertTrue(self.lock_file.is_file())
        self.assertEqual(self.lock_file.read_text(encoding="utf-8").strip(), str(os.getpid()))
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "begun"}])
        self.assertEqual(self.query("SELECT * FROM observations"), [])


if __name__ == "__main__":
    unittest.main()
