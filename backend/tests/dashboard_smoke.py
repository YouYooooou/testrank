"""Compare the running dashboard API with its read-only SQLite and model inputs."""

from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
import argparse
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "data/processed/expansion/2026-11-13-model/prospective-snapshot-model-2026-11-13.sqlite"
MODEL = ROOT / "data/processed/models/2026-11-13/logistic.json"
SPLIT = ROOT / "data/processed/temporal-splits/2026-11-09-balanced/split.json"


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def stamp(value):
    return None if value is None else datetime.fromisoformat(value.replace("Z", "+00:00"))


def status(run):
    if run["state"] == "no_reports_nonzero_exit":
        return "no_reports"
    if run["state"] == "begun":
        return "running"
    if run["state"] == "aborted":
        return "aborted"
    return "failed" if run["failures"] or run["errors"] or run["exit_code"] not in (None, 0) else "passed"


def compare_counts(document, expected, context):
    for key, value in expected.items():
        need(document.get(key) == value, f"{context}.{key}: expected {value!r}, received {document.get(key)!r}")


class Client:
    def __init__(self, base):
        parsed = urlsplit(base)
        need(parsed.scheme == "http" and parsed.hostname == "127.0.0.1" and not parsed.username
             and not parsed.password and parsed.path in ("", "/") and not parsed.query and not parsed.fragment,
             "Use an HTTP loopback URL without a path")
        self.base = base.rstrip("/")
        self.http = build_opener(ProxyHandler({}))
        self.requests = 0

    def request(self, path, method="GET", expected=200, document=None):
        data = None if document is None else json.dumps(document).encode("utf-8")
        headers = {"Accept": "application/json"}
        if document is not None:
            headers["Content-Type"] = "application/json"
        request = Request(self.base + path, data=data, headers=headers, method=method)
        self.requests += 1
        try:
            response = self.http.open(request, timeout=15)
        except HTTPError as error:
            response = error
        with response:
            code = response.code
            raw = response.read(8 * 1024 * 1024 + 1)
        need(code == expected, f"{method} {path}: expected HTTP {expected}, received {code}")
        need(len(raw) <= 8 * 1024 * 1024, "HTTP response exceeds verification size limit")
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise ValueError(f"{method} {path} did not return JSON") from None


def expected_runs(connection):
    decisions = {row["run_id"]: dict(row) for row in connection.execute("SELECT * FROM decisions")}
    runs = []
    for row in connection.execute("SELECT * FROM runs ORDER BY begun_at_ns DESC,run_id DESC"):
        run = dict(row)
        observations = [dict(value) for value in connection.execute(
            "SELECT o.* FROM observations o JOIN run_reports p USING(report_id) WHERE p.run_id=? ORDER BY o.observation_id",
            (run["run_id"],))]
        run["observations"] = observations
        for key in ("failures", "errors", "skipped"):
            run[key] = sum(value[key] for value in observations)
        run["test_count"] = sum(value["testcase_count"] for value in observations)
        durations = [value["duration_seconds"] for value in observations if value["duration_seconds"] is not None]
        run["xml_duration"] = math.fsum(durations) if durations else None
        run["decision"] = decisions.get(run["run_id"])
        run["status"] = status(run)
        runs.append(run)
    return runs


def compare_summary(document, run):
    compare_counts(document, {
        "id": run["run_id"], "project": run["project"], "commitSha": run["head_sha"],
        "state": run["state"], "status": run["status"], "exitCode": run["exit_code"],
        "reportCount": run["report_count"], "classCount": len(run["observations"]),
        "testCount": run["test_count"], "failures": run["failures"], "errors": run["errors"],
        "skipped": run["skipped"], "decisionAvailable": run["decision"] is not None,
    }, run["run_id"])
    need(stamp(document["startedAt"]) == stamp(run["begun_at"]), "Run start timestamp differs from SQLite")
    need(stamp(document["finishedAt"]) == stamp(run["observed_available_at"] or run["aborted_at"]),
         "Run finish timestamp differs from SQLite")
    if run["xml_duration"] is not None:
        need(document["durationSeconds"] is not None
             and math.isclose(document["durationSeconds"], run["xml_duration"], rel_tol=1e-10, abs_tol=1e-9),
             "Cumulative XML duration differs from SQLite")
    else:
        need(document["durationSeconds"] is None, "Unknown XML duration became a measured zero")


def paginated(client, query=None):
    result, page, total = [], 0, None
    while total is None or len(result) < total:
        parameters = {"size": 12, "page": page, **(query or {})}
        data = client.request("/api/runs?" + urlencode(parameters))
        compare_counts(data, {"page": page, "size": 12}, "pagination")
        need(isinstance(data["total"], int) and data["total"] >= 0 and isinstance(data["items"], list),
             "Invalid page metadata")
        need(total is None or total == data["total"], "Page total changed during read-only verification")
        total = data["total"]
        need(data["items"] or len(result) == total, "Pagination stopped before its declared total")
        result.extend(data["items"])
        need(len(result) <= total and page < 1000, "Invalid or excessive pagination")
        page += 1
    need(len({run["id"] for run in result}) == len(result), "Pagination contains duplicate runs")
    return result


def compare_observations(actual, expected):
    need(len(actual) == len(expected), "Run detail has the wrong observation count")
    remaining = list(actual)
    for stored in expected:
        matches = [row for row in remaining if row["classname"] == stored["classname"]]
        need(matches, "Run detail omitted a registered class")
        row = matches[0]
        remaining.remove(row)
        compare_counts(row, {"testCount": stored["testcase_count"], "failures": stored["failures"],
                            "errors": stored["errors"], "skipped": stored["skipped"]}, stored["classname"])
        if stored["duration_seconds"] is not None:
            need(math.isclose(row["durationSeconds"], stored["duration_seconds"], rel_tol=1e-10, abs_tol=1e-9),
                 "Class duration differs from XML evidence")
        cases = json.loads(stored["testcases_json"])
        need(len(row["testcases"]) == len(cases), "Detail omitted reported methods")
        for actual_case, expected_case in zip(row["testcases"], cases, strict=True):
            expected_status = {"failure": "failed", "no_failure_reported": "passed"}.get(expected_case["status"], expected_case["status"])
            need(actual_case["name"] == expected_case["name"] and actual_case["status"] == expected_status
                 and actual_case["durationSeconds"] == expected_case["duration_seconds"],
                 "Reported method identity, status or duration changed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8091")
    parser.add_argument("--ranking-url", default="http://127.0.0.1:8765")
    parser.add_argument("--registry", type=Path, default=REGISTRY)
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--split", type=Path, default=SPLIT)
    parser.add_argument("--ranker-unavailable", action="store_true", help="Expect an already stopped ranking service")
    args = parser.parse_args()
    registry, model_path, split_path = (path.resolve(strict=True) for path in (args.registry, args.model, args.split))
    paths = (registry, model_path, split_path)
    pins = {str(path): sha(path) for path in paths}
    sidecars = {suffix: registry.with_name(registry.name + suffix).exists() for suffix in ("-wal", "-shm", "-journal")}
    model, split = (json.loads(path.read_text(encoding="utf-8")) for path in (model_path, split_path))
    need(model["source_split_sha256"] == pins[str(split_path)], "Model refers to a different temporal split")
    with closing(sqlite3.connect(registry.as_uri() + "?mode=ro&immutable=1", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        need(connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok", "Source registry is inconsistent")
        runs = expected_runs(connection)
    need(runs, "Verification requires a nonempty registry")
    by_id = {run["run_id"]: run for run in runs}
    client = Client(args.base_url)
    health = client.request("/api/health")
    compare_counts(health, {"status": "ok", "registryAvailable": True, "readOnly": True,
                           "rankingServiceAvailable": not args.ranker_unavailable}, "health")
    overview = client.request("/api/overview")
    compare_counts(overview, {
        "projectCount": len({run["project"] for run in runs}), "runCount": len(runs),
        "completedRunCount": sum(run["state"] == "finished_with_reports" for run in runs),
        "failedRunCount": sum(run["status"] == "failed" for run in runs),
        "noReportRunCount": sum(run["state"] == "no_reports_nonzero_exit" for run in runs),
        "classObservationCount": sum(len(run["observations"]) for run in runs),
        "testCount": sum(run["test_count"] for run in runs), "failureCount": sum(run["failures"] for run in runs),
        "errorCount": sum(run["errors"] for run in runs), "skippedCount": sum(run["skipped"] for run in runs),
    }, "overview")
    compare_counts(overview["source"], {"readOnly": True, "registryName": registry.name}, "source")
    recent = overview["recentRuns"]
    need(recent and [run["id"] for run in recent] == [run["run_id"] for run in runs[:len(recent)]],
         "Recent execution order differs from SQLite")
    for document in recent:
        compare_summary(document, by_id[document["id"]])
    daily = defaultdict(lambda: {"runs": 0, "tests": 0, "failures": 0, "errors": 0})
    for run in runs:
        row = daily[stamp(run["begun_at"]).date().isoformat()]
        row["runs"] += 1
        row["tests"] += run["test_count"]
        row["failures"] += run["failures"]
        row["errors"] += run["errors"]
    need(len(overview["dailyActivity"]) == len(daily)
         and {day["date"] for day in overview["dailyActivity"]} == set(daily), "Activity omitted or duplicated a date")
    for day in overview["dailyActivity"]:
        need(day["date"] in daily, "Activity contains an unknown date")
        compare_counts(day, daily[day["date"]], "dailyActivity")
    listed = paginated(client)
    need([run["id"] for run in listed] == [run["run_id"] for run in runs], "Run pagination differs from SQLite")
    for document in listed:
        compare_summary(document, by_id[document["id"]])
    projects = client.request("/api/projects")
    need({project["id"] for project in projects} == {run["project"] for run in runs}, "Project population differs")
    for project in projects:
        members = [run for run in runs if run["project"] == project["id"]]
        compare_counts(project, {
            "runCount": len(members), "testCount": sum(run["test_count"] for run in members),
            "failureCount": sum(run["failures"] for run in members), "errorCount": sum(run["errors"] for run in members),
            "classObservationCount": sum(len(run["observations"]) for run in members),
            "failedRunCount": sum(run["status"] == "failed" for run in members),
        }, project["id"])
        separator = "@" if "@" in project["id"] else ":"
        parts = project["id"].split(separator, 1)
        need(project["owner"] == (parts[0] if len(parts) == 2 else "")
             and project["name"] == parts[-1] and stamp(project["lastRunAt"]) == stamp(members[0]["begun_at"]),
             "Project identity or latest activity differs from SQLite")
        need([run["id"] for run in paginated(client, {"project": project["id"]})]
             == [run["run_id"] for run in members], "URL-encoded project filter differs from SQLite")
    for name in ("passed", "failed", "no_reports", "running", "aborted"):
        need([run["id"] for run in paginated(client, {"status": name})]
             == [run["run_id"] for run in runs if run["status"] == name], f"Status filter {name} differs")
    need([run["id"] for run in paginated(client, {"query": runs[0]["run_id"]})] == [runs[0]["run_id"]],
         "Exact run-id search returned a different population")
    for query in ({"page": -1}, {"size": 0}, {"status": "unsupported"}):
        client.request("/api/runs?" + urlencode(query), expected=400)
    inspected = {runs[0]["run_id"], runs[-1]["run_id"]}
    inspected.update(next(run["run_id"] for run in runs if run["status"] == category)
                     for category in ("failed", "no_reports") if any(run["status"] == category for run in runs))
    for run_id in sorted(inspected):
        stored = by_id[run_id]
        detail = client.request("/api/runs/" + quote(run_id, safe=""))
        compare_summary(detail, stored)
        need(detail["repository"] == stored["repository"]
             and stamp(detail["observedAvailableAt"]) == stamp(stored["observed_available_at"]), "Detail provenance differs")
        decision = stored["decision"]
        need(detail["decisionSha256"] == (decision["payload_sha256"] if decision else None), "Decision digest differs")
        if decision:
            payload = json.loads(decision["payload_json"])
            need(detail["candidateClasses"] == payload["candidate_classes"], "Pre-test candidate population changed")
            need(stamp(detail["decisionRecordedAt"]) == stamp(decision["recorded_at"]), "Decision date changed")
        compare_observations(detail["observations"], stored["observations"])
    model_api = client.request("/api/model")
    compare_counts(model_api, {
        "status": model["status"], "sha256": pins[str(model_path)], "featureCount": len(model["feature_names"]),
        "trainingRows": model["training"]["rows"], "positiveTrainingRows": model["training"]["positive_rows"],
        "validationRows": len(split["partitions"]["validation"]), "testRows": len(split["partitions"]["test"]),
        "validationPositiveRows": sum(row["label"] for row in split["partitions"]["validation"]),
        "testPositiveRows": sum(row["label"] for row in split["partitions"]["test"]),
    }, "model")
    need(isinstance(model_api["limitations"], list) and model_api["limitations"], "Model limitations missing")
    client.request("/api/runs/dashboard-smoke-unknown-run", expected=404)
    client.request("/api/runs/dashboard-smoke-unknown-run/ranking", method="POST", expected=404)
    without_decision = next((run for run in runs if run["decision"] is None), None)
    if without_decision:
        client.request("/api/runs/" + quote(without_decision["run_id"], safe="") + "/ranking", method="POST", expected=422)
    replays = [run for run in runs if run["decision"] is not None
               and stamp(run["begun_at"]) > stamp(model["training"]["latest_outcome_available_at"])][:4]
    need(len(replays) == 4, "Fixture requires four recent scoreable decisions")
    ranking_client = Client(args.ranking_url)
    for run in replays:
        path = "/api/runs/" + quote(run["run_id"], safe="") + "/ranking"
        if args.ranker_unavailable:
            client.request(path, method="POST", expected=503)
            continue
        reference = {"run_id": run["run_id"], "decision_sha256": run["decision"]["payload_sha256"]}
        direct = ranking_client.request("/rank", method="POST", document=reference)
        replay = client.request(path, method="POST")
        compare_counts(replay, {"runId": run["run_id"], "kind": "replay", "modelSha256": pins[str(model_path)],
                               "decisionSha256": reference["decision_sha256"], "snapshotSha256": pins[str(registry)],
                               "order": direct["order"], "scores": direct["scores"]}, run["run_id"] + " replay")
        need(stamp(replay["calculatedAt"]) is not None, "Replay timestamp is missing")
    for path in paths:
        need(sha(path) == pins[str(path)], "A source file changed during dashboard consultation")
    need(all(registry.with_name(registry.name + suffix).exists() == existed for suffix, existed in sidecars.items()),
         "Dashboard consultation changed SQLite sidecars")
    print(json.dumps({"verified": True, "runs": len(runs), "observations": overview["classObservationCount"],
                      "tests": overview["testCount"], "replays_checked": len(replays), "http_requests": client.requests,
                      "ranking_available": not args.ranker_unavailable, "source_sha256": pins[str(registry)],
                      "verified_at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, URLError) as error:
        sys.exit(f"Dashboard verification failed: {error}")
