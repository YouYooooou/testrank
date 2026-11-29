"""Prepare and verify automatic JUnit 4 discovery on an isolated Maven fixture."""

from contextlib import closing
from datetime import datetime, timezone
import argparse
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

from live_smoke import DATA, MODEL, MODEL_SHA, ROOT, database_connection, verified_json
from reorder_smoke import verify_trace
from smoke import git, need, read, sha, write_new
from ml.scripts.collect_prospective import parse_surefire
from ml.scripts.prospective_features import canonical_json, _utc_ns
from ml.scripts.rank_tests import score_decision
from ml.scripts.run_maven_capture import _environment, _maven_executable, _spawn, _terminate_tree


REPOSITORY = Path("C:/testrank-workspaces/2026-11-18-discovery")
OUTPUT = DATA / "plugin-smoke/discovery-20261118"
GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run"
PROJECT = "fixture@discovery"
CLASSES = sorted(["fixture.TestArithmetic", "fixture.StringTest", "fixture.CollectionTests", "fixture.InheritedTestCase"])
EXCLUDED = ["fixture.AbstractSharedTest", "fixture.TestHelper", "fixture.TestContainer",
            "fixture.TestContainer$NestedTest", "fixture.Evidence"]
SENTINEL = REPOSITORY / "target/execution-sentinel.tsv"


def commit(message):
    git(REPOSITORY, "add", "--all")
    git(REPOSITORY, "-c", "user.name=TestRank Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "-qm", message)
    return git(REPOSITORY, "rev-parse", "HEAD")


def prepare():
    need(not REPOSITORY.exists() and not OUTPUT.exists(), "Fixture or evidence already exists")
    need(REPOSITORY.parent == Path("C:/testrank-workspaces") and " " not in str(REPOSITORY), "Unexpected fixture path")
    REPOSITORY.mkdir()
    OUTPUT.mkdir(parents=True)
    sources = REPOSITORY / "src/test/java/fixture"
    sources.mkdir(parents=True)
    (REPOSITORY / ".gitignore").write_text("target/\n", encoding="utf-8")
    (REPOSITORY / "pom.xml").write_text('''<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>io.testrank.fixture</groupId><artifactId>discovery</artifactId><version>1.0-SNAPSHOT</version>
  <properties><project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
    <maven.compiler.source>8</maven.compiler.source><maven.compiler.target>8</maven.compiler.target></properties>
  <dependencies><dependency><groupId>junit</groupId><artifactId>junit</artifactId>
    <version>4.12</version><scope>test</scope></dependency></dependencies>
  <build><plugins>
    <plugin><groupId>org.apache.maven.plugins</groupId><artifactId>maven-resources-plugin</artifactId><version>3.3.1</version></plugin>
    <plugin><groupId>org.apache.maven.plugins</groupId><artifactId>maven-compiler-plugin</artifactId><version>3.13.0</version></plugin>
    <plugin><groupId>org.apache.maven.plugins</groupId><artifactId>maven-surefire-plugin</artifactId><version>2.19.1</version></plugin>
  </plugins></build>
</project>
''', encoding="utf-8")
    evidence = '''package fixture;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
public final class Evidence {
  public static synchronized void record(String event) {
    try (FileOutputStream stream = new FileOutputStream(__PATH__, true)) {
      stream.write((System.currentTimeMillis() + "\\t" + event + "\\n").getBytes(StandardCharsets.UTF_8));
    } catch (java.io.IOException failure) { throw new IllegalStateException(failure); }
  }
}
'''.replace("__PATH__", json.dumps(str(SENTINEL)))
    (sources / "Evidence.java").write_text(evidence, encoding="utf-8")
    (sources / "TestHelper.java").write_text('''package fixture;
public class TestHelper { static { Evidence.record("forbidden:helper"); } public int value() { return 1; } }
''', encoding="utf-8")
    (sources / "TestContainer.java").write_text('''package fixture;
public class TestContainer {
  static { Evidence.record("forbidden:container"); }
  public static class NestedTest {
    static { Evidence.record("forbidden:nested"); }
    @org.junit.Test public void mustNotRun() { throw new AssertionError("Nested fixture was discovered"); }
  }
}
''', encoding="utf-8")
    git(REPOSITORY, "init", "-q")
    git(REPOSITORY, "config", "core.autocrlf", "false")
    parent = commit("Create isolated Maven discovery fixture")
    fixtures = {
        "TestArithmetic": [("sum", "org.junit.Assert.assertEquals(4, 2 + 2);"),
                           ("product", "org.junit.Assert.assertEquals(6, 2 * 3);")],
        "StringTest": [("length", 'org.junit.Assert.assertEquals(3, "abc".length());')],
        "CollectionTests": [("empty", "org.junit.Assert.assertTrue(java.util.Collections.emptyList().isEmpty());")],
    }
    for name, methods in fixtures.items():
        content = "package fixture; public class " + name + " {\n"
        content += 'static { Evidence.record("init:fixture.' + name + '"); }\n'
        for method, assertion in methods:
            content += '@org.junit.Test public void ' + method + '() { Evidence.record("method:fixture.' + name + '#' + method + '"); ' + assertion + ' }\n'
        (sources / (name + ".java")).write_text(content + "}\n", encoding="utf-8")
    (sources / "AbstractSharedTest.java").write_text('''package fixture;
public abstract class AbstractSharedTest {
  @org.junit.Test public void inherited() {
    Evidence.record("method:" + getClass().getName() + "#inherited"); org.junit.Assert.assertTrue(true);
  }
}
''', encoding="utf-8")
    (sources / "InheritedTestCase.java").write_text('''package fixture;
public class InheritedTestCase extends AbstractSharedTest {
  static { Evidence.record("init:fixture.InheritedTestCase"); }
}
''', encoding="utf-8")
    head = commit("Add four ordinary discovered JUnit classes with inherited tests")
    need(not git(REPOSITORY, "status", "--porcelain=v1") and not SENTINEL.exists(), "Preparation executed or changed a fixture")
    write_new(OUTPUT / "preparation.json", {"kind": "automatic_discovery_fixture", "goal": GOAL,
              "repository": str(REPOSITORY), "head": head, "parent": parent, "candidate_classes": CLASSES,
              "expected_cases": 5, "excluded": EXCLUDED, "sentinel": str(SENTINEL),
              "source_sha256": {path.relative_to(REPOSITORY).as_posix(): sha(path)
                                for path in REPOSITORY.rglob("*.java")}, "model_sha256": MODEL_SHA})
    print(json.dumps({"prepared": True, "repository": str(REPOSITORY), "output": str(OUTPUT), "head": head}), flush=True)


def verify_capture(database, run_root, expected, cases, mode, previous_ids):
    with closing(database_connection(database)) as db:
        db.execute("BEGIN")
        need(db.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Registry integrity failure")
        runs = [dict(row) for row in db.execute("SELECT * FROM runs")]
        new = {row["run_id"] for row in runs} - previous_ids
        need(len(new) == 1 and len(runs) == len(previous_ids) + 1, "Expected one new capture")
        run_id = new.pop()
        run = next(row for row in runs if row["run_id"] == run_id)
        directory = (run_root / run_id).resolve(strict=True)
        need(directory.parent == run_root, "Unexpected capture directory")
        summary = read(directory / "summary.json")
        _, metadata = verified_json(summary["metadata_path"], directory)
        _, ranking = verified_json(summary["ranking_path"], directory)
        manifest = read(directory / "discovery.json")
        need(summary["discovery"]["candidate_classes"] == manifest["candidate_classes"] == expected,
             "Automatic discovery manifest differs from the expected sorted classes")
        need(expected == sorted(expected) and not set(expected) & set(EXCLUDED), "Invalid expected discovery population")
        inventory = {row["classname"]: row for row in manifest["inventory"]}
        need(all(inventory[name]["status"] == "excluded" for name in EXCLUDED)
             and inventory["fixture.InheritedTestCase"]["inherited_test_method_count"] == 1
             and manifest["class_initialization_requested"] is False and manifest["tests_executed"] is False
             and manifest["preparation"]["status"] == "compiled"
             and manifest["preparation"]["tests_requested"] is False,
             "Scanner failed to distinguish inherited tests, fixture helpers or preparatory compilation")
        need(summary["run_id"] == metadata["run_id"] == ranking["run_id"] == run_id
             and summary["mode"] == mode and run["project"] == PROJECT
             and run["head_sha"] == git(REPOSITORY, "rev-parse", "HEAD")
             and run["repository"] == str(REPOSITORY) and run["state"] == "finished_with_reports"
             and run["exit_code"] == metadata["process_exit_code"] == summary["runner_exit_code"] == 0
             and metadata["status"] == "collected" and metadata["process_pid"] > 0, "Incomplete supervised capture")
        stored = db.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
        need(stored is not None, "Decision is absent")
        decision = {"run_id": run_id, "payload_sha256": stored["payload_sha256"], "payload": json.loads(stored["payload_json"])}
        need(canonical_json(decision) == canonical_json(metadata["decision"])
             and decision["payload"]["candidate_classes"] == expected, "Decision differs from automatic discovery")
        scored = score_decision(read(MODEL), decision)
        need(ranking["status"] == "ranked" and ranking["model_sha256"] == MODEL_SHA
             and all(ranking.get(key) == value for key, value in scored.items()), "Ranking cannot be reproduced")
        evidence = {row["key"]: json.loads(row["value_json"]) for row in db.execute(
            "SELECT key,value_json FROM provenance WHERE scope=?", (run_id,))}
        executor, process = evidence["executor"], evidence["process_exit"]
        need(executor["kind"] == "supervised_local_process" and process["exit_code"] == 0
             and _utc_ns(decision["payload"]["recorded_at"]) <= _utc_ns(ranking["recorded_at"])
             < _utc_ns(process["started_at"]) <= _utc_ns(process["ended_at"])
             <= _utc_ns(run["observed_available_at"]), "Ranking did not precede actual execution")
        observations, xml = [], {}
        for report in db.execute("SELECT * FROM run_reports WHERE run_id=?", (run_id,)):
            archive = (database.parent / report["archive_relative_path"]).resolve(strict=True)
            need(archive.is_relative_to(database.parent) and sha(archive) == report["sha256"], "Archived XML changed")
            observations.extend(parse_surefire(archive.read_bytes()))
            xml[report["source_relative_path"]] = report["sha256"]
        need(len(observations) == len(expected) and {row["classname"] for row in observations} == set(expected)
             and sum(row["testcase_count"] for row in observations) == cases
             and all(row["failures"] == row["errors"] == row["skipped"] == 0 for row in observations),
             "XML differs from the complete discovered class and method population")
        sentinel = [line.split("\t", 1) for line in SENTINEL.read_text(encoding="utf-8").splitlines()]
        start, end = _utc_ns(process["started_at"]) // 1_000_000, (_utc_ns(process["ended_at"]) + 999_999) // 1_000_000
        need(sentinel and all(len(row) == 2 and row[0].isdigit() and start <= int(row[0]) <= end for row in sentinel),
             "Fixture classes initialized before the supervised test process")
        events = [row[1] for row in sentinel]
        need(len(events) == len(expected) + cases and not any(value.startswith("forbidden:") for value in events)
             and {value for value in events if value.startswith("init:")} == {"init:" + name for name in expected},
             "Discovery initialized or executed an excluded fixture")
        methods = {"method:" + row["classname"] + "#" + case["name"]
                   for row in observations for case in row["testcases"]}
        need({value for value in events if value.startswith("method:")} == methods and len(methods) == cases,
             "Method sentinels differ from actual Surefire methods")
        trace = None
        if mode == "reorder":
            plan = summary["applied_order"]
            need(plan == metadata["applied_test_order"] == executor["applied_test_order"]
                 and plan["candidate_classes"] == expected and plan["order"] == ranking["order"], "Applied order differs")
            trace = verify_trace(plan, directory, REPOSITORY, process)
            need(trace["observed_order"] == summary["observed_order"] == ranking["order"], "Actual order differs")
        else:
            need(summary["applied_order"] is None, "Shadow mode applied an order")
        return {"run_id": run_id, "mode": mode, "candidate_classes": expected, "cases": cases,
                "head": run["head_sha"], "summary_path": str(directory / "summary.json"),
                "discovery_path": str(directory / "discovery.json"), "discovery_sha256": sha(directory / "discovery.json"),
                "xml_sha256": xml, "trace": trace, "sentinel_events": sentinel,
                "decision_sha256": decision["payload_sha256"]}, previous_ids | {run_id}


def run(args):
    prepared = read(OUTPUT / "preparation.json")
    need(prepared["repository"] == str(REPOSITORY) and git(REPOSITORY, "rev-parse", "HEAD") == prepared["head"]
         and not git(REPOSITORY, "status", "--porcelain=v1") and sha(MODEL) == MODEL_SHA,
         "Prepared fixture or model changed")
    suffix = "" if args.attempt == 1 else f"-attempt-{args.attempt:02d}"
    index = OUTPUT / ("index" + suffix)
    index.mkdir(exist_ok=False)
    maven = _maven_executable(args.maven)
    environment, _, java = _environment(args.java_home, 512)
    environment.pop("MAVEN_ARGS", None)
    python = args.python.resolve(strict=True)
    captures, seen = [], {"shadow": set(), "reorder": set()}
    scenarios = [("shadow-first", "shadow", CLASSES, 5), ("reorder-first", "reorder", CLASSES, 5),
                 ("shadow-after-delete", "shadow", [name for name in CLASSES if name != "fixture.CollectionTests"], 4)]
    for label, mode, expected, cases in scenarios:
        removed = None
        if label == "shadow-after-delete":
            stale = REPOSITORY / "target/test-classes/fixture/CollectionTests.class"
            need(stale.is_file(), "Previous bytecode must remain present before deleting its source")
            removed = {"old_class_path": str(stale), "old_class_sha256": sha(stale)}
            git(REPOSITORY, "rm", "--", "src/test/java/fixture/CollectionTests.java")
            removed["new_head"] = commit("Remove CollectionTests source to verify stale bytecode purging")
        if SENTINEL.exists():
            need(SENTINEL.is_file() and not SENTINEL.is_symlink(), "Unexpected sentinel path")
            SENTINEL.unlink()
        database, run_root = OUTPUT / (mode + suffix + ".sqlite"), OUTPUT / (mode + suffix + "-runs")
        run_root.mkdir(exist_ok=True)
        command = [str(maven), "--batch-mode", "--no-transfer-progress", "--offline", GOAL,
                   "-Dstyle.color=never", "-Dtestrank.mode=" + mode, "-Dtestrank.python=" + str(python),
                   "-Dtestrank.home=" + str(ROOT), "-Dtestrank.project=" + PROJECT,
                   "-Dtestrank.database=" + str(database), "-Dtestrank.outputDir=" + str(run_root)]
        need(not any(value.startswith("-Dtestrank.classes=") for value in command), "Discovery test received an explicit population")
        log = index / (label + ".maven.log")
        with log.open("xb") as stream:
            process = _spawn(command, REPOSITORY, environment, stream)
            try:
                exit_code = process.wait(timeout=args.timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                write_new(index / (label + "-termination.json"), _terminate_tree(process))
                raise
        need(exit_code == 0, f"Maven goal exited {exit_code}; see {log}")
        capture, seen[mode] = verify_capture(database, run_root, expected, cases, mode, seen[mode])
        if removed:
            need(not stale.exists(), "Deleted test source left discoverable stale bytecode")
            manifest = read(Path(capture["discovery_path"]))
            previous_target = Path(manifest["previous_target"]).resolve(strict=True)
            old_bytecode = previous_target / "test-classes/fixture/CollectionTests.class"
            need(previous_target.is_relative_to(Path(capture["summary_path"]).parent)
                 and sha(old_bytecode) == removed["old_class_sha256"],
                 "Previous target archive did not preserve the deleted test bytecode")
            removed["archived_class_path"] = str(old_bytecode)
            capture["removed_test"] = removed
        target = REPOSITORY / "target"
        for current, directories, files in os.walk(target, followlinks=False):
            for path in (Path(current), *(Path(current) / name for name in directories + files)):
                need(not path.is_symlink() and not getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
                     "Generated target contains a linked path")
        archive = index / (label + "-target")
        shutil.copytree(target, archive)
        capture.update({"label": label, "outer_command": command, "outer_exit": exit_code,
                        "outer_log": str(log), "outer_log_sha256": sha(log), "target_archive": str(archive)})
        need(not git(REPOSITORY, "status", "--porcelain=v1"), "Test execution changed fixture source")
        write_new(index / (label + ".json"), capture)
        captures.append(capture)
        print(json.dumps({"verified": label, "classes": len(expected), "cases": cases}), flush=True)
    result = {"kind": "automatic_junit4_discovery_smoke", "verified_at": datetime.now(timezone.utc).isoformat(),
              "repository": str(REPOSITORY), "java_home": str(java), "goal": GOAL, "model_sha256": MODEL_SHA,
              "captures": captures, "total_cases": 14, "excluded_classes": EXCLUDED,
              "verification_attempt": args.attempt, "stale_bytecode_purge_verified": True,
              "scanner_did_not_initialize_fixture_classes": True}
    write_new(index / "results.json", result)
    if args.attempt != 1:
        write_new(OUTPUT / "index/results.json", {**result, "successful_attempt_results": str(index / "results.json")})
    print(json.dumps({"verified": True, "results": str(index / "results.json"), "cases": 14}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "run"))
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--python", type=Path, default=DATA / "tools/rank-api-venv/Scripts/python.exe")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--attempt", type=int, default=1, help="New attempt number preserving earlier logs and registries")
    args = parser.parse_args()
    need(1 <= args.timeout <= 1800 and 1 <= args.attempt <= 99, "Invalid timeout or attempt")
    prepare() if args.command == "prepare" else run(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f"Discovery smoke failed: {exc}")
