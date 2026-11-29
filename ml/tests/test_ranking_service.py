"""Exercise the local ranking API over HTTP with the real Nov 13 decisions."""
from contextlib import closing
import hashlib
import importlib.util
import json
from pathlib import Path
import socket
import sqlite3
from threading import Thread
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[2]
CAMPAIGN = ROOT / "data/processed/expansion/2026-11-13-model"
MODEL = ROOT / "data/processed/models/2026-11-13/logistic.json"
SNAPSHOT = CAMPAIGN / "prospective-snapshot-model-2026-11-13.sqlite"
RESULTS = ROOT / "docs/data-expansion/2026-11-13-model/results.json"


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@unittest.skipUnless(all(importlib.util.find_spec(name) is not None for name in ("fastapi", "uvicorn")),
                     "Optional local ranking service dependencies are not installed")
class RankingServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all(path.is_file() for path in (MODEL, SNAPSHOT, RESULTS)):
            raise unittest.SkipTest("Local Nov 13 replay artifacts are unavailable")
        results = json.loads(RESULTS.read_text(encoding="utf-8"))
        cls.model_sha = results["model_sha256"]
        cls.snapshot_sha = results["snapshot_sha256"]
        cls.replay_cases = []
        for result in results["runs"]:
            run_id = result["run_id"]
            receipt = CAMPAIGN / "preexecution-scores" / (run_id + ".json")
            if not receipt.is_file():
                raise unittest.SkipTest("Local Nov 13 score receipts are unavailable")
            cls.replay_cases.append((run_id, receipt, result["score_receipt"]["sha256"]))
        if len(cls.replay_cases) != 4:
            raise AssertionError("The recorded replay cohort should contain four decisions")

        import uvicorn
        from ml.ranking_service import create_app

        cls.create_app = staticmethod(create_app)
        app = create_app(MODEL, cls.model_sha, SNAPSHOT, cls.snapshot_sha)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        cls.addClassCleanup(sock.close)
        sock.bind(("127.0.0.1", 0))
        cls.base = f"http://127.0.0.1:{sock.getsockname()[1]}"
        cls.http = build_opener(ProxyHandler({}))
        config = uvicorn.Config(app, log_level="error", access_log=False, timeout_graceful_shutdown=2)
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)

        def stop():
            server.should_exit = True
            thread.join(timeout=5)
            if thread.is_alive():
                server.force_exit = True
                thread.join(timeout=2)
            if thread.is_alive():
                raise AssertionError("Local ranking service did not stop")

        thread.start()
        cls.addClassCleanup(stop)
        deadline = time.monotonic() + 10
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise AssertionError("Local ranking service did not start")
            time.sleep(0.02)

    def request(self, path, document=None, *, raw=None, content_type="application/json"):
        if raw is not None and document is not None:
            raise ValueError("Specify JSON or raw request, not both")
        data = raw if raw is not None else (json.dumps(document).encode("utf-8") if document is not None else None)
        headers = {"Content-Type": content_type} if data is not None else {}
        request = Request(self.base + path, data=data, headers=headers)
        try:
            response = self.http.open(request, timeout=5)
        except HTTPError as exc:
            response = exc
        except URLError as exc:
            self.fail(f"Loopback API request failed: {exc.reason}")
        with response:
            return response.code, json.load(response)

    def test_health_reports_pinned_artifacts(self):
        code, body = self.request("/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["model_status"], "pilot")
        self.assertEqual(body["model_sha256"], self.model_sha)
        self.assertEqual(body["snapshot_sha256"], self.snapshot_sha)

    def test_replays_four_real_decisions_without_changing_snapshot(self):
        before = SNAPSHOT.stat().st_mtime_ns
        for run_id, path, receipt_sha in self.replay_cases:
            with self.subTest(run_id=run_id):
                self.assertEqual(sha(path), receipt_sha)
                expected = json.loads(path.read_text(encoding="utf-8"))
                request = {"run_id": run_id, "decision_sha256": expected["decision_sha256"]}
                status, ranked = self.request("/rank", request)
                self.assertEqual(status, 200)
                self.assertEqual(ranked["schema_version"], 1)
                self.assertEqual(ranked["snapshot_sha256"], self.snapshot_sha)
                for field in ("run_id", "decision_sha256", "model_sha256", "scores", "order"):
                    self.assertEqual(ranked[field], expected[field])
                self.assertEqual(self.request("/rank", request), (200, ranked))
        self.assertEqual(SNAPSHOT.stat().st_mtime_ns, before)
        self.assertEqual(sha(SNAPSHOT), self.snapshot_sha)
        for suffix in ("-journal", "-wal", "-shm"):
            self.assertFalse(Path(str(SNAPSHOT) + suffix).exists())

    def test_unknown_decision_and_wrong_digest(self):
        self.assertEqual(self.request("/rank", {"run_id": "not-a-recorded-decision", "decision_sha256": "0" * 64})[0], 404)
        run_id, path, _ = self.replay_cases[0]
        correct = json.loads(path.read_text(encoding="utf-8"))["decision_sha256"]
        wrong = "0" * 64 if correct != "0" * 64 else "1" * 64
        self.assertEqual(self.request("/rank", {"run_id": run_id, "decision_sha256": wrong})[0], 409)

    def test_bad_shape_or_client_chosen_features_are_rejected(self):
        run_id, path, _ = self.replay_cases[0]
        correct = json.loads(path.read_text(encoding="utf-8"))["decision_sha256"]
        valid = {"run_id": run_id, "decision_sha256": correct}
        for request in ({"run_id": run_id}, {**valid, "decision_sha256": "not-a-digest"},
                        {**valid, "label": 1}, {**valid, "payload": {"features": {}}}):
            with self.subTest(request=request):
                self.assertEqual(self.request("/rank", request)[0], 422)
    def test_rejects_malformed_duplicate_nonfinite_oversize_and_wrong_media_type(self):
        for malformed in (b'{"run_id":', b'{"run_id":"one","run_id":"two"}', b'{"run_id":NaN}', b'\xff'):
            with self.subTest(raw=malformed):
                self.assertEqual(self.request("/rank", raw=malformed)[0], 400)
        self.assertEqual(self.request("/rank", raw=b" " * 4096)[0], 413)
        self.assertEqual(self.request("/rank", raw=b"{}", content_type="text/plain")[0], 415)

    def test_historical_decisions_without_a_plan_or_before_training_are_rejected(self):
        ids = ("lp-20261031-04-history-heap512", "lp-20261101-01-dfdb375")
        with closing(sqlite3.connect(SNAPSHOT.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as database:
            for run_id in ids:
                with self.subTest(run_id=run_id):
                    row = database.execute("SELECT payload_sha256 FROM decisions WHERE run_id=?", (run_id,)).fetchone()
                    self.assertIsNotNone(row)
                    self.assertEqual(self.request("/rank", {"run_id": run_id, "decision_sha256": row[0]})[0], 422)

    def test_startup_refuses_wrong_model_or_snapshot_pin(self):
        wrong = "0" * 64
        with self.assertRaises(ValueError):
            self.create_app(MODEL, wrong, SNAPSHOT, self.snapshot_sha)
        with self.assertRaises(ValueError):
            self.create_app(MODEL, self.model_sha, SNAPSHOT, wrong)


if __name__ == "__main__":
    unittest.main()
