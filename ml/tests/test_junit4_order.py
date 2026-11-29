"""Exercise generated suites with real Java 8/JUnit 4 fixtures, without Maven."""

import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from ml.scripts.junit4_order import (
    PACKAGE_PATH, SELECTOR, compile_ordered_suite, remove_injected_suite, verify_order,
)
from ml.scripts.prospective_features import canonical_json


ROOT = Path(__file__).resolve().parents[2]
JDK = ROOT / "data/processed/tools/temurin8/jdk8u504-b01"
JUNIT = Path.home() / ".m2/repository/junit/junit/4.12/junit-4.12.jar"
HAMCREST = Path.home() / ".m2/repository/org/hamcrest/hamcrest-core/1.3/hamcrest-core-1.3.jar"
JAVA = JDK / "bin" / ("java.exe" if os.name == "nt" else "java")
JAVAC = JDK / "bin" / ("javac.exe" if os.name == "nt" else "javac")
DEPENDENCIES = os.pathsep.join(map(str, (JUNIT, HAMCREST)))


@unittest.skipUnless(all(path.is_file() for path in (JAVA, JAVAC, JUNIT, HAMCREST)),
                     "Local Java 8, JUnit 4.12 and Hamcrest 1.3 are required")
class OrderedJUnit4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="ordered junit fixtures ")
        cls.addClassCleanup(temporary.cleanup)
        cls.fixture_root = Path(temporary.name)
        cls.fixture_classes = cls.fixture_root / "classes"
        cls.fixture_classes.mkdir()
        sources = []
        for name in ("A", "B"):
            source = cls.fixture_root / (name + ".java")
            source.write_text("package fixture; import org.junit.Test; public class " + name + " {\n"
                              + "@Test public void first() { System.out.println(\"fixture." + name + "#first\"); }\n"
                              + "@Test public void second() { System.out.println(\"fixture." + name + "#second\"); }\n"
                              + "}\n", encoding="utf-8")
            sources.append(source)
        custom = cls.fixture_root / "Custom.java"
        custom.write_text("package fixture; import org.junit.Test; import org.junit.runner.RunWith;\n"
                          "@RunWith(org.junit.runners.JUnit4.class) public class Custom {\n"
                          "@Test public void ordinary() {} }\n", encoding="utf-8")
        sources.append(custom)
        compiled = subprocess.run([str(JAVAC), "-encoding", "UTF-8", "-source", "8", "-target", "8",
                                   "-classpath", DEPENDENCIES, "-d", str(cls.fixture_classes), *map(str, sources)],
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        if compiled.returncode:
            raise AssertionError(compiled.stderr.decode("utf-8", errors="replace"))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ordered junit test ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.repository = self.directory / "repository"
        self.repository.mkdir()
        self.output = self.directory / "evidence"

    def compile(self, classes=None, order=None):
        classes = classes or ["fixture.A", "fixture.B"]
        order = order or list(reversed(classes))
        payload = {"target": {"run_id": "fixture-run"}, "candidate_classes": classes}
        digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
        self.decision = {"run_id": "fixture-run", "payload_sha256": digest, "payload": payload}
        ranking = {"run_id": "fixture-run", "decision_sha256": digest, "order": order}
        # Maven's classpath can include output directories which do not yet exist.
        classpath = os.pathsep.join((str(self.repository / "target/classes"), DEPENDENCIES))
        return compile_ordered_suite(self.repository, self.output, JDK, classpath, self.decision, ranking)

    def execute(self, plan):
        test_classes = self.repository / "target/test-classes"
        shutil.copytree(self.fixture_classes, test_classes, dirs_exist_ok=True)
        return subprocess.run([str(JAVA), "-classpath", os.pathsep.join((str(test_classes), DEPENDENCIES)),
                               "org.junit.runner.JUnitCore", plan["selector"]],
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)

    def test_real_suite_runs_complete_methods_in_ranked_class_order_and_cleans_up(self):
        plan = self.compile()
        self.assertEqual(plan["selector"], SELECTOR)
        self.assertFalse((self.repository / "target/test-classes/fixture/A.class").exists())
        result = self.execute(plan)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("OK (4 tests)", result.stdout)
        observed = [line.lstrip(".") for line in result.stdout.splitlines() if "fixture." in line]
        self.assertEqual([line.split("#")[0] for line in observed], ["fixture.B"] * 2 + ["fixture.A"] * 2)
        self.assertEqual(set(observed), {f"fixture.{name}#{method}" for name in ("A", "B") for method in ("first", "second")})
        self.assertEqual(verify_order(plan, self.decision["payload_sha256"]), ["fixture.B", "fixture.A"])
        rows = Path(plan["evidence"]["trace_path"]).read_text(encoding="ascii").splitlines()
        self.assertEqual([row.split("\t")[:3] for row in rows], [
            ["class_start", "1", "fixture.B"], ["class_end", "1", "fixture.B"],
            ["class_start", "2", "fixture.A"], ["class_end", "2", "fixture.A"],
        ])
        remove_injected_suite(plan, self.repository)
        self.assertTrue(all(not Path(row["injected_path"]).exists() for row in plan["evidence"]["class_files"]))
        self.assertTrue((self.repository / "target/test-classes/fixture/A.class").is_file())
        self.assertTrue(all(Path(row["path"]).is_file() for row in plan["evidence"]["class_files"]))
        self.assertEqual(verify_order(plan, self.decision["payload_sha256"]), plan["order"])
        second = self.output
        self.output = self.directory / "second-evidence"
        self.assertEqual(self.compile()["order"], plan["order"])
        self.assertTrue((second / "class-order.tsv").is_file())

    def test_custom_junit_runner_is_rejected_before_any_class_boundary(self):
        plan = self.compile(["fixture.Custom"])
        result = self.execute(plan)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Custom JUnit runner is unsupported: fixture.Custom", result.stdout + result.stderr)
        self.assertFalse(Path(plan["evidence"]["trace_path"]).exists())

    def test_existing_bytecode_collision_is_preserved(self):
        existing = self.repository / "target/test-classes" / PACKAGE_PATH / "TestRankOrderedTests.class"
        existing.parent.mkdir(parents=True)
        existing.write_bytes(b"existing bytecode")
        with self.assertRaisesRegex(ValueError, "collides"):
            self.compile()
        self.assertEqual(existing.read_bytes(), b"existing bytecode")

    def test_existing_source_collision_is_preserved(self):
        existing = self.repository / "src/test/java" / PACKAGE_PATH / "TestRankOrderRunner.java"
        existing.parent.mkdir(parents=True)
        existing.write_text("existing source", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "collides"):
            self.compile()
        self.assertEqual(existing.read_text(encoding="utf-8"), "existing source")

    def test_trace_rejects_wrong_order_digest_truncation_duplicates_and_clock_reversal(self):
        plan = self.compile()
        result = self.execute(plan)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        trace = Path(plan["evidence"]["trace_path"])
        original = trace.read_text(encoding="ascii")
        lines = original.splitlines(keepends=True)
        reversed_time = lines.copy()
        fields = reversed_time[1].rstrip("\n").split("\t")
        fields[4] = "1"
        reversed_time[1] = "\t".join(fields) + "\n"
        invalid = [original.replace("fixture.B", "fixture.A"),
                   original.replace(self.decision["payload_sha256"], "0" * 64),
                   "".join(lines[:-1]), original + lines[-1], "".join(reversed_time)]
        for content in invalid:
            with self.subTest(trace=content[:60]):
                trace.write_text(content, encoding="ascii")
                with self.assertRaises(ValueError):
                    verify_order(plan, self.decision["payload_sha256"])
        trace.write_text(original, encoding="ascii")
        self.assertEqual(verify_order(plan, self.decision["payload_sha256"]), plan["order"])

    def test_cleanup_refuses_changed_injected_bytecode(self):
        plan = self.compile()
        artifact = Path(plan["evidence"]["class_files"][0]["injected_path"])
        artifact.write_bytes(b"changed bytecode")
        with self.assertRaisesRegex(ValueError, "bytecode changed"):
            remove_injected_suite(plan, self.repository)
        self.assertEqual(artifact.read_bytes(), b"changed bytecode")
