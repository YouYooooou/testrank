"""Build-level time consistency and source protection for class/job targets."""

from __future__ import annotations

from contextlib import closing
import csv
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.normalize_dataset import normalize_dataset
from ml.scripts.prepare_targets import available_history, prepare_targets
from ml.tests.test_prepare_targets import PROJECT, RAW_HEADER, ci_job, result


class TargetPolicyEdgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "MSR2"
        self.normalized = self.directory / "normalized.sqlite"
        self.targets = self.directory / "targets.sqlite"

    def normalize(self, rows: list[list[object]], metadata_rows: list[tuple] | None = None) -> None:
        path = self.root / PROJECT / f"{PROJECT}.csv"
        path.parent.mkdir(parents=True)
        with path.open("w", encoding="utf-8", newline="") as source:
            writer = csv.writer(source)
            writer.writerow(RAW_HEADER)
            writer.writerows(rows)

        metadata = None
        if metadata_rows is not None:
            metadata = self.directory / "ci.sqlite"
            with closing(sqlite3.connect(metadata)) as database, database:
                database.executescript("""
                    CREATE TABLE jobs(
                        project TEXT,job_id TEXT,build_id TEXT,build_number TEXT,
                        started_at TEXT,finished_at TEXT,status TEXT,commit_sha TEXT,
                        source TEXT,conflict INTEGER
                    );
                    CREATE TABLE job_commits(
                        project TEXT,job_id TEXT,commit_sha TEXT,source TEXT,
                        PRIMARY KEY(project,job_id,commit_sha,source)
                    );
                """)
                database.executemany("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)", metadata_rows)
        normalize_dataset(self.root, self.normalized, projects=[PROJECT], metadata_database=metadata)

    def prepared_targets(self, metadata_rows: list[tuple]) -> dict[str, dict]:
        # Each sibling has one unambiguous observation. Only temporal context
        # should be affected by contradictory build-level metadata.
        self.normalize([result(10), result(11), result(100)], metadata_rows)
        prepare_targets(self.normalized, self.targets)
        with closing(sqlite3.connect(self.targets)) as database:
            database.row_factory = sqlite3.Row
            return {str(row["job_id"]): dict(row) for row in database.execute("SELECT * FROM class_targets")}

    def assert_siblings_have_no_usable_history(self, targets: dict[str, dict]) -> None:
        for job in ("10", "11"):
            with self.subTest(job=job):
                self.assertEqual(targets[job]["policy_candidate"], 1)
                self.assertEqual(targets[job]["candidate_label"], 0)
                self.assertEqual(targets[job]["context_usable"], 0)
                self.assertIsNone(targets[job]["historical_available_at"])
        self.assertEqual(targets["100"]["context_usable"], 1)
        self.assertEqual(available_history(self.targets, PROJECT, "100"), [])

    def test_different_sibling_start_times_block_the_whole_build_without_a_conflict_flag(self) -> None:
        targets = self.prepared_targets([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(11, 10, "2016-01-01T08:01:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(100, 100, "2016-01-01T10:00:00+00:00"),
        ])
        self.assert_siblings_have_no_usable_history(targets)

    def test_equivalent_sibling_timestamps_with_different_offsets_remain_usable(self) -> None:
        targets = self.prepared_targets([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(11, 10, "2016-01-01T09:00:00+01:00", "2016-01-01T10:00:00+01:00"),
            ci_job(100, 100, "2016-01-01T10:00:00+00:00"),
        ])
        expected_finish = datetime(2016, 1, 1, 9, tzinfo=timezone.utc)
        for job in ("10", "11"):
            with self.subTest(job=job):
                self.assertEqual(targets[job]["context_usable"], 1)
                self.assertEqual(targets[job]["candidate_label"], 0)
                self.assertEqual(datetime.fromisoformat(targets[job]["historical_available_at"]), expected_finish)
        self.assertCountEqual(
            available_history(self.targets, PROJECT, "100"),
            [targets["10"]["target_id"], targets["11"]["target_id"]],
        )

    def test_different_sibling_finish_times_block_the_whole_build_without_a_conflict_flag(self) -> None:
        targets = self.prepared_targets([
            ci_job(10, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:00:00+00:00"),
            ci_job(11, 10, "2016-01-01T08:00:00+00:00", "2016-01-01T09:01:00+00:00"),
            ci_job(100, 100, "2016-01-01T10:00:00+00:00"),
        ])
        self.assert_siblings_have_no_usable_history(targets)

    def test_same_source_and_destination_is_rejected_without_changing_source(self) -> None:
        self.normalize([result()])
        before = self.normalized.read_bytes()
        manifest = self.normalized.with_suffix(".manifest.json")
        self.assertFalse(manifest.exists())
        with self.assertRaises(ValueError):
            prepare_targets(self.normalized, self.normalized)
        self.assertEqual(self.normalized.read_bytes(), before)
        self.assertFalse(manifest.exists())

    def test_mixed_skipped_repetition_remains_unlabelled_without_marking_whole_group_skipped(self) -> None:
        self.normalize([
            result(10, count=3, skipped=3), result(10, index=1, count=3),
            result(20, count=3, skipped=3), result(20, index=1, count=3, skipped=3),
        ])
        prepare_targets(self.normalized, self.targets)
        with closing(sqlite3.connect(self.targets)) as database:
            labels = database.execute("SELECT candidate_label FROM class_targets").fetchall()
            self.assertEqual(labels, [(None,), (None,)])
            skipped_jobs = database.execute(
                "SELECT c.job_id FROM target_reasons r JOIN class_targets c USING(target_id) "
                "WHERE r.category='policy' AND r.code='no_non_skipped_methods_reported'"
            ).fetchall()
            self.assertEqual(skipped_jobs, [("20",)])
            self.assertEqual(database.execute("SELECT COUNT(*) FROM target_observations").fetchone()[0], 4)


if __name__ == "__main__":
    unittest.main()
