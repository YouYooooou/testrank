"""Collect local Maven/Surefire evidence around a manually declared test run.

This command never runs Maven, contacts a service, or produces ML labels.
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
MAX_REPORT_BYTES = 8 * 1024 * 1024
MAX_TOTAL_BYTES = 128 * 1024 * 1024
MAX_REPORTS = 1000
MTIME_TOLERANCE_NS = 2_000_000_000
POLICY = "manual-local-surefire-v1"
SCHEMA = """
PRAGMA foreign_keys=ON;
BEGIN IMMEDIATE;
CREATE TABLE runs(
 run_id TEXT PRIMARY KEY,project TEXT NOT NULL,repository TEXT NOT NULL,
 head_sha TEXT NOT NULL,pom_sha256 TEXT NOT NULL,untracked_json TEXT NOT NULL,
 baseline_reports_json TEXT NOT NULL,begun_at TEXT NOT NULL,begun_at_ns INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('begun','finished_with_reports','no_reports_nonzero_exit','aborted')),
 exit_code INTEGER,completion_declared_at TEXT,observed_available_at TEXT,aborted_at TEXT,
 report_count INTEGER NOT NULL DEFAULT 0,observation_count INTEGER NOT NULL DEFAULT 0,
 completion_kind TEXT NOT NULL DEFAULT 'manual_local_declaration'
);
CREATE UNIQUE INDEX one_active_run_per_repository ON runs(repository) WHERE state='begun';
CREATE TABLE run_reports(
 report_id INTEGER PRIMARY KEY,run_id TEXT NOT NULL REFERENCES runs(run_id),
 ordinal INTEGER NOT NULL,source_relative_path TEXT NOT NULL,sha256 TEXT NOT NULL,
 bytes INTEGER NOT NULL,source_mtime_ns INTEGER NOT NULL,archive_relative_path TEXT NOT NULL,
 UNIQUE(run_id,ordinal),UNIQUE(run_id,source_relative_path)
);
CREATE TABLE observations(
 observation_id INTEGER PRIMARY KEY,report_id INTEGER NOT NULL REFERENCES run_reports(report_id),
 suite_index INTEGER NOT NULL,classname TEXT NOT NULL,testcase_count INTEGER NOT NULL,
 failures INTEGER NOT NULL,errors INTEGER NOT NULL,skipped INTEGER NOT NULL,
 duration_seconds REAL,testcases_json TEXT NOT NULL,
 CHECK(testcase_count>0 AND failures>=0 AND errors>=0 AND skipped>=0),
 CHECK(failures+errors+skipped<=testcase_count),
 CHECK(duration_seconds IS NULL OR duration_seconds>=0),
 UNIQUE(report_id,suite_index,classname)
);
CREATE TABLE provenance(scope TEXT NOT NULL,key TEXT NOT NULL,value_json TEXT NOT NULL,
 PRIMARY KEY(scope,key));
CREATE TRIGGER finalized_run_update BEFORE UPDATE ON runs WHEN OLD.state<>'begun'
 BEGIN SELECT RAISE(ABORT,'finalized run is immutable'); END;
CREATE TRIGGER finalized_run_delete BEFORE DELETE ON runs WHEN OLD.state<>'begun'
 BEGIN SELECT RAISE(ABORT,'finalized run is immutable'); END;
PRAGMA user_version=1;
COMMIT;
"""


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def _now() -> tuple[str, int]:
    nanoseconds = time.time_ns()
    stamp = datetime.fromtimestamp(nanoseconds / 1_000_000_000, timezone.utc).isoformat()
    return stamp, nanoseconds


def _connect(path: Path) -> sqlite3.Connection:
    database = sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True)
    database.row_factory = sqlite3.Row
    database.execute("PRAGMA foreign_keys=ON")
    if database.execute("PRAGMA user_version").fetchone()[0] != 1:
        database.close()
        raise ValueError("Not a supported prospective registry; use init on a new path")
    return database


def _registry_path(database_path: Path) -> Path:
    path = Path(database_path).resolve()
    if path.is_relative_to((ROOT / "data/raw").resolve()):
        raise ValueError("The prospective registry must be outside data/raw")
    return path


def init_registry(database_path: Path) -> Path:
    path = _registry_path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation prevents accidentally replacing any existing file.
    with path.open("xb"):
        pass
    try:
        with closing(sqlite3.connect(path)) as database:
            database.executescript(SCHEMA)
            # Protect observation evidence as well as the parent run.
            for table, owner in (
                ("run_reports", "SELECT state FROM runs WHERE run_id={row}.run_id"),
                ("observations", "SELECT r.state FROM runs r JOIN run_reports p USING(run_id) WHERE p.report_id={row}.report_id"),
                ("provenance", "SELECT state FROM runs WHERE run_id={row}.scope"),
            ):
                for operation, alias in (("INSERT", "NEW"), ("UPDATE", "OLD"), ("DELETE", "OLD")):
                    condition = f"({owner.format(row=alias)})<>'begun'"
                    if operation == "UPDATE":
                        condition += f" OR ({owner.format(row='NEW')})<>'begun'"
                    database.execute(
                        f"CREATE TRIGGER immutable_{table}_{operation.lower()} BEFORE {operation} ON {table} "
                        f"WHEN {condition} "
                        "BEGIN SELECT RAISE(ABORT,'finalized evidence is immutable'); END"
                    )
            database.execute("INSERT INTO provenance VALUES(?,?,?)", (
                "registry", "policy", _json({"version": POLICY, "created_at": _now()[0],
                "mtime_tolerance_seconds": 2, "meaning": "manual local observations; no certified CI finish or ML labels"}),
            ))
            database.commit()
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    return path


def _git(repository: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", str(repository), *arguments],
        capture_output=True, encoding="utf-8", errors="strict", timeout=30,
    )
    if result.returncode:
        raise ValueError(f"Git check failed: {' '.join(arguments)}: {result.stderr.strip()}")
    return result.stdout


def _fingerprint(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected a regular file, not a symlink: {path}")
    before = path.stat()
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    after = path.stat()
    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError(f"File changed while reading: {path}")
    return {"sha256": digest, "bytes": after.st_size, "mtime_ns": after.st_mtime_ns}


def _snapshot(repository: Path) -> dict:
    top = Path(_git(repository, "rev-parse", "--show-toplevel").strip()).resolve()
    if top != repository:
        raise ValueError("--repository must name the root of a Git working tree")
    entries = _git(repository, "ls-files", "-v", "-z").split("\0")
    if any(entry and (entry[0].islower() or entry[0] == "S") for entry in entries):
        raise ValueError("Git index flags assume-unchanged/skip-worktree are unsupported")
    sparse = subprocess.run(["git", "--no-optional-locks", "-C", str(repository), "config", "--bool", "--get", "core.sparseCheckout"],
                            capture_output=True, encoding="utf-8", timeout=30)
    if sparse.returncode not in (0, 1) or sparse.stdout.strip() == "true":
        raise ValueError("Sparse checkout is unsupported for local collection")
    if _git(repository, "status", "--porcelain=v1", "--untracked-files=no"):
        raise ValueError("Tracked files or index are modified; commit or restore them before collection")
    head = _git(repository, "rev-parse", "--verify", "HEAD").strip()
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", head):
        raise ValueError("A complete Git commit ID is required")
    _git(repository, "ls-files", "--error-unmatch", "--", "pom.xml")
    untracked = {}
    for relative in _git(repository, "ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if relative:
            path = repository / relative
            if not path.resolve().is_relative_to(repository):
                raise ValueError("Untracked file escapes the repository")
            fingerprint = _fingerprint(path)
            untracked[relative] = {key: fingerprint[key] for key in ("sha256", "bytes")}
    return {"head_sha": head, "pom_sha256": _fingerprint(repository / "pom.xml")["sha256"],
            "untracked": untracked}


def _report_directory(repository: Path, directory: Path) -> Path:
    directory = directory.resolve()
    if not directory.is_relative_to(repository) or directory.name != "surefire-reports" or directory.parent.name != "target":
        raise ValueError("Reports must be inside this repository in a target/surefire-reports directory")
    relative = (directory / ".testrank-output-check").relative_to(repository).as_posix()
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(repository), "check-ignore", "-v", "-z", "--stdin"],
                            input=relative + "\0", capture_output=True, encoding="utf-8", timeout=30)
    if result.returncode != 0:
        raise ValueError("Surefire output must be excluded by committed Git ignore rules (normally target/)")
    rule_file = (repository / result.stdout.split("\0", 1)[0]).resolve()
    if not rule_file.is_relative_to(repository):
        raise ValueError("Output exclusion must come from a tracked .gitignore in this repository")
    _git(repository, "ls-files", "--error-unmatch", "--", rule_file.relative_to(repository).as_posix())
    return directory


def _baseline(repository: Path) -> dict:
    baseline = {}
    for current, directories, files in os.walk(repository, followlinks=False):
        directories[:] = [name for name in directories if name != ".git" and not (Path(current) / name).is_symlink()]
        directory = Path(current)
        if directory.name != "surefire-reports" or directory.parent.name != "target":
            continue
        _report_directory(repository, directory)
        for name in sorted(files):
            if name.startswith("TEST-") and name.endswith(".xml"):
                path = directory / name
                baseline[path.relative_to(repository).as_posix()] = _fingerprint(path)
    return baseline


def begin_run(database_path: Path, repository: Path, project: str, run_id: str) -> dict:
    path, repository = _registry_path(database_path), Path(repository).resolve()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", run_id):
        raise ValueError("run-id must be 1–100 ASCII letters, digits, dots, underscores or hyphens")
    if not project.strip() or len(project) > 200:
        raise ValueError("A nonempty project label of at most 200 characters is required")
    if path.is_relative_to(repository):
        raise ValueError("The registry and its report archive must be outside the Maven repository")
    with closing(_connect(path)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        if database.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError("run-id already exists")
        if database.execute("SELECT 1 FROM runs WHERE repository=? AND state='begun'", (str(repository),)).fetchone():
            raise ValueError("An active run already exists for this repository in this registry")
        snapshot = _snapshot(repository)
        _report_directory(repository, repository / "target/surefire-reports")
        baseline = _baseline(repository)
        if _snapshot(repository) != snapshot:
            raise ValueError("Repository changed while recording begin")
        stamp, ns = _now()
        database.execute(
            "INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,baseline_reports_json,"
            "begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,'begun')",
            (run_id, project.strip(), str(repository), snapshot["head_sha"], snapshot["pom_sha256"],
             _json(snapshot["untracked"]), _json(baseline), stamp, ns),
        )
        database.execute("INSERT INTO provenance VALUES(?,?,?)", (run_id, "begin", _json({"policy": POLICY,
            "ignored_inputs_inventoried": False, "baseline_report_count": len(baseline)})))
    return {"run_id": run_id, "begun_at": stamp, "head_sha": snapshot["head_sha"], "baseline_reports": len(baseline)}


def _tag(element: ET.Element) -> str:
    return element.tag.rsplit("}", 1)[-1]


def parse_surefire(data: bytes) -> list[dict]:
    """One observation per testsuite occurrence and classname; never merge suites."""
    if len(data) > MAX_REPORT_BYTES:
        raise ValueError("Surefire report exceeds the size limit")
    text = data.decode("utf-8-sig")
    if "\0" in text or re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise ValueError("DTD, entity declarations and non-UTF-8 XML are forbidden")
    encoding = re.search(r"<\?xml\b[^?]*\bencoding\s*=\s*['\"]([^'\"]+)", text, re.IGNORECASE)
    if encoding and encoding[1].lower() not in ("utf-8", "utf8", "us-ascii"):
        raise ValueError("Only UTF-8 or ASCII XML reports are supported")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed Surefire XML: {exc}") from None
    if _tag(root) not in ("testsuite", "testsuites"):
        raise ValueError("Expected testsuite or testsuites XML root")
    parents = {child: parent for parent in root.iter() for child in parent}
    if any(_tag(node) == "testcase" and _tag(parents[node]) != "testsuite" for node in parents):
        raise ValueError("testcase must be a direct child of testsuite")
    observations = []
    for suite_index, suite in enumerate(node for node in root.iter() if _tag(node) == "testsuite"):
        classes: dict[str, list[dict]] = OrderedDict()
        for case in suite:
            if _tag(case) != "testcase":
                continue
            classname = (case.get("classname") or "").strip()
            if not classname:
                raise ValueError("Each testcase requires an explicit classname")
            tags = {_tag(child) for child in case}
            if tags & {"flakyFailure", "flakyError", "rerunFailure", "rerunError"}:
                raise ValueError("Surefire rerun/flaky outcomes require a separate collection policy")
            flags = [name for name in ("failure", "error", "skipped") if name in tags]
            if len(flags) > 1:
                raise ValueError("A testcase cannot simultaneously fail, error or be skipped")
            duration = None
            if case.get("time") is not None:
                try:
                    duration = float(case.get("time"))
                except ValueError:
                    raise ValueError("Invalid testcase duration") from None
                if not math.isfinite(duration) or duration < 0:
                    raise ValueError("Invalid testcase duration")
            classes.setdefault(classname, []).append({"name": case.get("name"), "status": flags[0] if flags else "no_failure_reported",
                                                     "duration_seconds": duration})
        suite_cases = [case for cases in classes.values() for case in cases]
        actual_counts = {"tests": len(suite_cases), **{
            attribute: sum(case["status"] == status for case in suite_cases)
            for attribute, status in (("failures", "failure"), ("errors", "error"), ("skipped", "skipped"))
        }}
        for attribute, actual in actual_counts.items():
            value = suite.get(attribute)
            if value is not None:
                if not re.fullmatch(r"[0-9]+", value.strip()):
                    raise ValueError(f"Invalid testsuite counter: {attribute}")
                if int(value.strip()) != actual:
                    raise ValueError(f"Inconsistent testsuite counter: {attribute}")
        for classname, cases in classes.items():
            duration = sum(case["duration_seconds"] for case in cases) if all(case["duration_seconds"] is not None for case in cases) else None
            if duration is not None and not math.isfinite(duration):
                raise ValueError("Class duration exceeds finite range")
            observations.append({"suite_index": suite_index, "classname": classname, "testcase_count": len(cases),
                "failures": sum(case["status"] == "failure" for case in cases),
                "errors": sum(case["status"] == "error" for case in cases),
                "skipped": sum(case["status"] == "skipped" for case in cases),
                "duration_seconds": duration, "testcases": cases})
    return observations


def finish_run(database_path: Path, run_id: str, exit_code: int, reports_dir: Path) -> dict:
    path = _registry_path(database_path)
    declared_at, declared_ns = _now()
    if isinstance(exit_code, bool) or not isinstance(exit_code, int) or not -(2**31) <= exit_code < 2**31:
        raise ValueError("exit-code must be a signed 32-bit integer")
    with closing(_connect(path)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        run = database.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run is None or run["state"] != "begun":
            raise ValueError("Run is absent or already finalized")
        if declared_ns < run["begun_at_ns"]:
            raise ValueError("Local clock moved backwards since begin")
        repository = Path(run["repository"])
        expected = {"head_sha": run["head_sha"], "pom_sha256": run["pom_sha256"], "untracked": json.loads(run["untracked_json"])}
        if _snapshot(repository) != expected:
            raise ValueError("HEAD, POM or untracked inventory changed since begin")
        directory = _report_directory(repository, Path(reports_dir))
        reports = sorted(directory.glob("TEST-*.xml"))
        if not reports and exit_code == 0:
            raise ValueError("Exit code 0 without Surefire reports is not a collected test run")
        if len(reports) > MAX_REPORTS:
            raise ValueError("Too many Surefire reports")
        baseline_hashes = {item["sha256"] for item in json.loads(run["baseline_reports_json"]).values()}
        archive_root = path.with_name(path.name + ".reports")
        if archive_root.is_symlink() or archive_root.resolve().is_relative_to(repository) or archive_root.resolve().is_relative_to((ROOT / "data/raw").resolve()):
            raise ValueError("The report archive must be outside the repository and data/raw, without a symlink")
        archive_root.mkdir(exist_ok=True)
        destination = archive_root / run_id
        if destination.exists():
            raise ValueError("Archive already exists; inspect an interrupted collection before retrying")
        total, observation_count = 0, 0
        with tempfile.TemporaryDirectory(prefix=".collect-", dir=archive_root) as temporary:
            staging = Path(temporary)
            fingerprints = {}
            for ordinal, report in enumerate(reports):
                if report.is_symlink() or not report.is_file() or not report.resolve().is_relative_to(repository):
                    raise ValueError("Surefire reports must be regular files inside the repository")
                before = report.stat()
                if before.st_size > MAX_REPORT_BYTES or total + before.st_size > MAX_TOTAL_BYTES:
                    raise ValueError("Surefire report exceeds the size limit")
                if before.st_mtime_ns > time.time_ns() + MTIME_TOLERANCE_NS:
                    raise ValueError("Surefire report has a timestamp in the future")
                with report.open("rb") as source:
                    data = source.read(MAX_REPORT_BYTES + 1)
                after = report.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns) or len(data) != before.st_size:
                    raise ValueError("Surefire report changed while reading")
                sha = hashlib.sha256(data).hexdigest()
                if sha in baseline_hashes or before.st_mtime_ns < run["begun_at_ns"] - MTIME_TOLERANCE_NS:
                    raise ValueError("Stale Surefire report: unchanged baseline content or timestamp before begin")
                parsed = parse_surefire(data)
                filename = f"{ordinal:04d}-{sha}.xml"
                (staging / filename).write_bytes(data)
                fingerprints[report] = {"sha256": sha, "bytes": before.st_size, "mtime_ns": before.st_mtime_ns}
                report_id = database.execute("INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,"
                    "source_mtime_ns,archive_relative_path) VALUES(?,?,?,?,?,?,?)", (run_id, ordinal,
                    report.relative_to(repository).as_posix(), sha, len(data), before.st_mtime_ns,
                    (destination / filename).relative_to(path.parent).as_posix())).lastrowid
                for observation in parsed:
                    database.execute("INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,skipped,"
                        "duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)", (report_id,
                        *[observation[key] for key in ("suite_index", "classname", "testcase_count", "failures", "errors", "skipped", "duration_seconds")],
                        _json(observation["testcases"])))
                total += len(data)
                observation_count += len(parsed)
            if _snapshot(repository) != expected or sorted(directory.glob("TEST-*.xml")) != reports:
                raise ValueError("Repository or report set changed during collection")
            if any(_fingerprint(report) != signature for report, signature in fingerprints.items()):
                raise ValueError("Surefire report changed during collection")
            observed_at, observed_ns = _now()
            if observed_ns < max(run["begun_at_ns"], declared_ns):
                raise ValueError("Local clock moved backwards during collection")
            database.execute("INSERT INTO provenance VALUES(?,?,?)", (run_id, "finish", _json({"policy": POLICY,
                "reports_directory": str(directory), "completion_kind": "manual_local_declaration",
                "ci_finished_at": None, "exhaustiveness_certified": False})))
            state = "finished_with_reports" if reports else "no_reports_nonzero_exit"
            database.execute("UPDATE runs SET state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,"
                "report_count=?,observation_count=? WHERE run_id=?", (state, exit_code, declared_at,
                observed_at, len(reports), observation_count, run_id))
            # Publish evidence before SQL commit. A rare crash here can leave an
            # orphan archive; its existence prevents automatic overwrite/retry.
            staging.rename(destination)
    return {"run_id": run_id, "state": state, "observed_available_at": observed_at,
            "reports": len(reports), "observations": observation_count, "exit_code": exit_code}


def abort_run(database_path: Path, run_id: str, reason: str) -> dict:
    path = _registry_path(database_path)
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
        raise ValueError("An abort reason of 1–2000 characters is required")
    with closing(_connect(path)) as database, database:
        database.execute("BEGIN IMMEDIATE")
        run = database.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if run is None or run["state"] != "begun":
            raise ValueError("Run is absent or already finalized")
        if database.execute("SELECT 1 FROM run_reports WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError("Pending run already contains evidence; inspect it before aborting")
        stamp, _ = _now()
        database.execute("INSERT INTO provenance VALUES(?,?,?)", (run_id, "abort", _json({
            "reason": reason.strip(), "aborted_at": stamp, "meaning": "manual abandonment; no result availability asserted"})))
        database.execute("UPDATE runs SET state='aborted',aborted_at=? WHERE run_id=?", (stamp, run_id))
    return {"run_id": run_id, "state": "aborted", "aborted_at": stamp}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, default=ROOT / "data/processed/prospective.sqlite")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    begin = commands.add_parser("begin")
    begin.add_argument("--repository", type=Path, required=True)
    begin.add_argument("--project", required=True)
    begin.add_argument("--run-id", required=True)
    finish = commands.add_parser("finish")
    finish.add_argument("--run-id", required=True)
    finish.add_argument("--exit-code", type=int, required=True)
    finish.add_argument("--reports-dir", type=Path, required=True)
    abort = commands.add_parser("abort")
    abort.add_argument("--run-id", required=True)
    abort.add_argument("--reason", required=True)
    args = parser.parse_args()
    try:
        if args.command == "init":
            result = {"database": str(init_registry(args.database)), "runs": 0}
        elif args.command == "begin":
            result = begin_run(args.database, args.repository, args.project, args.run_id)
        elif args.command == "finish":
            result = finish_run(args.database, args.run_id, args.exit_code, args.reports_dir)
        else:
            result = abort_run(args.database, args.run_id, args.reason)
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"Collection failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
