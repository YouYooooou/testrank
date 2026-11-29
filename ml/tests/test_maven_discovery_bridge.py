"""Verify discovery preparation, sealed selection and report completeness."""

import json
import base64
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from ml.tests import test_run_maven_ranking as ranking_fixtures


@unittest.skipUnless(ranking_fixtures.HAS_API, "Optional local ranking dependencies are required")
class AutomaticMavenDiscoveryTests(unittest.TestCase):
    git = ranking_fixtures.CurrentMavenRankingTests.git
    query = ranking_fixtures.CurrentMavenRankingTests.query
    ranking = ranking_fixtures.CurrentMavenRankingTests.ranking

    def setUp(self):
        ranking_fixtures.CurrentMavenRankingTests.setUp(self)
        self.config = {"policy_version": "junit4-default-surefire-discovery-v1",
                       "repository": str(self.repository),
                       "test_output_directory": str(self.repository / "target/test-classes"),
                       "selection": "default-surefire-junit4",
                       "pom_sha256": self.bridge.file_sha256(self.repository / "pom.xml")}
        # The preparation invocation compiles without producing test results.
        original = self.fake_python.read_text(encoding="utf-8")
        self.fake_python.write_text(original.replace("target = pathlib.Path('target')", """
if 'test-compile' in sys.argv:
    compiled = pathlib.Path('target/test-classes')
    compiled.mkdir(parents=True)
    (compiled / 'Fresh.class').write_bytes(b'compiled fixture')
    sys.exit(0)
target = pathlib.Path('target')
"""), encoding="utf-8")

    def capture(self, **kwargs):
        from contextlib import redirect_stdout
        options = {"output_dir": self.output, "timeout_seconds": 20,
                   "discovery_config": self.config, "junit_classpath": "fixture-classpath"}
        options.update(kwargs)
        with redirect_stdout(self.console):
            return self.bridge.capture_current(self.database, self.repository, "example@demo", None,
                                               self.maven, self.java_home, **options)

    def discovered(self, repository, output, java, classpath):
        self.assertEqual(self.query("SELECT * FROM runs"), [])
        self.assertTrue((repository / "target/test-classes/Fresh.class").is_file())
        self.assertFalse((repository / "target/surefire-reports").exists())
        return {"kind": "automatic_junit4_bytecode_discovery",
                "policy_version": "junit4-default-surefire-discovery-v1",
                "candidate_classes": self.classes, "inventory": []}

    def test_fresh_build_manifest_is_sealed_before_scoring_and_xml_matches(self):
        old = self.repository / "target/test-classes/DeletedTest.class"
        old.parent.mkdir(parents=True)
        old.write_bytes(b"stale bytecode")
        with patch.object(self.bridge, "discover_tests", side_effect=self.discovered), \
                patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            summary = self.capture()
        proof = Path(summary["ranking_path"]).parent
        self.assertEqual((proof / "previous-target/test-classes/DeletedTest.class").read_bytes(), b"stale bytecode")
        self.assertFalse(old.exists())
        self.assertTrue(summary["candidate_population_verified"])
        payload = self.decisions[0]["payload"]
        self.assertEqual(payload["candidate_population_source"], "automatic_junit4_bytecode_discovery")
        self.assertEqual(payload["candidate_selection"]["manifest_sha256"], self.bridge.file_sha256(proof / "discovery.json"))
        prep = json.loads((proof / "discovery-compile.json").read_text())
        self.assertEqual(prep["status"], "compiled")
        self.assertIn("test-compile", prep["command"])
        self.assertIn("-DskipTests=true", prep["command"])
        self.assertEqual(self.query("SELECT count(*) AS n FROM provenance WHERE key='candidate_discovery'"), [{"n": 1}])

    def test_wrong_project_configuration_starts_no_process_or_archive(self):
        old = self.repository / "target/preserved"
        old.parent.mkdir()
        old.write_bytes(b"keep")
        with patch.object(self.bridge, "_spawn") as spawn:
            with self.assertRaisesRegex(ValueError, "configuration differs"):
                self.capture(discovery_config={**self.config, "pom_sha256": "0" * 64})
        spawn.assert_not_called()
        self.assertEqual(old.read_bytes(), b"keep")
        self.assertFalse(self.output.exists())

    def test_compilation_failure_leaves_logs_and_no_run(self):
        self.mode.write_text("nonzero_empty")
        # Inject a real failure in the separate preparation process.
        self.fake_python.write_text(self.fake_python.read_text().replace(
            "if 'test-compile' in sys.argv:", "if 'test-compile' in sys.argv:\n    sys.exit(9)"))
        with patch.object(self.bridge, "discover_tests") as discover:
            with self.assertRaisesRegex(self.bridge.PreparationError, "inspect"):
                self.capture()
        discover.assert_not_called()
        self.assertEqual(self.query("SELECT * FROM runs"), [])
        receipt = json.loads(next(self.output.glob("*/discovery-compile.json")).read_text())
        self.assertEqual(receipt["exit_code"], 9)
        self.assertEqual(receipt["status"], "failed")
        self.assertFalse((self.repository / ".git/testrank-capture.lock").exists())

    def test_unknown_process_stop_keeps_repository_lock(self):
        lock = self.repository / ".git/testrank-capture.lock"
        self.addCleanup(lambda: lock.unlink(missing_ok=True))
        with patch.object(self.bridge, "_compile_for_discovery", side_effect=self.bridge.PreparationError("stop unknown", True)):
            with self.assertRaisesRegex(self.bridge.PreparationError, "stop unknown"):
                self.capture()
        self.assertTrue(lock.exists())
        self.assertEqual(self.query("SELECT * FROM runs"), [])

    def test_termination_exception_still_keeps_repository_lock(self):
        lock = self.repository / ".git/testrank-capture.lock"
        self.addCleanup(lambda: lock.unlink(missing_ok=True))
        process = Mock(pid=12345)
        process.wait.side_effect = subprocess.TimeoutExpired("fixture compile", 20)
        with patch.object(self.bridge, "_spawn", return_value=process), \
                patch.object(self.bridge, "_terminate_tree", side_effect=OSError("stop failed")):
            with self.assertRaises(self.bridge.PreparationError) as raised:
                self.capture()
        self.assertTrue(raised.exception.manual_cleanup_required)
        self.assertTrue(lock.exists())
        receipt = json.loads(next(self.output.glob("*/discovery-compile.json")).read_text())
        self.assertEqual(receipt["termination_error"], "stop failed")

    def test_cli_decodes_configuration_with_windows_paths(self):
        config = {**self.config, "repository": r"C:\Users\élève\Projet avec espaces"}
        encoded = base64.b64encode(json.dumps(config, ensure_ascii=False).encode("utf-8")).decode("ascii")
        arguments = ["run_maven_ranking.py", "--repository", str(self.repository), "--project", "fixture",
                     "--maven", str(self.maven), "--java-home", str(self.java_home),
                     "--discovery-config-base64", encoded]
        with patch.object(sys, "argv", arguments), \
                patch.object(self.bridge, "capture_current", return_value={"runner_exit_code": 0}) as capture:
            self.assertEqual(self.bridge.main(), 0)
        self.assertEqual(capture.call_args.kwargs["discovery_config"], config)
        self.assertIsNone(capture.call_args.args[3])

    def test_extra_reported_class_fails_population_verification(self):
        self.classes = ["example.A"]
        with patch.object(self.bridge, "discover_tests", side_effect=self.discovered), \
                patch.object(self.bridge, "_rank_over_http", side_effect=self.ranking):
            summary = self.capture()
        self.assertFalse(summary["candidate_population_verified"])
        self.assertEqual(summary["runner_exit_code"], 1)
        self.assertIn("population_verification_error", summary)

    def test_tracked_target_is_preserved(self):
        tracked = self.repository / "target/kept.txt"
        tracked.parent.mkdir()
        tracked.write_bytes(b"tracked source")
        self.git("add", "-f", "target/kept.txt")
        self.git("-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid", "commit", "-qm", "tracked target")
        with patch.object(self.bridge, "_spawn") as spawn:
            with self.assertRaisesRegex(ValueError, "tracked source"):
                self.capture()
        spawn.assert_not_called()
        self.assertEqual(tracked.read_bytes(), b"tracked source")


if __name__ == "__main__":
    unittest.main()
