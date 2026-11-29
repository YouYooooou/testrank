"""Discover compiled, default-pattern JUnit 4 tests without executing them."""

from __future__ import annotations

from contextlib import ExitStack
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
import re
import subprocess

if __package__:
    from .junit4_order import _regular_path
    from .prospective_features import validate_classes
    from .target_snapshot import file_sha256
else:
    from junit4_order import _regular_path
    from prospective_features import validate_classes
    from target_snapshot import file_sha256


POLICY = "junit4-default-surefire-discovery-v1"
PATTERNS = ("Test*.class", "*Test.class", "*Tests.class", "*TestCase.class")
MAX_ENTRIES = 20_000
MAX_CLASS_BYTES = 16 * 1024 * 1024
MAX_DIRECTORY_BYTES = 256 * 1024 * 1024
SCANNER = "io.testrank.discovery.TestRankDiscovery"

SCANNER_SOURCE = r"""package io.testrank.discovery;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.lang.annotation.Annotation;
import java.lang.reflect.AnnotatedElement;
import java.lang.reflect.Method;
import java.lang.reflect.Modifier;
import java.util.HashSet;
import java.util.Set;
import org.junit.Ignore;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.model.FrameworkMethod;
import org.junit.runners.model.TestClass;

public final class TestRankDiscovery {
    private static String unsupportedFramework(AnnotatedElement element, Set<Class<?>> visited) {
        for (Annotation annotation : element.getDeclaredAnnotations()) {
            Class<?> type = annotation.annotationType();
            String name = type.getName();
            if (name.startsWith("org.junit.jupiter.") || name.startsWith("org.junit.platform.")) {
                return "junit5_annotations";
            }
            if (name.startsWith("org.testng.annotations.")) {
                return "testng_annotations";
            }
            if (!name.startsWith("java.lang.annotation.") && visited.add(type)) {
                if (visited.size() > 256) {
                    throw new IllegalArgumentException("Annotation inventory exceeds limit");
                }
                String framework = unsupportedFramework(type, visited);
                if (framework != null) {
                    return framework;
                }
            }
        }
        return null;
    }

    private static void row(String name, String status, String reason, int tests,
                            int inherited, boolean ignored, int ignoredMethods) {
        System.out.println(name + "\t" + status + "\t" + reason + "\t" + tests
                + "\t" + inherited + "\t" + ignored + "\t" + ignoredMethods);
    }

    private static void inspect(String name, File output) {
        try {
            Class<?> type = Class.forName(name, false, TestRankDiscovery.class.getClassLoader());
            if (!new File(type.getProtectionDomain().getCodeSource().getLocation().toURI()).getCanonicalFile().equals(output)) {
                row(name, "unsupported", "class_resolution_outside_test_output", 0, 0, false, 0);
                return;
            }
            int modifiers = type.getModifiers();
            if (type.isInterface() || Modifier.isAbstract(modifiers)) {
                row(name, "excluded", "abstract_or_interface", 0, 0, false, 0);
                return;
            }
            if (type.getAnnotation(RunWith.class) != null) {
                row(name, "unsupported", "custom_junit_runner", 0, 0, false, 0);
                return;
            }
            if (junit.framework.Test.class.isAssignableFrom(type)) {
                row(name, "unsupported", "junit3_testcase", 0, 0, false, 0);
                return;
            }
            // Public inherited methods are inspected without invoking them.
            for (Method method : type.getMethods()) {
                if (method.getName().equals("suite") && method.getParameterTypes().length == 0
                        && Modifier.isStatic(method.getModifiers())
                        && junit.framework.Test.class.isAssignableFrom(method.getReturnType())) {
                    row(name, "unsupported", "junit3_suite", 0, 0, false, 0);
                    return;
                }
            }
            for (Class<?> current = type; current != null; current = current.getSuperclass()) {
                String framework = unsupportedFramework(current, new HashSet<Class<?>>());
                if (framework != null) {
                    row(name, "unsupported", framework, 0, 0, false, 0);
                    return;
                }
                for (Method method : current.getDeclaredMethods()) {
                    framework = unsupportedFramework(method, new HashSet<Class<?>>());
                    if (framework != null) {
                        row(name, "unsupported", framework, 0, 0, false, 0);
                        return;
                    }
                }
            }
            // JUnit's own metadata also preserves annotated parent methods
            // when an unannotated override hides them from getMethods().
            int tests = 0;
            int inherited = 0;
            int ignoredMethods = 0;
            for (FrameworkMethod method : new TestClass(type).getAnnotatedMethods(Test.class)) {
                Method reflected = method.getMethod();
                if (!Modifier.isPublic(reflected.getModifiers()) || Modifier.isStatic(reflected.getModifiers())
                        || reflected.getReturnType() != Void.TYPE || reflected.getParameterTypes().length != 0) {
                    row(name, "unsupported", "invalid_junit4_method", 0, 0, false, 0);
                    return;
                }
                tests++;
                if (method.getDeclaringClass() != type) {
                    inherited++;
                }
                if (method.getAnnotation(Ignore.class) != null) {
                    ignoredMethods++;
                }
            }
            if (!Modifier.isPublic(modifiers)) {
                row(name, tests > 0 ? "unsupported" : "excluded",
                        tests > 0 ? "non_public_test_class" : "not_public", tests, inherited, false, ignoredMethods);
                return;
            }
            row(name, tests > 0 ? "candidate" : "excluded",
                    tests > 0 ? "junit4_test_methods" : "no_junit4_test_methods",
                    tests, inherited, type.getAnnotation(Ignore.class) != null, ignoredMethods);
        } catch (Exception | LinkageError failure) {
            System.err.println("Cannot inspect " + name + ": " + failure.getClass().getSimpleName());
            row(name, "unsupported", "reflection_failed", 0, 0, false, 0);
        }
    }

    public static void main(String[] args) throws Exception {
        File output = new File(args[0]).getCanonicalFile();
        try (BufferedReader names = new BufferedReader(new FileReader(args[1]))) {
            String name;
            while ((name = names.readLine()) != null) {
                inspect(name, output);
            }
        }
    }
}
"""


def _class_inventory(directory: Path) -> list[dict]:
    inventory, total, entries = [], 0, 0
    for current, directories, files in os.walk(directory, followlinks=False):
        entries += len(directories) + len(files)
        if entries > MAX_ENTRIES:
            raise ValueError("Discovery directory inventory exceeds the entry limit")
        for name in directories + files:
            _regular_path(Path(current) / name)
        for name in sorted(files):
            if not name.endswith(".class"):
                continue
            path = Path(current) / name
            size = path.stat().st_size
            total += size
            if not path.is_file() or size > MAX_CLASS_BYTES or total > MAX_DIRECTORY_BYTES:
                raise ValueError("Discovery bytecode exceeds the supported size limit")
            relative = path.relative_to(directory).as_posix()
            classname = relative[:-6].replace("/", ".")
            reason = "nested_class" if "$" in name else "default_name_pattern_excluded"
            row = {"path": str(path), "relative_path": relative, "classname": classname,
                   "sha256": file_sha256(path), "bytes": size,
                   "status": "excluded", "reason": reason}
            if "$" not in name and any(fnmatchcase(name, pattern) for pattern in PATTERNS):
                if not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*", classname):
                    raise ValueError(f"Unsupported binary class name: {classname}")
                row.update(status="pending", reason="requires_junit4_inspection")
            inventory.append(row)
    return sorted(inventory, key=lambda row: row["relative_path"])


def _run_logged(command: list[str], log: Path, error_log: Path | None = None) -> None:
    with ExitStack() as stack:
        stream = stack.enter_context(log.open("xb"))
        errors = stack.enter_context(error_log.open("xb")) if error_log is not None else subprocess.STDOUT
        try:
            result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=errors, timeout=90)
        except subprocess.TimeoutExpired:
            raise ValueError(f"Discovery subprocess timed out; see {log}") from None
    if result.returncode:
        raise ValueError(f"Discovery subprocess failed with code {result.returncode}; see {log}")
    if any(path.stat().st_size > 8 * 1024 * 1024 for path in (log, error_log) if path is not None):
        raise ValueError("Discovery subprocess log exceeds the supported size limit")


def discover_tests(repository, output, java_home, junit_classpath) -> dict:
    """Inspect a freshly compiled test output with default Surefire patterns.

    The caller owns compilation, repository locking, and validation of the
    effective Surefire configuration. No test or candidate constructor runs.
    """
    repository, output, java_home = (Path(value).absolute() for value in (repository, output, java_home))
    for path in (repository, output, java_home):
        _regular_path(path)
    repository, java_home = repository.resolve(strict=True), java_home.resolve(strict=True)
    output = output.resolve()
    if output.is_relative_to(repository):
        raise ValueError("Discovery evidence must be outside the Maven working tree")
    test_output = repository / "target/test-classes"
    _regular_path(test_output)
    if not test_output.is_dir():
        raise ValueError("Compile tests before discovery; target/test-classes is missing")
    if not isinstance(junit_classpath, str) or not junit_classpath:
        raise ValueError("Provide the resolved JUnit test classpath")
    entries = junit_classpath.split(os.pathsep)
    if len(entries) > 1024 or any(not entry for entry in entries):
        raise ValueError("Discovery classpath contains empty or too many entries")
    classpath, classpath_evidence = [], []
    for raw in (str(test_output), str(repository / "target/classes"), *entries):
        path = Path(raw).absolute()
        _regular_path(path)
        path = path.resolve()
        if str(path) in classpath:
            continue
        classpath.append(str(path))
        if path.is_file():
            if path.suffix.lower() != ".jar" or path.stat().st_size > 512 * 1024 * 1024:
                raise ValueError("Discovery dependencies must be bounded JAR files or class directories")
            classpath_evidence.append({"path": str(path), "kind": "jar", "sha256": file_sha256(path), "bytes": path.stat().st_size})
        elif path.is_dir():
            classpath_evidence.append({"path": str(path), "kind": "directory", "classes": _class_inventory(path)})
        elif path == repository / "target/classes":
            classpath_evidence.append({"path": str(path), "kind": "absent_main_output"})
        else:
            raise ValueError(f"Discovery classpath entry does not exist: {path}")
    inventory = next(entry["classes"] for entry in classpath_evidence if entry["path"] == str(test_output))
    inventory = [row.copy() for row in inventory]
    javac = java_home / "bin" / ("javac.exe" if os.name == "nt" else "javac")
    java = java_home / "bin" / ("java.exe" if os.name == "nt" else "java")
    if not javac.is_file() or not java.is_file():
        raise ValueError("Discovery requires a Java home containing java and javac")
    generated = output / "junit4-discovery"
    _regular_path(generated)
    generated.mkdir(parents=True, exist_ok=False)
    classes = generated / "classes"
    classes.mkdir()
    source = generated / "TestRankDiscovery.java"
    with source.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(SCANNER_SOURCE)
    requested = [row["classname"] for row in inventory if row["status"] == "pending"]
    names = generated / "class-names.txt"
    with names.open("x", encoding="ascii", newline="\n") as stream:
        stream.write("".join(name + "\n" for name in requested))
    compiler_log = generated / "javac.log"
    compile_command = [str(javac), "-encoding", "UTF-8", "-source", "8", "-target", "8", "-proc:none",
                       "-classpath", os.pathsep.join(classpath), "-d", str(classes), str(source)]
    _run_logged(compile_command, compiler_log)
    compiled = sorted(classes.rglob("*.class"))
    if [path.relative_to(classes).as_posix() for path in compiled] != [SCANNER.replace(".", "/") + ".class"]:
        raise ValueError("Discovery compiler produced an unexpected class inventory")
    scanner_log = generated / "scanner.log"
    scanner_rows = generated / "scanner.tsv"
    scan_command = [str(java), "-Xmx128m", "-cp", os.pathsep.join((str(classes), *classpath)),
                    SCANNER, str(test_output), str(names)]
    _run_logged(scan_command, scanner_rows, scanner_log)
    results = {}
    for line in scanner_rows.read_text(encoding="utf-8").splitlines():
        fields = line.split("\t")
        if (len(fields) != 7 or fields[0] not in requested or fields[0] in results
                or fields[1] not in ("candidate", "excluded", "unsupported")
                or not all(value.isdigit() for value in (fields[3], fields[4], fields[6]))
                or fields[5] not in ("true", "false")):
            raise ValueError(f"Invalid discovery scanner response; see {scanner_log}")
        results[fields[0]] = {"status": fields[1], "reason": fields[2],
                              "junit4_test_method_count": int(fields[3]), "inherited_test_method_count": int(fields[4]),
                              "ignored": fields[5] == "true", "ignored_test_method_count": int(fields[6])}
    if set(results) != set(requested):
        raise ValueError("Discovery scanner omitted a requested class")
    for row in inventory:
        if row["classname"] in results:
            row.update(results[row["classname"]])
    for entry in classpath_evidence:
        path = Path(entry["path"])
        if entry["kind"] == "jar":
            unchanged = path.stat().st_size == entry["bytes"] and file_sha256(path) == entry["sha256"]
        elif entry["kind"] == "directory":
            unchanged = _class_inventory(path) == entry["classes"]
        else:
            unchanged = not path.exists()
        if not unchanged:
            raise ValueError("Discovery classpath or bytecode changed during inspection")
    candidates = sorted(row["classname"] for row in inventory if row["status"] == "candidate")
    def artifact(path):
        return {"path": str(path), "sha256": file_sha256(path)}
    manifest = {"schema_version": 1, "kind": "automatic_junit4_bytecode_discovery", "policy_version": POLICY,
                "repository": str(repository), "test_output_directory": str(test_output),
                "candidate_classes": candidates, "inventory": inventory,
                "default_patterns": list(PATTERNS), "default_nested_class_exclusion": True,
                "class_initialization_requested": False, "tests_executed": False,
                "evidence": {"source_files": [artifact(source)], "class_files": [artifact(path) for path in compiled],
                             "compiler_log": artifact(compiler_log), "scanner_log": artifact(scanner_log),
                             "scanner_stdout": artifact(scanner_rows),
                             "class_names": artifact(names), "compiler_command": compile_command,
                             "scanner_command": scan_command, "classpath": classpath_evidence}}
    with (generated / "manifest.json").open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")
    unsupported = [row for row in inventory if row["status"] == "unsupported"]
    if unsupported:
        messages = {"custom_junit_runner": "Custom JUnit runner (@RunWith) is unsupported",
                    "junit3_testcase": "JUnit3 TestCase is unsupported", "junit3_suite": "JUnit3 suite() is unsupported",
                    "junit5_annotations": "JUnit5 annotations are unsupported", "testng_annotations": "TestNG annotations are unsupported",
                    "non_public_test_class": "Non-public JUnit4 test class is unsupported",
                    "invalid_junit4_method": "Invalid JUnit4 test method signature"}
        details = "; ".join(row["classname"] + ": " + messages.get(row["reason"], row["reason"]) for row in unsupported[:10])
        raise ValueError(f"Automatic JUnit4 discovery rejected candidates: {details}; see {generated / 'manifest.json'}")
    if not candidates:
        raise ValueError(f"Automatic discovery found no eligible JUnit4 tests; see {generated / 'manifest.json'}")
    validate_classes(candidates)
    return manifest
