"""Replay one recorded ranking before two actual LittleProxy Maven test runs."""
from contextlib import contextmanager
from datetime import datetime, timezone
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
import stat
import subprocess
import sys
from threading import Thread
import time
from xml.etree import ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ml.ranking_service import create_app
from ml.scripts.run_maven_capture import _environment, _maven_executable, _spawn, _terminate_tree
import uvicorn

RUN_ID = "LittleProxy-model-20261113-03-070e6c1"
HEAD = "070e6c11574ebd1b0c2edb5f87421664d8b8db18"
SOURCE = Path("C:/testrank-workspaces/2026-11-13-model/LittleProxy")
WORK = Path("C:/testrank-workspaces")
DATA = ROOT / "data/processed"
CAMPAIGN = DATA / "expansion/2026-11-13-model"
DOC = ROOT / "docs/data-expansion/2026-11-13-model"
MODEL = DATA / "models/2026-11-13/logistic.json"
SNAPSHOT = CAMPAIGN / "prospective-snapshot-model-2026-11-13.sqlite"
RECEIPT = CAMPAIGN / "preexecution-scores" / (RUN_ID + ".json")
GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:rank"
REPORT_GOAL = "io.testrank:testrank-maven-plugin:0.4.0-SNAPSHOT:report"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write_new(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def git(repo, *args):
    return subprocess.check_output(["git", "--no-optional-locks", "--no-replace-objects", "-C", str(repo), *args],
                                   stdin=subprocess.DEVNULL, timeout=45).decode("utf-8").strip()


@contextmanager
def running_api(model_sha, snapshot_sha):
    app = create_app(MODEL, model_sha, SNAPSHOT, snapshot_sha)
    calls = []

    async def observed_app(scope, receive, send):
        if scope["type"] == "http":
            calls.append((scope["method"], scope["path"]))
        await app(scope, receive, send)

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(observed_app, log_level="warning", access_log=False,
                                               timeout_graceful_shutdown=2))
        worker = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                need(worker.is_alive() and time.monotonic() < deadline, "Loopback API did not start")
                time.sleep(0.02)
            yield f"http://127.0.0.1:{port}/rank", calls
        finally:
            server.should_exit = True
            worker.join(timeout=5)
            if worker.is_alive():
                server.force_exit = True
                worker.join(timeout=2)
            need(not worker.is_alive(), "Loopback API did not stop")


def collect_reports(repo, classes):
    outcomes, files = {}, {}
    for path in sorted((repo / "target/surefire-reports").glob("TEST-*.xml")):
        raw = path.read_bytes()
        need(not re.search(br"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I), "Unexpected XML declaration")
        root = ET.fromstring(raw)
        name = root.get("name")
        need(root.tag == "testsuite" and name in classes and name not in outcomes, "Unexpected or duplicate Surefire class")
        methods = []
        for case in root.findall("testcase"):
            markers = [child.tag for child in case if child.tag in ("error", "failure", "skipped")]
            need(case.get("classname") == name and len(markers) <= 1 and case.get("name"), "Invalid Surefire method")
            methods.append({"name": case.get("name"), "status": markers[0] if markers else "no_failure_reported"})
        counts = {"tests": len(methods), "failures": sum(m["status"] == "failure" for m in methods),
                  "errors": sum(m["status"] == "error" for m in methods), "skipped": sum(m["status"] == "skipped" for m in methods)}
        need(methods and all(int(root.get(key)) == count for key, count in counts.items()), "Surefire counts differ from methods")
        outcomes[name] = {**counts, "methods": sorted(methods, key=lambda row: (row["name"], row["status"]))}
        files[path.name] = hashlib.sha256(raw).hexdigest()
    need(set(outcomes) == set(classes), "Incomplete Surefire class population")
    return outcomes, files


def archive_new_target(repo, work_root, output, label):
    target = repo / "target"
    need(repo.parent == work_root and target.resolve() == target and target.is_dir(), "Unexpected generated target location")
    for current, dirs, files in os.walk(target, followlinks=False):
        for path in (Path(current), *(Path(current) / name for name in dirs + files)):
            need(not path.is_symlink() and not (getattr(path.lstat(), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
                 f"Linked entry in generated target: {path}")
    archive = (output / (label + "-target")).resolve()
    need(archive.parent == output and not os.path.lexists(archive), "Unexpected archive destination")
    target.rename(archive)
    return str(archive)


def run_case(repo, work_root, output, label, endpoint, maven, env, timeout, classes, receipt, snapshot_sha, online):
    need(not os.path.lexists(repo / "target") and not git(repo, "status", "--porcelain=v1"), "Execution clone is not clean")
    command = [str(maven), "--batch-mode", "--no-transfer-progress"]
    if not online:
        command.append("--offline")
    command += [GOAL, "test", REPORT_GOAL, "-Dstyle.color=never", "-DfailIfNoTests=true", "-Dsurefire.failIfNoSpecifiedTests=true",
                "-Dtest=" + ",".join(classes), "-Dtestrank.endpoint=" + endpoint, "-Dtestrank.runId=" + RUN_ID,
                "-Dtestrank.decisionSha256=" + receipt["decision_sha256"], "-Dtestrank.modelSha256=" + receipt["model_sha256"],
                "-Dtestrank.snapshotSha256=" + snapshot_sha]
    log = output / (label + ".maven.log")
    with log.open("xb") as stream:
        process = _spawn(command, repo, env, stream)
        try:
            exit_code = process.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt):
            write_new(output / (label + "-termination.json"), _terminate_tree(process))
            raise
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", log.read_text(encoding="utf-8", errors="replace"))
    need(exit_code == 0, f"Maven exited {exit_code}; see {log}")
    actual = re.findall(r"\[TestRank\]\s+(\d+)\.\s+(\S+)\s+score=(\S+)", text)
    ranking = [{"rank": int(index), "classname": name, "score": float(score)} for index, name, score in actual]
    running = re.findall(r"^(?:\[INFO\]\s+)?Running ([\w.$]+)\s*$", text, re.M)
    need(len(running) == len(classes) and set(running) == set(classes), f"Unexpected Surefire execution population; see {log}")
    marker = "[TestRank] shadow:" if label == "api-available" else "[TestRank] classement indisponible"
    need(marker in text and text.index(marker) < text.index("Running " + running[0]), f"Missing observation before tests; see {log}")
    if label == "api-available":
        need("[TestRank] classement indisponible" not in text, f"Unexpected fallback; see {log}")
        need([row["classname"] for row in ranking] == receipt["order"], "Maven ranking differs from the recorded order")
        for index, (actual_row, reference) in enumerate(zip(ranking, receipt["scores"], strict=True), 1):
            need(actual_row["rank"] == index and math.isclose(actual_row["score"], reference["score"], rel_tol=1e-8, abs_tol=1e-10),
                 "Maven score differs from the recorded receipt")
    else:
        need(not ranking and "[TestRank] shadow:" not in text, "Inactive service unexpectedly produced a ranking")
    outcomes, xml = collect_reports(repo, classes)
    summary = re.search(r"\[TestRank\] rapport: xml=(\d+) tests=(\d+) echecs=(\d+) erreurs=(\d+) ignores=(\d+)", text)
    expected = (len(xml), *(sum(row[key] for row in outcomes.values()) for key in ("tests", "failures", "errors", "skipped")))
    need(summary is not None and summary.start() > text.index("Running " + running[-1])
         and tuple(map(int, summary.groups())) == expected, f"Maven goal report differs from Surefire XML; see {log}")
    need(not git(repo, "status", "--porcelain=v1") and git(repo, "rev-parse", "HEAD") == HEAD, "Maven changed the execution checkout")
    archive = archive_new_target(repo, work_root, output, label)
    result = {"scenario": label, "command": command, "maven_exit": exit_code, "log": str(log), "log_sha256": sha(log),
              "ranking": ranking, "surefire_running_order": running, "outcomes": outcomes, "xml_sha256": xml, "target_archive": archive}
    write_new(output / (label + ".json"), result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maven", type=Path, default=Path("C:/Program Files/Apache/Maven/apache-maven-3.9.10/bin/mvn.cmd"))
    parser.add_argument("--java-home", type=Path, default=DATA / "tools/temurin8/jdk8u504-b01")
    parser.add_argument("--run-label", default="rank-smoke-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    parser.add_argument("--timeout", type=int, default=240, help="Maximum seconds per Maven invocation")
    parser.add_argument("--online", action="store_true", help="Allow Maven dependency downloads (offline by default)")
    args = parser.parse_args()
    need(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,63}", args.run_label) and 1 <= args.timeout <= 1800, "Invalid run label or timeout")
    maven = _maven_executable(args.maven)
    env, _, java = _environment(args.java_home, 512)
    env.pop("MAVEN_ARGS", None)
    receipt, report = read(RECEIPT), read(DOC / "results.json")
    original = next(row for row in report["runs"] if row["run_id"] == RUN_ID)
    planned = next(row for row in read(DOC / "protocol.json")["runs"] if row["run_id"] == RUN_ID)
    classes = planned["candidate_classes"]  # Never use the model's order to form -Dtest.
    snapshot_sha = report["snapshot_sha256"]
    need(planned["head"] == HEAD and len(classes) == 4 and set(classes) == set(receipt["order"]), "Unexpected reference population")
    need(receipt["run_id"] == RUN_ID and sha(RECEIPT) == original["score_receipt"]["sha256"], "Score receipt changed")
    need(sha(MODEL) == receipt["model_sha256"] == report["model_sha256"] and sha(SNAPSHOT) == snapshot_sha, "Pinned artifacts changed")
    source = SOURCE.resolve(strict=True)
    source_head = git(source, "rev-parse", "HEAD")
    need(not git(source, "status", "--porcelain=v1"), "Source checkout is not clean")
    output = (DATA / "plugin-smoke" / args.run_label).resolve()
    work_root = (WORK / args.run_label).resolve()
    repo = work_root / "LittleProxy"
    need(output.is_relative_to(DATA.resolve()) and work_root.parent == WORK.resolve(), "Unexpected output location")
    need(not output.exists() and not work_root.exists(), "Choose a new run label; existing evidence never replaced")
    output.mkdir(parents=True, exist_ok=False)
    work_root.mkdir(parents=True, exist_ok=False)
    subprocess.run(["git", "-c", "core.autocrlf=false", "clone", "--no-hardlinks", "--no-checkout", str(source), str(repo)],
                   stdin=subprocess.DEVNULL, check=True, timeout=90)
    git(repo, "config", "core.autocrlf", "false")
    git(repo, "switch", "--detach", HEAD)
    need(git(repo, "rev-parse", "HEAD") == HEAD and all(sha(repo / path) == expected for path, expected in planned["source_sha256"].items()),
         "Clone does not match the source bytes of the recorded decision")
    print(f"Evidence: {output}", flush=True)
    with running_api(receipt["model_sha256"], snapshot_sha) as (endpoint, calls):
        available = run_case(repo, work_root, output, "api-available", endpoint, maven, env, args.timeout, classes, receipt, snapshot_sha, args.online)
        need(calls.count(("POST", "/rank")) == 1, "Expected one Maven request to the real ranking service")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as inactive:
        inactive.bind(("127.0.0.1", 0))  # Reserve the port without accepting connections.
        endpoint = f"http://127.0.0.1:{inactive.getsockname()[1]}/rank"
        fallback = run_case(repo, work_root, output, "api-unavailable", endpoint, maven, env, args.timeout, classes, receipt, snapshot_sha, args.online)
    need(available["outcomes"] == fallback["outcomes"], "Surefire method outcomes differ between scenarios")
    need(available["surefire_running_order"] == fallback["surefire_running_order"], "Observed Surefire running orders differ")
    need(sha(SNAPSHOT) == snapshot_sha and sha(MODEL) == receipt["model_sha256"], "An input artifact changed")
    need(git(source, "rev-parse", "HEAD") == source_head and not git(source, "status", "--porcelain=v1"), "Source checkout changed")
    result = {"kind": "maven_rank_observation_smoke", "verified_at": datetime.now(timezone.utc).isoformat(),
              "run_id": RUN_ID, "commit": HEAD, "java_home": str(java), "offline": not args.online,
              "score_receipt_sha256": sha(RECEIPT), "model_sha256": receipt["model_sha256"], "snapshot_sha256": snapshot_sha,
              "decision_sha256": receipt["decision_sha256"], "real_api_rank_requests": 1,
              "same_surefire_order_and_outcomes": True, "candidate_classes": classes,
              "cases_per_run": sum(row["tests"] for row in available["outcomes"].values()),
              "scenarios": [available, fallback]}
    write_new(output / "results.json", result)
    print(json.dumps({"verified": True, "output": str(output), "cases_per_run": result["cases_per_run"]}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        sys.exit(f"Plugin smoke failed: {exc}")
