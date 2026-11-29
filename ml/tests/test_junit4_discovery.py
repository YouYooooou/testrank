"""Discover compiled JUnit fixtures with Java 8 without executing their tests."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from ml.scripts.junit4_discovery import discover_tests


ROOT = Path(__file__).resolve().parents[2]
JDK = ROOT / "data/processed/tools/temurin8/jdk8u504-b01"
JUNIT = Path.home() / ".m2/repository/junit/junit/4.12/junit-4.12.jar"
HAMCREST = Path.home() / ".m2/repository/org/hamcrest/hamcrest-core/1.3/hamcrest-core-1.3.jar"
JAVA = JDK / "bin" / ("java.exe" if os.name == "nt" else "java")
JAVAC = JDK / "bin" / ("javac.exe" if os.name == "nt" else "javac")
DEPENDENCIES = os.pathsep.join(map(str, (JUNIT, HAMCREST)))


@unittest.skipUnless(all(path.is_file() for path in (JAVA, JAVAC, JUNIT, HAMCREST)),
                     "Local Java 8, JUnit 4.12 and Hamcrest 1.3 are required")
class JUnit4DiscoveryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temporary = tempfile.TemporaryDirectory(prefix="junit discovery fixtures ")
        cls.addClassCleanup(temporary.cleanup)
        cls.fixture_root = Path(temporary.name)
        cls.fixture_classes = cls.fixture_root / "classes"
        cls.fixture_classes.mkdir()
        cls.initializer_marker = cls.fixture_root / "class-initialized"
        cls.method_marker = cls.fixture_root / "test-executed"
        initializer = "static { try { java.nio.file.Files.write(java.nio.file.Paths.get(" + json.dumps(str(cls.initializer_marker)) + "), new byte[] {1}); } catch (java.io.IOException error) { throw new RuntimeException(error); } }"
        body = "try { java.nio.file.Files.write(java.nio.file.Paths.get(" + json.dumps(str(cls.method_marker)) + "), new byte[] {1}); } catch (java.io.IOException error) { throw new RuntimeException(error); }"
        definitions = {
            "fixture/TestRegular.java": "package fixture; public class TestRegular { " + initializer + " @org.junit.Test public void standard() { " + body + " } }",
            "fixture/BaseTest.java": "package fixture; public abstract class BaseTest { @org.junit.Test public void inherited() {} }",
            "fixture/InheritedTest.java": "package fixture; public class InheritedTest extends BaseTest {}",
            "fixture/PluralTests.java": "package fixture; public class PluralTests { @org.junit.Test public void plural() {} }",
            "fixture/SuffixTestCase.java": "package fixture; public class SuffixTestCase extends BaseTest {}",
            "fixture/IgnoredTest.java": "package fixture; @org.junit.Ignore public class IgnoredTest { @org.junit.Ignore @org.junit.Test public void ignored() {} }",
            "fixture/AbstractTest.java": "package fixture; public abstract class AbstractTest { @org.junit.Test public void abstractFixture() {} }",
            "fixture/UtilityTest.java": "package fixture; public class UtilityTest { public void helper() {} }",
            "fixture/Nonmatching.java": "package fixture; public class Nonmatching { @org.junit.Test public void outsideDefaultPattern() {} }",
            "fixture/Container.java": "package fixture; public class Container { public static class NestedTest { @org.junit.Test public void nested() {} } }",
            "fixture/HiddenHelperTest.java": "package fixture; class HiddenHelperTest { public void helper() {} }",
            "fixture/NonPublicTest.java": "package fixture; class NonPublicTest { @org.junit.Test public void hidden() {} }",
            "fixture/CustomTest.java": "package fixture; @org.junit.runner.RunWith(org.junit.runners.JUnit4.class) public class CustomTest { " + initializer + " @org.junit.Test public void test() {} }",
            "fixture/LegacyTest.java": "package fixture; public class LegacyTest extends junit.framework.TestCase { " + initializer + " public void testOldStyle() {} }",
            "fixture/SuiteTest.java": "package fixture; public class SuiteTest { " + initializer + " public static junit.framework.Test suite() { throw new AssertionError(\"suite must not execute\"); } }",
            "org/junit/jupiter/api/Test.java": "package org.junit.jupiter.api; @java.lang.annotation.Retention(java.lang.annotation.RetentionPolicy.RUNTIME) @java.lang.annotation.Target(java.lang.annotation.ElementType.METHOD) public @interface Test {}",
            "fixture/JupiterTest.java": "package fixture; public class JupiterTest { " + initializer + " @org.junit.jupiter.api.Test public void modern() {} }",
            "org/testng/annotations/Test.java": "package org.testng.annotations; @java.lang.annotation.Retention(java.lang.annotation.RetentionPolicy.RUNTIME) @java.lang.annotation.Target({java.lang.annotation.ElementType.METHOD, java.lang.annotation.ElementType.TYPE}) public @interface Test {}",
            "fixture/TestNgTest.java": "package fixture; public class TestNgTest { " + initializer + " @org.testng.annotations.Test public void testNgMethod() {} }",
            "fixture/InvalidPrivateTest.java": "package fixture; public class InvalidPrivateTest { " + initializer + " @org.junit.Test private void privateMethod() {} }",
            "fixture/InvalidStaticTest.java": "package fixture; public class InvalidStaticTest { " + initializer + " @org.junit.Test public static void staticMethod() {} }",
            "fixture/InvalidParameterTest.java": "package fixture; public class InvalidParameterTest { " + initializer + " @org.junit.Test public void parameterMethod(int value) {} }",
        }
        sources = []
        for relative, content in definitions.items():
            source = cls.fixture_root / "src" / relative
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(content, encoding="utf-8")
            sources.append(source)
        compiled = subprocess.run([str(JAVAC), "-encoding", "UTF-8", "-source", "8", "-target", "8",
                                   "-classpath", DEPENDENCIES, "-d", str(cls.fixture_classes), *map(str, sources)],
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
        if compiled.returncode:
            raise AssertionError(compiled.stdout.decode("utf-8", errors="replace") + compiled.stderr.decode("utf-8", errors="replace"))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="junit discovery test ")
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.repository = self.directory / "repository"
        self.test_classes = self.repository / "target/test-classes"
        self.test_classes.mkdir(parents=True)
        self.output = self.directory / "evidence"

    def copy_classes(self, *names):
        for name in names:
            relative = Path(name.replace(".", "/") + ".class")
            destination = self.test_classes / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.fixture_classes / relative, destination)

    def discover(self):
        classpath = os.pathsep.join((str(self.test_classes), str(self.repository / "target/classes"), DEPENDENCIES))
        return discover_tests(self.repository, self.output, JDK, classpath)

    def assert_no_execution(self):
        self.assertFalse(self.initializer_marker.exists(), "Discovery initialized a fixture class")
        self.assertFalse(self.method_marker.exists(), "Discovery executed a test method")

    def test_default_patterns_inheritance_ignored_and_exclusion_inventory(self):
        names = ("TestRegular", "BaseTest", "InheritedTest", "PluralTests", "SuffixTestCase", "IgnoredTest", "AbstractTest",
                 "UtilityTest", "Nonmatching", "Container", "Container$NestedTest", "HiddenHelperTest")
        self.copy_classes(*(f"fixture.{name}" for name in names))
        result = self.discover()
        self.assertEqual(result["schema_version"], 1)
        self.assertEqual(result["kind"], "automatic_junit4_bytecode_discovery")
        self.assertEqual(result["policy_version"], "junit4-default-surefire-discovery-v1")
        self.assertEqual(result["candidate_classes"], ["fixture.IgnoredTest", "fixture.InheritedTest",
                                                       "fixture.PluralTests", "fixture.SuffixTestCase", "fixture.TestRegular"])
        rows = {row["classname"]: row for row in result["inventory"]}
        self.assertEqual(len(rows), len(names))
        expected_reasons = {
            "BaseTest": "abstract_or_interface", "AbstractTest": "abstract_or_interface",
            "UtilityTest": "no_junit4_test_methods", "Nonmatching": "default_name_pattern_excluded",
            "Container": "default_name_pattern_excluded", "Container$NestedTest": "nested_class",
            "HiddenHelperTest": "not_public",
        }
        for name, reason in expected_reasons.items():
            with self.subTest(classname=name):
                self.assertEqual(rows["fixture." + name]["status"], "excluded")
                self.assertEqual(rows["fixture." + name]["reason"], reason)
        self.assertEqual(rows["fixture.InheritedTest"]["junit4_test_method_count"], 1)
        self.assertEqual(rows["fixture.InheritedTest"]["inherited_test_method_count"], 1)
        self.assertTrue(rows["fixture.IgnoredTest"]["ignored"])
        for row in result["inventory"]:
            path = Path(row["path"])
            self.assertEqual(path.stat().st_size, row["bytes"])
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), row["sha256"])
        evidence = result["evidence"]
        artifacts = [*evidence["source_files"], *evidence["class_files"], evidence["compiler_log"], evidence["scanner_log"]]
        self.assertTrue(evidence["source_files"] and evidence["class_files"])
        for artifact in artifacts:
            path = Path(artifact["path"])
            self.assertTrue(path.resolve().is_relative_to((self.output / "junit4-discovery").resolve()))
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), artifact["sha256"])
        self.assert_no_execution()

    def test_loading_and_inspection_never_initialize_or_execute_tests(self):
        self.copy_classes("fixture.TestRegular")
        self.assertEqual(self.discover()["candidate_classes"], ["fixture.TestRegular"])
        self.assert_no_execution()

    def test_custom_runner_is_refused_without_initialization(self):
        self.copy_classes("fixture.CustomTest")
        with self.assertRaisesRegex(ValueError, "@RunWith|Custom JUnit runner"):
            self.discover()
        self.assert_no_execution()

    def test_junit3_testcase_is_refused_without_initialization(self):
        self.copy_classes("fixture.LegacyTest")
        with self.assertRaisesRegex(ValueError, "JUnit3"):
            self.discover()
        self.assert_no_execution()

    def test_junit3_suite_factory_is_refused_without_execution(self):
        self.copy_classes("fixture.SuiteTest")
        with self.assertRaisesRegex(ValueError, "JUnit3|suite"):
            self.discover()
        self.assert_no_execution()

    def test_junit5_candidate_is_refused_without_initialization(self):
        self.copy_classes("org.junit.jupiter.api.Test", "fixture.JupiterTest")
        with self.assertRaisesRegex(ValueError, "JUnit5"):
            self.discover()
        self.assert_no_execution()

    def test_nonpublic_test_class_is_refused(self):
        self.copy_classes("fixture.NonPublicTest")
        with self.assertRaisesRegex(ValueError, "Non-public"):
            self.discover()
        self.assert_no_execution()

    def test_testng_candidate_is_refused_without_initialization(self):
        self.copy_classes("org.testng.annotations.Test", "fixture.TestNgTest")
        with self.assertRaisesRegex(ValueError, "TestNG"):
            self.discover()
        self.assert_no_execution()

    def test_private_junit4_method_is_refused(self):
        self.copy_classes("fixture.InvalidPrivateTest")
        with self.assertRaisesRegex(ValueError, "Invalid JUnit4"):
            self.discover()
        self.assert_no_execution()

    def test_static_junit4_method_is_refused(self):
        self.copy_classes("fixture.InvalidStaticTest")
        with self.assertRaisesRegex(ValueError, "Invalid JUnit4"):
            self.discover()
        self.assert_no_execution()

    def test_parameterized_junit4_method_is_refused(self):
        self.copy_classes("fixture.InvalidParameterTest")
        with self.assertRaisesRegex(ValueError, "Invalid JUnit4"):
            self.discover()
        self.assert_no_execution()

    def test_linked_candidate_bytecode_is_rejected(self):
        destination = self.test_classes / "fixture/TestRegular.class"
        destination.parent.mkdir()
        try:
            destination.symlink_to(self.fixture_classes / "fixture/TestRegular.class")
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Creating symbolic links is unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "link|symlink"):
            self.discover()
        self.assert_no_execution()

    def test_linked_output_is_rejected(self):
        self.copy_classes("fixture.TestRegular")
        external = self.directory / "external evidence"
        external.mkdir()
        try:
            self.output.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Creating symbolic links is unavailable: {error}")
        with self.assertRaisesRegex(ValueError, "link|symlink"):
            self.discover()
        self.assertEqual(list(external.iterdir()), [])

    def test_existing_evidence_is_never_overwritten(self):
        self.copy_classes("fixture.TestRegular")
        result = self.discover()
        scanner = Path(result["evidence"]["scanner_log"]["path"])
        original = scanner.read_bytes()
        with self.assertRaises((ValueError, FileExistsError)):
            self.discover()
        self.assertEqual(scanner.read_bytes(), original)
        self.assert_no_execution()


if __name__ == "__main__":
    unittest.main()
