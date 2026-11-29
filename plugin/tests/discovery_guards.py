"""Verify Maven discovery refusals and preserve the explicit selection path."""

from contextlib import closing
from datetime import datetime, timezone
import argparse
import json
from pathlib import Path
import sqlite3
import subprocess

from smoke import ROOT, DATA, git, need, read, sha, write_new
from ml.scripts.collect_prospective import parse_surefire
from ml.scripts.run_maven_capture import _environment, _maven_executable, _spawn, _terminate_tree


SOURCE = Path("C:/testrank-workspaces/2026-11-18-discovery")
HEAD = "aea692fd9f0f05b8b1fcd5942d863339c06d2adc"
WORK = Path("C:/testrank-workspaces/2026-11-18-discovery-guards")
OUTPUT = DATA / "plugin-smoke/discovery-guards-20261118"
GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:run"


def prepare_case(label, change=None):
    repository = WORK / label
    need(not repository.exists() and repository.parent == WORK, "Guard fixture already exists")
    subprocess.run(["git", "clone", "--quiet", "--no-checkout", "--", str(SOURCE), str(repository)],
                   stdin=subprocess.DEVNULL, capture_output=True, check=True, timeout=45)
    git(repository, "config", "core.autocrlf", "false")
    git(repository, "checkout", "--quiet", "--detach", HEAD)
    need(git(repository, "rev-parse", "HEAD") == HEAD, "Fixture revision differs from pinned source")
    # The source fixture has a deliberately absolute execution sentinel. Give
    # this clone its own sentinel so a manual compatibility test cannot append
    # to another concurrently running fixture's proof.
    evidence = repository / "src/test/java/fixture/Evidence.java"
    original = json.dumps(str(SOURCE / "target/execution-sentinel.tsv"))
    replacement = json.dumps(str(repository / "target/execution-sentinel.tsv"))
    text = evidence.read_text(encoding="utf-8")
    need(text.count(original) == 1, "Unexpected fixture sentinel declaration")
    evidence.write_text(text.replace(original, replacement), encoding="utf-8")
    pom = repository / "pom.xml"
    if change is not None:
        pom.write_text(change(pom.read_text(encoding="utf-8"), repository), encoding="utf-8")
    git(repository, "add", "--all")
    git(repository, "-c", "user.name=TestRank Fixture", "-c", "user.email=fixture@example.invalid",
        "commit", "--quiet", "-m", "Isolate discovery guard fixture: " + label)
    need(not git(repository, "status", "--porcelain=v1"), "Guard fixture is dirty")
    return repository


def surefire_configuration(fragment):
    def change(pom, repository):
        old = "<version>2.19.1</version></plugin>"
        need(pom.count(old) == 1, "Unexpected fixture Surefire declaration")
        return pom.replace(old, "<version>2.19.1</version>" + fragment + "</plugin>")
    return change


def property_filter(pom, repository):
    return pom.replace("</properties>", "<excludedGroups>fixture.Slow</excludedGroups></properties>")


def multi_module(pom, repository):
    child = repository / "child"
    child.mkdir()
    (child / "pom.xml").write_text('''<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion><parent><groupId>io.testrank.fixture</groupId>
  <artifactId>discovery</artifactId><version>1.0-SNAPSHOT</version></parent>
  <artifactId>discovery-child</artifactId>
</project>
''', encoding="utf-8")
    return pom.replace("<properties>", "<packaging>pom</packaging><modules><module>child</module></modules><properties>", 1)


def launch(label, repository, maven, environment, python, timeout, *, extra=()):
    database, run_root = OUTPUT / (label + ".sqlite"), OUTPUT / (label + "-runs")
    command = [str(maven), "--batch-mode", "--no-transfer-progress", "--offline", GOAL,
               "-Dstyle.color=never", "-Dtestrank.home=" + str(ROOT), "-Dtestrank.python=" + str(python),
               "-Dtestrank.project=fixture@discovery-guards", "-Dtestrank.database=" + str(database),
               "-Dtestrank.outputDir=" + str(run_root), *extra]
    log_path = OUTPUT / (label + ".maven.log")
    started = datetime.now(timezone.utc).isoformat()
    with log_path.open("xb") as stream:
        process = _spawn(command, repository, environment, stream)
        try:
            exit_code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            write_new(OUTPUT / (label + "-termination.json"), _terminate_tree(process))
            raise
    return {"case": label, "command": command, "repository": str(repository),
            "head": git(repository, "rev-parse", "HEAD"), "started_at": started,
            "ended_at": datetime.now(timezone.utc).isoformat(), "exit_code": exit_code,
            "log": {"path": str(log_path), "sha256": sha(log_path)},
            "database": str(database), "run_root": str(run_root)}


def verify_refused(result):
    log = Path(result["log"]["path"]).read_text(encoding="utf-8", errors="replace")
    need(result["exit_code"] != 0 and "Decouverte automatique indisponible:" in log
         and "Fournir une selection explicite" in log, "Expected an explicit automatic-discovery refusal")
    need(not Path(result["database"]).exists() and not Path(result["run_root"]).exists(),
         "An unsupported automatic selection reached Python registry creation")
    need(not (Path(result["repository"]) / "target").exists(), "A refused selection produced build output")
    messages = [line.strip() for line in log.splitlines() if "Decouverte automatique indisponible:" in line]
    result.update({"verified": True, "refusal_message": messages[0][:1500], "registry_created": False})


def verify_explicit(result):
    need(result["exit_code"] == 0, "Explicit selection failed; inspect " + result["log"]["path"])
    database = Path(result["database"])
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        rows = list(connection.execute("SELECT * FROM runs"))
        need(len(rows) == 1 and rows[0]["state"] == "finished_with_reports" and rows[0]["exit_code"] == 0,
             "Explicit selection did not create one successful collected run")
        run_id = rows[0]["run_id"]
        summary_path = Path(result["run_root"]) / run_id / "summary.json"
        summary = read(summary_path)
        need(summary["discovery"] is None and summary["applied_order"] is None,
             "Explicit selection unexpectedly used automatic discovery or applied an order")
        need(summary["counts"] == {"observations": 1, "tests": 1, "failures": 0, "errors": 0, "skipped": 0},
             "Explicit selection did not preserve the requested single method")
        decision = json.loads(connection.execute("SELECT payload_json FROM decisions WHERE run_id=?", (run_id,)).fetchone()[0])
        need(decision["candidate_classes"] == ["fixture.StringTest"]
             and decision["candidate_population_source"] == "explicit_pre_execution_selector"
             and "candidate_selection" not in decision, "Explicit selection contract changed")
        reports = list(connection.execute("SELECT * FROM run_reports WHERE run_id=?", (run_id,)))
        observations = []
        for report in reports:
            archive = (database.parent / report["archive_relative_path"]).resolve(strict=True)
            need(archive.is_relative_to(database.parent) and sha(archive) == report["sha256"], "XML archive changed")
            observations.extend(parse_surefire(archive.read_bytes()))
        need(len(observations) == 1 and observations[0]["classname"] == "fixture.StringTest"
             and observations[0]["testcase_count"] == 1 and observations[0]["failures"] == observations[0]["errors"] == 0,
             "Explicit XML population differs from its selector")
        result.update({"verified": True, "run_id": run_id, "summary_path": str(summary_path),
                       "candidate_classes": decision["candidate_classes"], "cases": 1, "discovery": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--python", type=Path, default=DATA / "tools/rank-api-venv/Scripts/python.exe")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--system-property-only", action="store_true",
                        help="Append the JVM property guard without replaying the original campaign")
    args = parser.parse_args()
    need(1 <= args.timeout <= 600, "Guard timeout invalid")
    need(WORK.parent == Path("C:/testrank-workspaces"), "Unexpected guard workspace")
    if args.system_property_only:
        need(WORK.is_dir() and OUTPUT.is_dir() and not (OUTPUT / "results-system-property.json").exists(),
             "Run the original guard campaign once before its JVM property extension")
    else:
        need(not WORK.exists() and not OUTPUT.exists(), "Guard campaign already exists")
        WORK.mkdir()
        OUTPUT.mkdir(parents=True)
    environment, _, _ = _environment(args.java_home, 512)
    environment.pop("MAVEN_ARGS", None)
    maven, python = _maven_executable(args.maven), args.python.resolve(strict=True)
    if args.system_property_only:
        label = "system-groups"
        environment["MAVEN_OPTS"] = environment.get("MAVEN_OPTS", "").rstrip() + " -Dgroups=fixture.Slow"
        result = launch(label, prepare_case(label), maven, environment, python, args.timeout)
        result["injected_jvm_property"] = {"groups": "fixture.Slow"}
        write_new(OUTPUT / (label + "-launch.json"), result)
        verify_refused(result)
        write_new(OUTPUT / (label + "-verified.json"), result)
        write_new(OUTPUT / "results-system-property.json", {"schema_version": 1, "goal": GOAL,
                  "source": str(SOURCE), "pinned_head": HEAD, "verified": True, "refusals": 1,
                  "script_sha256": sha(Path(__file__)), "results": [result]})
        print(json.dumps({"verified": True, "refusals": 1, "case": label, "output": str(OUTPUT)}), flush=True)
        return
    scenarios = [
        ("custom-includes", surefire_configuration("<configuration><includes><include>**/StringTest.java</include></includes></configuration>"), ()),
        ("property-excluded-groups", property_filter, ()),
        ("second-test-execution", surefire_configuration("<executions><execution><id>second</id><goals><goal>test</goal></goals></execution></executions>"), ()),
        ("multi-module", multi_module, ()),
        ("cli-skip-tests", None, ("-DskipTests=true",)),
    ]
    results = []
    for label, change, extra in scenarios:
        result = launch(label, prepare_case(label, change), maven, environment, python, args.timeout, extra=extra)
        write_new(OUTPUT / (label + "-launch.json"), result)
        verify_refused(result)
        write_new(OUTPUT / (label + "-verified.json"), result)
        results.append(result)
        print(json.dumps({"case": label, "verified": True, "exit_code": result["exit_code"]}), flush=True)
    label = "explicit-string-test"
    explicit = launch(label, prepare_case(label), maven, environment, python, args.timeout,
                      extra=("-Dtestrank.classes=fixture.StringTest",))
    write_new(OUTPUT / (label + "-launch.json"), explicit)
    verify_explicit(explicit)
    write_new(OUTPUT / (label + "-verified.json"), explicit)
    results.append(explicit)
    write_new(OUTPUT / "results.json", {"schema_version": 1, "goal": GOAL, "source": str(SOURCE),
              "pinned_head": HEAD, "verified": True, "refusals": 5, "explicit_cases_passed": 1,
              "script_sha256": sha(Path(__file__)), "results": results})
    print(json.dumps({"verified": True, "refusals": 5, "explicit_cases_passed": 1, "output": str(OUTPUT)}), flush=True)


if __name__ == "__main__":
    main()
