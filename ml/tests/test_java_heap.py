"""Optional child-JVM heap settings, without launching Java or real Maven."""

import json
import os
import unittest
from unittest.mock import patch

from ml.scripts import run_maven_capture as runner
from ml.tests import test_run_maven_capture as runner_fixtures


class JavaHeapTests(unittest.TestCase):
    def setUp(self):
        self.fixture = runner_fixtures.MavenCaptureTests(
            "test_lifecycle_preserves_failure_results_with_zero_process_exit"
        )
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def test_heap_option_preserves_parent_and_existing_child_options(self):
        with patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "-Dfixture.keep=true -Xmx64m"}):
            parent = os.environ.copy()
            environment, _, _ = runner._environment(None, 512)
            self.assertEqual(environment["JAVA_TOOL_OPTIONS"], "-Dfixture.keep=true -Xmx64m -Xmx512m")
            self.assertEqual(os.environ.copy(), parent)
            unchanged, _, _ = runner._environment(None)
            self.assertEqual(unchanged["JAVA_TOOL_OPTIONS"], parent["JAVA_TOOL_OPTIONS"])
            self.assertIsNot(environment, os.environ)

        with patch.dict(os.environ):
            os.environ.pop("JAVA_TOOL_OPTIONS", None)
            parent = os.environ.copy()
            for limit in (32, 32768):
                with self.subTest(limit=limit):
                    environment, _, _ = runner._environment(None, limit)
                    self.assertEqual(environment["JAVA_TOOL_OPTIONS"], f"-Xmx{limit}m")
                    self.assertEqual(os.environ.copy(), parent)

    def test_invalid_heap_options_fail_before_probes_begin_or_output(self):
        invalid = (True, False, -1, 0, 31, 32769, 512.0, "512", float("nan"), float("inf"))
        with patch.object(runner, "_versions") as versions, \
             patch.object(runner, "_spawn") as spawn:
            for limit in invalid:
                with self.subTest(limit=limit), self.assertRaises(ValueError):
                    self.fixture.capture(java_max_heap_mb=limit)
        versions.assert_not_called()
        spawn.assert_not_called()
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])
        self.assertFalse(self.fixture.output.exists())

    def test_probes_fake_maven_and_executor_share_selected_child_heap(self):
        # Add one public fixture value to this temporary fake's output only.
        original = self.fixture.fake_python.read_text(encoding="utf-8")
        self.fixture.fake_python.write_text(
            "import json, os\n"
            "print(json.dumps({'heap_options': os.environ.get('JAVA_TOOL_OPTIONS')}), flush=True)\n"
            + original,
            encoding="utf-8",
        )
        public_versions = {"fixture": "public versions"}
        with patch.dict(os.environ, {"JAVA_TOOL_OPTIONS": "-Dfixture.keep=true"}):
            parent = os.environ.copy()
            with patch.object(runner, "_versions", return_value=public_versions) as versions:
                result = self.fixture.capture(
                    java_max_heap_mb=256,
                    record_decision=True,
                    tests="example.A,example.B",
                )
            self.assertEqual(os.environ.copy(), parent)

        self.assertEqual(result["status"], "collected")
        log = self.fixture.assert_recorded(result)
        expected = "-Dfixture.keep=true -Xmx256m"
        self.assertEqual(versions.call_args.args[3]["JAVA_TOOL_OPTIONS"], expected)
        self.assertEqual(json.loads(log.splitlines()[0])["heap_options"], expected)
        self.assertEqual(result["selected_java_max_heap_mb"], 256)
        self.assertEqual(result["versions"], public_versions)
        executor = json.loads(self.fixture.query(
            "SELECT value_json FROM provenance WHERE scope=? AND key='executor'", ("run-1",)
        )[0]["value_json"])
        self.assertEqual(executor["java_max_heap_mb"], 256)
        self.assertEqual(executor["versions"], public_versions)
        self.assertFalse(any(argument.startswith("-Xmx") for argument in result["command"]))
        self.assertIs(result["decision"]["payload"]["model_used"], False)

    def test_cli_heap_option_reaches_runner(self):
        arguments = ["run_maven_capture.py", "--repository", str(self.fixture.repository),
                     "--project", "example@demo", "--run-id", "run-1",
                     "--java-max-heap-mb", "1024"]
        with patch.object(runner.sys, "argv", arguments), \
             patch.object(runner, "run_maven_capture", return_value={"runner_exit_code": 0}) as capture, \
             patch("builtins.print"):
            self.assertEqual(runner.main(), 0)
        self.assertEqual(capture.call_args.kwargs["java_max_heap_mb"], 1024)
        self.assertEqual(self.fixture.query("SELECT * FROM runs"), [])


if __name__ == "__main__":
    unittest.main()
