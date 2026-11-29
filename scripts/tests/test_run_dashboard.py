"""Protect local service ownership and startup failure cleanup."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from scripts import run_dashboard as launcher


class DashboardLauncherTests(unittest.TestCase):
    def test_occupied_port_is_preserved_and_reported(self):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as existing:
            existing.bind(("127.0.0.1", 0))
            existing.listen()
            port = existing.getsockname()[1]
            with self.assertRaisesRegex(ValueError, "deja utilise"):
                launcher.require_free_ports(port)
            self.assertEqual(existing.getsockname()[1], port)

    def test_duplicate_or_privileged_ports_are_rejected(self):
        for ports in [(8091, 8091), (80, 8765), (8091, 65536)]:
            with self.subTest(ports=ports), self.assertRaises(ValueError):
                launcher.require_free_ports(*ports)

    def test_process_exit_prevents_ready_wait(self):
        process = Mock()
        process.poll.return_value = 1
        with patch.object(launcher, "build_opener") as opener:
            with self.assertRaisesRegex(RuntimeError, "arrete"):
                launcher.wait_ready("http://127.0.0.1:1/health", process)
        opener.return_value.open.assert_not_called()

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="testrank app tests ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.java_home = self.home / "jdk"
        java = self.java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
        java.parent.mkdir(parents=True)
        java.write_bytes(b"fixture")
        self.registry = self.home / "source.sqlite"
        self.registry.write_bytes(b"unchanged source")
        jar = self.home / launcher.JAR
        jar.parent.mkdir(parents=True)
        jar.write_bytes(b"fixture jar")
        index = self.home / "dashboard/dist/index.html"
        index.parent.mkdir(parents=True)
        index.write_text("fixture")
        self.args = ["run_dashboard.py", "--home", str(self.home), "--java-home", str(self.java_home),
                     "--registry", str(self.registry), "--no-browser"]

    def run_launcher(self, *extra):
        with patch.object(sys, "argv", self.args + list(extra)), \
                patch.object(launcher, "file_sha256", return_value=launcher.MODEL_SHA), \
                patch.object(launcher, "require_free_ports"), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return launcher.main()

    def test_backend_spawn_failure_stops_only_owned_ranker(self):
        ranker = Mock(pid=1234)
        ranker.poll.return_value = None
        with patch.object(launcher, "_spawn", side_effect=[ranker, OSError("cannot start Java")]), \
                patch.object(launcher, "wait_ready"), \
                patch.object(launcher, "_terminate_tree", return_value={"pid": 1234, "tree_stop_confirmed": True}) as stop:
            self.assertEqual(self.run_launcher(), 1)
        stop.assert_called_once_with(ranker)
        self.assertEqual(self.registry.read_bytes(), b"unchanged source")
        receipt = json.loads(next((self.home / "data/processed/app-runtime").glob("*/stopped.json")).read_text())
        self.assertEqual([row["name"] for row in receipt["processes"]], ["ranking"])
        self.assertTrue(receipt["terminations"][0]["tree_stop_confirmed"])

    def test_missing_registry_starts_nothing_and_creates_no_empty_file(self):
        self.registry.unlink()
        with patch.object(launcher, "_spawn") as spawn:
            self.assertEqual(self.run_launcher(), 1)
        spawn.assert_not_called()
        self.assertFalse(self.registry.exists())
        self.assertFalse((self.home / "data").exists())

    def test_failed_build_starts_no_service(self):
        with patch.object(launcher, "build_application", side_effect=subprocess.CalledProcessError(1, "build")), \
                patch.object(launcher, "_spawn") as spawn:
            self.assertEqual(self.run_launcher("--build"), 1)
        spawn.assert_not_called()

    def test_shutdown_waits_for_cooperative_job_cancellation(self):
        job_id = "00000000-0000-4000-8000-000000000001"
        responses = [io.BytesIO(json.dumps([{"id": job_id, "status": "running"}]).encode()),
                     io.BytesIO(b"{}"),
                     io.BytesIO(json.dumps([{"id": job_id, "status": "cancelled"}]).encode())]
        opener = Mock()
        opener.open.side_effect = responses
        with patch.object(launcher, "build_opener", return_value=opener), patch.object(launcher.time, "sleep"):
            result = launcher.cancel_active_jobs("http://127.0.0.1:8091")
        self.assertEqual(result, {"confirmed": True, "requested": [job_id]})
        request = opener.open.call_args_list[1].args[0]
        self.assertEqual(request.get_method(), "POST")
        self.assertTrue(request.full_url.endswith("/" + job_id + "/cancel"))

    def test_shutdown_does_not_claim_cancelled_when_backend_is_unreachable(self):
        opener = Mock()
        opener.open.side_effect = OSError("backend gone")
        with patch.object(launcher, "build_opener", return_value=opener):
            result = launcher.cancel_active_jobs("http://127.0.0.1:8091")
        self.assertFalse(result["confirmed"])
        self.assertIn("backend gone", result["error"])

    def test_shutdown_with_old_consultation_backend_is_compatible(self):
        opener = Mock()
        opener.open.side_effect = HTTPError("http://127.0.0.1:8091/api/jobs", 404, "Not found", {}, None)
        with patch.object(launcher, "build_opener", return_value=opener):
            result = launcher.cancel_active_jobs("http://127.0.0.1:8091")
        self.assertTrue(result["confirmed"])
        self.assertFalse(result["supported"])


if __name__ == "__main__":
    unittest.main()
