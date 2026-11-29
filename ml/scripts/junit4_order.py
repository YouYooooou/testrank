"""Generate a sequential JUnit 4 suite from a recorded complete class ranking."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess

if __package__:
    from .prospective_features import canonical_json, validate_classes
else:
    from prospective_features import canonical_json, validate_classes


SELECTOR = "io.testrank.generated.TestRankOrderedTests"
PACKAGE_PATH = Path("io/testrank/generated")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _regular_path(path: Path) -> None:
    for entry in (path, *path.parents):
        if entry.is_symlink() or (entry.exists() and getattr(entry.lstat(), "st_file_attributes", 0)
                                 & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f"Generated-suite path contains a link: {entry}")


def _java_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def compile_ordered_suite(repository, output, java_home, junit_classpath, decision, ranking) -> dict:
    """Compile only generated sources and inject two new classes under target."""
    repository, output = Path(repository).resolve(strict=True), Path(output).resolve()
    java_home = Path(java_home).resolve(strict=True)
    if output.is_relative_to(repository):
        raise ValueError("Suite evidence must be outside the Maven working tree")
    payload = decision["payload"]
    digest = hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()
    if (decision["payload_sha256"] != digest or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or ranking["decision_sha256"] != digest or ranking["run_id"] != decision["run_id"]
            or payload["target"]["run_id"] != decision["run_id"]):
        raise ValueError("Ranking and recorded decision differ")
    classes = validate_classes(payload["candidate_classes"])
    order = validate_classes(ranking["order"])
    if set(order) != set(classes):
        raise ValueError("Ordered suite must contain every candidate exactly once")
    if not isinstance(junit_classpath, str) or not junit_classpath:
        raise ValueError("Provide the resolved JUnit compilation classpath")
    jars = [item for item in junit_classpath.split(os.pathsep) if item and Path(item).is_file()]
    if not jars:
        raise ValueError("JUnit compilation classpath contains no dependency files")
    junit_classpath = os.pathsep.join(jars)
    javac = java_home / "bin" / ("javac.exe" if os.name == "nt" else "javac")
    if not javac.is_file():
        raise ValueError("Selected Java home does not contain javac")
    generated = output / "junit4-order"
    source_dir, build_dir = generated / "src", generated / "classes"
    injected = repository / "target/test-classes" / PACKAGE_PATH
    trace = output / "class-order.tsv"
    for path in (generated, injected, trace):
        _regular_path(path)
    if generated.exists() or trace.exists():
        raise ValueError("Ordered-suite evidence already exists")
    names = ("TestRankOrderedTests", "TestRankOrderRunner")
    if any((repository / root / PACKAGE_PATH / (name + ".java")).exists()
           for root in ("src/main/java", "src/test/java") for name in names):
        raise ValueError("Generated suite collides with a project source class")
    source_roots = (repository / "src/main/java", repository / "src/test/java")
    if (any((injected / (name + ".class")).exists() for name in names)
            or any((root / PACKAGE_PATH / (name + ".java")).exists()
                   for root in source_roots for name in names)):
        raise ValueError("Generated suite collides with an existing test class")
    source_dir.mkdir(parents=True, exist_ok=False)
    build_dir.mkdir()
    suite_source = """package io.testrank.generated;
import org.junit.runner.RunWith;
@RunWith(TestRankOrderRunner.class)
public final class TestRankOrderedTests {}
"""
    runner_source = """package io.testrank.generated;
import java.io.FileOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import org.junit.runner.RunWith;
import org.junit.runner.Runner;
import org.junit.runner.notification.RunNotifier;
import org.junit.runners.Suite;
import org.junit.runners.model.InitializationError;

public final class TestRankOrderRunner extends Suite {
    private static final String[] ORDER = new String[] {__ORDER__};
    private static final String DIGEST = __DIGEST__;
    public static final String RUN_ID = __RUN_ID__;
    private static final String TRACE = __TRACE__;
    private int nextRank = 0;

    public TestRankOrderRunner(Class<?> suiteClass) throws InitializationError {
        super(suiteClass, loadClasses(suiteClass.getClassLoader()));
    }

    private static Class<?>[] loadClasses(ClassLoader loader) throws InitializationError {
        Class<?>[] classes = new Class<?>[ORDER.length];
        try {
            for (int i = 0; i < ORDER.length; i++) {
                classes[i] = Class.forName(ORDER[i], false, loader);
                if (classes[i].getAnnotation(RunWith.class) != null) {
                    throw new IllegalArgumentException("Custom JUnit runner is unsupported: " + ORDER[i]);
                }
            }
        } catch (ClassNotFoundException | IllegalArgumentException failure) {
            throw new InitializationError(failure);
        }
        return classes;
    }

    @Override
    protected void runChild(Runner child, RunNotifier notifier) {
        int rank = ++nextRank;
        String name = child.getDescription().getClassName();
        if (rank > ORDER.length || !ORDER[rank - 1].equals(name)) {
            throw new IllegalStateException("Unexpected JUnit class execution order");
        }
        record("class_start", rank, name);
        try {
            super.runChild(child, notifier);
        } finally {
            record("class_end", rank, name);
        }
    }

    private static void record(String event, int rank, String name) {
        String line = event + "\\t" + rank + "\\t" + name + "\\t" + DIGEST
                + "\\t" + System.currentTimeMillis() + "\\n";
        try (FileOutputStream output = new FileOutputStream(TRACE, true)) {
            output.write(line.getBytes(StandardCharsets.UTF_8));
        } catch (IOException failure) {
            throw new IllegalStateException("Cannot record JUnit class boundary", failure);
        }
    }
}
"""
    runner_source = (runner_source.replace("__ORDER__", ", ".join(map(_java_string, order)))
                     .replace("__DIGEST__", _java_string(digest))
                     .replace("__RUN_ID__", _java_string(decision["run_id"]))
                     .replace("__TRACE__", _java_string(str(trace))))
    sources = []
    for name, content in zip(names, (suite_source, runner_source), strict=True):
        path = source_dir / (name + ".java")
        with path.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        sources.append(path)
    command = [str(javac), "-encoding", "UTF-8", "-source", "8", "-target", "8",
               "-classpath", junit_classpath, "-d", str(build_dir), *map(str, sources)]
    compiled = subprocess.run(command, cwd=repository, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)
    compiler_log = generated / "javac.log"
    with compiler_log.open("xb") as stream:
        stream.write(compiled.stdout)
    if compiled.returncode:
        raise ValueError(f"Generated JUnit suite compilation failed; see {compiler_log}")
    expected = {str(PACKAGE_PATH / (name + ".class")) for name in names}
    actual = {str(path.relative_to(build_dir)) for path in build_dir.rglob("*.class")}
    if actual != expected:
        raise ValueError("Compiler produced an unexpected generated class population")
    injected.mkdir(parents=True, exist_ok=True)
    class_files = []
    published = []
    try:
        for name in names:
            path = injected / (name + ".class")
            _regular_path(path)
            with path.open("xb") as stream:
                published.append(path)
                stream.write((build_dir / PACKAGE_PATH / path.name).read_bytes())
            class_files.append({"path": str(build_dir / PACKAGE_PATH / path.name), "sha256": _sha(path),
                                "injected_path": str(path)})
    except OSError:
        for path in published:
            path.unlink()
        raise
    return {"kind": "junit4-suite-v1", "selector": SELECTOR, "run_id": decision["run_id"],
            "decision_sha256": digest, "candidate_classes": classes, "order": order,
            "evidence": {"trace_path": str(trace),
                         "source_files": [{"path": str(path), "sha256": _sha(path)} for path in sources],
                         "class_files": class_files,
                         "compiler_log": {"path": str(compiler_log), "sha256": _sha(compiler_log)},
                         "compiler_command": command}}


def verify_order(plan: dict, decision_sha: str) -> list[str]:
    """Require one complete, sequential pair of class boundaries per candidate."""
    if plan.get("kind") != "junit4-suite-v1" or plan.get("decision_sha256") != decision_sha:
        raise ValueError("Ordered-suite plan identifies a different decision")
    order = validate_classes(plan["order"])
    if set(order) != set(validate_classes(plan["candidate_classes"])):
        raise ValueError("Ordered-suite population changed")
    evidence = plan["evidence"]
    for artifact in (*evidence["source_files"], *evidence["class_files"], evidence["compiler_log"]):
        path = Path(artifact["path"])
        _regular_path(path)
        if _sha(path) != artifact["sha256"]:
            raise ValueError("Generated-suite artifact changed")
    trace = Path(evidence["trace_path"])
    _regular_path(trace)
    if trace.stat().st_size > 2 * 1024 * 1024:
        raise ValueError("Ordered-suite trace is too large")
    raw = trace.read_bytes()
    lines = raw.decode("ascii").splitlines()
    if not raw.endswith(b"\n") or len(lines) != 2 * len(order):
        raise ValueError("Ordered-suite trace is incomplete or contains extra events")
    previous_time = 0
    for index, line in enumerate(lines):
        fields = line.split("\t")
        rank = index // 2 + 1
        event = "class_start" if index % 2 == 0 else "class_end"
        if (len(fields) != 5 or fields[:4] != [event, str(rank), order[rank - 1], decision_sha]
                or not re.fullmatch(r"[0-9]{1,19}", fields[4]) or int(fields[4]) <= 0):
            raise ValueError("Observed JUnit class order differs from the recorded ranking")
        timestamp = int(fields[4])
        if timestamp < previous_time:
            raise ValueError("JUnit class-boundary clock moved backwards")
        previous_time = timestamp
    return order


def remove_injected_suite(plan: dict, repository) -> None:
    """Remove our unchanged generated classes after the supervised process stops."""
    expected = Path(repository).resolve() / "target/test-classes" / PACKAGE_PATH
    for artifact in plan["evidence"]["class_files"]:
        injected = Path(artifact["injected_path"])
        if injected.parent != expected:
            raise ValueError("Unexpected injected suite location")
        _regular_path(injected)
        if _sha(injected) != artifact["sha256"]:
            raise ValueError("Injected suite bytecode changed during Maven")
        injected.unlink()
