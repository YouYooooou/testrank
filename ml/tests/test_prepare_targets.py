"""Targets preserve evidence while refusing ambiguous labels and future history."""

from __future__ import annotations

from contextlib import closing
import csv
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.normalize_dataset import normalize_dataset
from ml.scripts.prepare_targets import available_history, prepare_targets, write_reports


PROJECT = "example@demo"
RAW_HEADER = [
    "travisJobId", "testName", "index", "duration", "count", "failures", "errors", "skipped"
]


def result(
    job: int = 10, test: str = "example.Test", index: int = 0, *, duration: object = 1,
    count: int = 1, failures: int = 0, errors: int = 0, skipped: int = 0,
) -> list[object]:
    return [job, test, index, duration, count, failures, errors, skipped]


def ci_job(
    job: int, build: int, start: str | None, finish: str | None = None, *,
    project: str = PROJECT, conflict: int = 0,
) -> tuple:
    return (project, str(job), str(build), str(build), start, finish, "passed", "sha", "fixture", conflict)


class PrepareTargetsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "MSR2"
        self.root.mkdir()
        self.normalized = self.directory / "normalized.sqlite"
        self.database = self.directory / "targets.sqlite"
        self.projects: set[str] = set()

    def make_project(self, rows: list[list[object]], project: str = PROJECT) -> Path:
        path = self.root / project / f"{project}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(RAW_HEADER)
            writer.writerows(rows)
        self.projects.add(project)
        return path

    def prepare(self, metadata_rows: list[tuple] | None = None) -> dict:
        metadata = None
        if metadata_rows is not None:
            metadata = self.directory / "ci.sqlite"
            with closing(sqlite3.connect(metadata)) as connection, connection:
                connection.executescript("""
                    CREATE TABLE jobs (
                        project TEXT,job_id TEXT,build_id TEXT,build_number TEXT,
                        started_at TEXT,finished_at TEXT,status TEXT,commit_sha TEXT,
                        source TEXT,conflict INTEGER
                    );
                    CREATE TABLE job_commits (
                        project TEXT,job_id TEXT,commit_sha TEXT,source TEXT,
                        PRIMARY KEY(project,job_id,commit_sha,source)
                    );
                """)
                connection.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)", metadata_rows)
        normalize_dataset(self.root, self.normalized, projects=sorted(self.projects), metadata_database=metadata)
        return prepare_targets(self.normalized, self.database)

    def query(self, sql: str, arguments: tuple = (), *, path: Path | None = None) -> list[dict]:
        with closing(sqlite3.connect(path or self.database)) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(sql, arguments)]

    def targets(self) -> dict[tuple[str, str, str], dict]:
        return {(row["project"], str(row["job_id"]), row["test_name"]): row
                for row in self.query("SELECT * FROM class_targets")}

    def policy_reasons(self, target_id: int) -> set[str]:
        return {row["code"] for row in self.query(
            "SELECT code FROM target_reasons WHERE target_id=? AND category='policy'", (target_id,)
        )}

    def test_unique_candidates_preserve_labels_and_observation_lineage(self) -> None:
        source = self.make_project([result(test="example.A"), result(test="example.B", index=1, failures=1)])
        report = self.prepare()
        expected = {"observations": 2, "class_groups": 2, "policy_candidates": 2,
                    "review_groups": 0, "label_0": 1, "label_1": 1}
        for key, value in expected.items():
            self.assertEqual(report["totals"][key], value)
        targets = self.targets()
        self.assertEqual(targets[(PROJECT, "10", "example.A")]["candidate_label"], 0)
        self.assertEqual(targets[(PROJECT, "10", "example.B")]["candidate_label"], 1)
        lineage = self.query("SELECT * FROM target_observations ORDER BY record_number")
        self.assertEqual(len(lineage), 2)
        self.assertEqual([row["record_number"] for row in lineage], [1, 2])
        self.assertEqual([row["source_line_end"] for row in lineage], [2, 3])
        self.assertEqual(len({row["execution_id"] for row in lineage}), 2)
        expected_sha = hashlib.sha256(source.read_bytes()).hexdigest()
        for row in lineage:
            self.assertEqual(row["source_sha256"], expected_sha)
            self.assertTrue(row["source_file"].endswith(f"{PROJECT}.csv"))

    def test_all_repeated_groups_have_null_labels_even_when_observed_labels_agree(self) -> None:
        self.make_project([
            result(10), result(10), result(20, failures=1), result(20, failures=1),
            result(30), result(30, failures=1),
        ])
        report = self.prepare()
        self.assertEqual(report["totals"]["observations"], 6)
        self.assertEqual(report["totals"]["class_groups"], 3)
        self.assertEqual(report["totals"]["policy_candidates"], 0)
        self.assertEqual(report["totals"]["review_groups"], 3)
        self.assertEqual(report["totals"]["label_0"], 0)
        self.assertEqual(report["totals"]["label_1"], 0)
        for target in self.targets().values():
            self.assertIsNone(target["candidate_label"])
            self.assertEqual(target["observation_count"], 2)
            self.assertEqual(target["policy_candidate"], 0)
            self.assertIn("repeated_class_requires_review", self.policy_reasons(target["target_id"]))
        self.assertEqual(self.query("SELECT * FROM historical_candidates"), [])
        self.assertEqual(self.query("SELECT * FROM future_history_seed"), [])

    def test_absent_non_skipped_methods_do_not_become_negative_labels(self) -> None:
        self.make_project([
            result(10, count=0), result(20, count=3, skipped=3),
            result(30, count=3, skipped=2, errors=1), result(40),
        ])
        self.prepare()
        targets = self.targets()
        for job in ("10", "20"):
            target = targets[(PROJECT, job, "example.Test")]
            self.assertIsNone(target["candidate_label"])
            self.assertIn("no_non_skipped_methods_reported", self.policy_reasons(target["target_id"]))
        self.assertEqual(targets[(PROJECT, "30", "example.Test")]["candidate_label"], 1)
        self.assertEqual(targets[(PROJECT, "40", "example.Test")]["candidate_label"], 0)

    def test_zero_duration_observation_remains_a_candidate(self) -> None:
        self.make_project([result(duration=0)])
        self.prepare()
        target = next(iter(self.targets().values()))
        self.assertEqual(target["candidate_label"], 0)
        self.assertEqual(target["policy_candidate"], 1)
        lineage = self.query("SELECT execution_id FROM target_observations")[0]
        execution = self.query("SELECT duration_seconds FROM test_executions WHERE execution_id=?",
                               (lineage["execution_id"],), path=self.normalized)[0]
        self.assertEqual(execution["duration_seconds"], 0)

    def test_name_heuristics_exclude_unqualified_and_atypical_groups(self) -> None:
        self.make_project([
            result(10, "example.Qualified"), result(20, "proxy"),
            result(30, "//module/path:Test"), result(40, "example.Échec"),
        ])
        self.prepare()
        targets = self.targets()
        self.assertEqual(targets[(PROJECT, "10", "example.Qualified")]["candidate_label"], 0)
        unqualified = targets[(PROJECT, "20", "proxy")]
        self.assertIsNone(unqualified["candidate_label"])
        self.assertIn("unqualified_name_requires_review", self.policy_reasons(unqualified["target_id"]))
        for job, name in (("30", "//module/path:Test"), ("40", "example.Échec")):
            target = targets[(PROJECT, job, name)]
            self.assertIsNone(target["candidate_label"])
            self.assertIn("atypical_name_requires_review", self.policy_reasons(target["target_id"]))

    def test_labels_without_ci_metadata_have_no_usable_temporal_context(self) -> None:
        self.make_project([result(failures=1)])
        self.prepare()
        target = next(iter(self.targets().values()))
        self.assertEqual(target["candidate_label"], 1)
        self.assertEqual(target["context_usable"], 0)
        self.assertIsNone(target["historical_available_at"])
        with self.assertRaises(ValueError):
            available_history(self.database, PROJECT, "10")

    def test_missing_ci_finishes_allow_future_seeds_but_no_historical_results(self) -> None:
        self.make_project([result(10), result(20)])
        report = self.prepare([
            ci_job(10, 100, "2016-01-01T08:00:00+00:00"),
            ci_job(20, 200, "2016-01-01T10:00:00+00:00"),
        ])
        self.assertEqual(report["totals"]["historical_candidates"], 0)
        self.assertEqual(report["totals"]["future_seed_candidates"], 2)
        self.assertEqual(available_history(self.database, PROJECT, "20"), [])
        self.assertTrue(all(target["context_usable"] == 1 for target in self.targets().values()))

    def test_history_requires_strict_past_finish_same_project_and_different_build(self) -> None:
        self.make_project([result(job) for job in (10, 20, 30, 100, 101)])
        other = "other@library"
        self.make_project([result(200)], other)
        self.prepare([
            ci_job(10, 10, "2016-01-01T09:00:00+00:00", "2016-01-01T09:30:00+00:00"),
            ci_job(20, 20, "2016-01-01T09:00:00+00:00", "2016-01-01T10:00:00+00:00"),
            ci_job(30, 30, "2016-01-01T09:45:00+00:00", "2016-01-01T10:05:00+00:00"),
            ci_job(100, 100, "2016-01-01T11:00:00+01:00"),
            ci_job(101, 100, "2016-01-01T11:00:00+01:00"),
            ci_job(200, 200, "2016-01-01T08:00:00+00:00", "2016-01-01T08:30:00+00:00", project=other),
        ])
        expected = self.targets()[(PROJECT, "10", "example.Test")]["target_id"]
        self.assertEqual(available_history(self.database, PROJECT, "100"), [expected])

    def test_missing_sibling_finish_blocks_history_for_the_whole_build(self) -> None:
        self.make_project([result(10), result(11), result(100)])
        self.prepare([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(11, 10, "2016-01-01T08:00:00+00:00"),
            ci_job(100, 100, "2016-01-01T10:00:00+00:00"),
        ])
        self.assertEqual(available_history(self.database, PROJECT, "100"), [])
        for job in ("10", "11"):
            self.assertIsNone(self.targets()[(PROJECT, job, "example.Test")]["historical_available_at"])

    def test_naive_reversed_malformed_and_future_ci_dates_have_no_usable_context(self) -> None:
        self.make_project([result(job) for job in (10, 20, 30, 40)])
        report = self.prepare([
            ci_job(10, 10, "2016-01-01T08:00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(20, 20, "2016-01-01T10:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(30, 30, "2099-01-01T10:00:00+00:00"),
            ci_job(40, 40, "2016-01-01T08:00:00+00:00", "not-a-date"),
        ])
        self.assertEqual(report["totals"]["future_seed_candidates"], 0)
        self.assertEqual(report["totals"]["historical_candidates"], 0)
        for target in self.targets().values():
            self.assertEqual(target["context_usable"], 0)
            with self.assertRaises(ValueError):
                available_history(self.database, PROJECT, target["job_id"])

    def test_conflicting_sibling_disables_context_for_all_jobs_in_its_build(self) -> None:
        self.make_project([result(10), result(11)])
        self.prepare([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(11, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00", conflict=1),
        ])
        for target in self.targets().values():
            self.assertEqual(target["context_usable"], 0)
            self.assertIsNone(target["historical_available_at"])
        with self.assertRaises(ValueError):
            available_history(self.database, PROJECT, "10")

    def test_observed_capture_time_is_current_utc_and_never_reenters_past_history(self) -> None:
        self.make_project([result(10), result(20)])
        before = datetime.now(timezone.utc)
        self.prepare([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00"),
            ci_job(20, 20, "2016-01-01T10:00:00+00:00"),
        ])
        after = datetime.now(timezone.utc)
        for target in self.targets().values():
            capture = datetime.fromisoformat(target["observed_available_at"])
            self.assertEqual(capture.utcoffset(), timedelta(0))
            self.assertLessEqual(before, capture)
            self.assertLessEqual(capture, after)
            self.assertIsNone(target["historical_available_at"])
        self.assertEqual(len(self.query("SELECT * FROM future_history_seed")), 2)
        self.assertEqual(available_history(self.database, PROJECT, "20"), [])

    def test_modified_targets_database_is_rejected_by_manifest_verification(self) -> None:
        self.make_project([result()])
        self.prepare([ci_job(10, 10, "2016-01-01T08:00:00+00:00")])
        self.assertTrue(self.database.with_suffix(".manifest.json").is_file())
        self.assertEqual(available_history(self.database, PROJECT, "10"), [])
        with closing(sqlite3.connect(self.database)) as connection, connection:
            connection.execute("CREATE TABLE unexpected_mutation(marker TEXT)")
        with self.assertRaises(ValueError):
            available_history(self.database, PROJECT, "10")

    def test_invalid_new_input_preserves_existing_targets_and_manifest(self) -> None:
        self.make_project([result()])
        self.prepare()
        before = self.database.read_bytes()
        manifest = self.database.with_suffix(".manifest.json")
        manifest_before = manifest.read_bytes()
        invalid = self.directory / "invalid-normalized.sqlite"
        with closing(sqlite3.connect(invalid)) as connection, connection:
            connection.execute("CREATE TABLE unexpected_input(marker TEXT)")
        with self.assertRaises((ValueError, sqlite3.Error)):
            prepare_targets(invalid, self.database)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(manifest.read_bytes(), manifest_before)

    def test_source_hash_is_unchanged_and_report_roundtrips(self) -> None:
        self.make_project([result()])
        normalize_dataset(self.root, self.normalized, projects=[PROJECT])
        before = hashlib.sha256(self.normalized.read_bytes()).hexdigest()
        report = prepare_targets(self.normalized, self.database)
        self.assertEqual(hashlib.sha256(self.normalized.read_bytes()).hexdigest(), before)
        output = self.directory / "reports"
        write_reports(report, output)
        self.assertEqual(json.loads((output / "targets.json").read_text(encoding="utf-8")), report)
        self.assertIn(PROJECT, (output / "targets.md").read_text(encoding="utf-8"))
        json.dumps(report, allow_nan=False)

    def test_empty_normalized_source_yields_an_empty_verified_snapshot(self) -> None:
        self.make_project([])
        report = self.prepare()
        for key in ("observations", "class_groups", "policy_candidates", "review_groups", "label_0", "label_1",
                    "historical_candidates", "future_seed_candidates"):
            self.assertEqual(report["totals"][key], 0)
        self.assertEqual(self.query("SELECT * FROM class_targets"), [])
        self.assertEqual(self.query("SELECT * FROM target_observations"), [])
        self.assertTrue(self.database.with_suffix(".manifest.json").is_file())


if __name__ == "__main__":
    unittest.main()
