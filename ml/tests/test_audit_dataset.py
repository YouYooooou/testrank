"""Synthetic checks for repeated RTPTorrent executions and positional ambiguity."""

from __future__ import annotations

import csv
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.audit_dataset import audit_dataset, write_reports


PROJECT = "example@demo"
RAW_HEADER = [
    "travisJobId", "testName", "index", "duration", "count", "failures", "errors", "skipped"
]


def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def result(
    job: object = 10,
    test: str = "example.Test",
    index: object = 0,
    *,
    duration: object = "0.60",
    count: object = 1,
    failures: object = 0,
    errors: object = 0,
    skipped: object = 0,
) -> list[object]:
    return [job, test, index, duration, count, failures, errors, skipped]


class AuditDatasetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "MSR2"
        self.root.mkdir()
        self.work = self.directory / "audit-work"

    def make_project(self, rows: list[list[object]], project: str = PROJECT) -> Path:
        path = self.root / project / f"{project}.csv"
        write_csv(path, RAW_HEADER, rows)
        return path

    def audit(self, *, partitions: int = 4, projects: list[str] | None = None) -> dict:
        return audit_dataset(self.root, projects=projects, work_dir=self.work, partitions=partitions)

    def project(self, report: dict) -> dict:
        self.assertEqual(len(report["projects"]), 1)
        self.assertEqual(report["projects"][0]["project"], PROJECT)
        return report["projects"][0]

    def test_pass_fail_fail_pair_separates_exact_duplicates_and_conflicting_labels(self) -> None:
        passed = result(index=0)
        failed = result(index=1, failures=1)
        self.make_project([passed, failed, failed])
        project = self.project(self.audit())
        raw = project["raw"]
        self.assertEqual(raw["rows"], 3)
        self.assertEqual(raw["valid_rows"], 3)
        self.assertEqual(raw["jobs"], 1)
        self.assertEqual(raw["failed_jobs"], 1)
        quality = project["quality"]
        expected = {
            "distinct_job_class_pairs": 1,
            "repeated_job_class_pairs": 1,
            "repeated_pair_rows": 3,
            "repeated_pair_extra_rows": 2,
            "jobs_with_repeated_classes": 1,
            "exact_duplicate_extra_rows": 1,
            "divergent_job_class_pairs": 1,
            "consistent_nonfailure_pairs": 0,
            "consistent_failure_pairs": 0,
            "conflicting_label_pairs": 1,
            "repeated_job_position_pairs": 1,
            "position_collision_pairs": 0,
        }
        for field, value in expected.items():
            with self.subTest(field=field):
                self.assertEqual(quality[field], value)

    def test_identical_failure_rows_are_consistent_repetitions(self) -> None:
        row = result(failures=1)
        self.make_project([row, row, row])
        quality = self.project(self.audit())["quality"]
        self.assertEqual(quality["repeated_pair_rows"], 3)
        self.assertEqual(quality["repeated_pair_extra_rows"], 2)
        self.assertEqual(quality["exact_duplicate_extra_rows"], 2)
        self.assertEqual(quality["divergent_job_class_pairs"], 0)
        self.assertEqual(quality["consistent_failure_pairs"], 1)
        self.assertEqual(quality["conflicting_label_pairs"], 0)

    def test_textually_distinct_duration_values_are_not_exact_duplicates(self) -> None:
        self.make_project([result(duration="0.60"), result(duration="0.600")])
        quality = self.project(self.audit())["quality"]
        self.assertEqual(quality["repeated_job_class_pairs"], 1)
        self.assertEqual(quality["repeated_pair_rows"], 2)
        self.assertEqual(quality["exact_duplicate_extra_rows"], 0)
        self.assertEqual(quality["divergent_job_class_pairs"], 1)
        self.assertEqual(quality["consistent_nonfailure_pairs"], 1)
        self.assertEqual(quality["consistent_failure_pairs"], 0)
        self.assertEqual(quality["conflicting_label_pairs"], 0)

    def test_failures_and_errors_have_the_same_failure_label(self) -> None:
        self.make_project([result(failures=1), result(errors=1)])
        quality = self.project(self.audit())["quality"]
        self.assertEqual(quality["exact_duplicate_extra_rows"], 0)
        self.assertEqual(quality["divergent_job_class_pairs"], 1)
        self.assertEqual(quality["consistent_failure_pairs"], 1)
        self.assertEqual(quality["conflicting_label_pairs"], 0)

    def test_interleaved_jobs_keep_class_and_position_groups_separate(self) -> None:
        self.make_project([
            result(10, "example.A", 0),
            result(20, "example.A", 0),
            result(10, "example.B", 1),
            result(20, "example.B", 1, failures=1),
        ])
        project = self.project(self.audit())
        self.assertEqual(project["raw"]["jobs"], 2)
        self.assertEqual(project["raw"]["tests"], 2)
        self.assertEqual(project["raw"]["failed_jobs"], 1)
        quality = project["quality"]
        self.assertEqual(quality["distinct_job_class_pairs"], 4)
        self.assertEqual(quality["repeated_job_class_pairs"], 0)
        self.assertEqual(quality["repeated_job_position_pairs"], 0)
        self.assertEqual(quality["position_collision_pairs"], 0)
        # These categories describe repeated pairs, not ordinary unique pairs.
        self.assertEqual(quality["consistent_nonfailure_pairs"], 0)
        self.assertEqual(quality["consistent_failure_pairs"], 0)

    def test_different_classes_at_same_job_position_are_collisions(self) -> None:
        self.make_project([
            result(10, "example.A", 0),
            result(10, "example.B", 0),
            result(20, "example.C", 0),
        ])
        quality = self.project(self.audit())["quality"]
        self.assertEqual(quality["distinct_job_class_pairs"], 3)
        self.assertEqual(quality["repeated_job_class_pairs"], 0)
        self.assertEqual(quality["repeated_job_position_pairs"], 1)
        self.assertEqual(quality["position_collision_pairs"], 1)

    def test_invalid_rows_do_not_create_jobs_repetitions_or_collisions(self) -> None:
        good = result()
        invalid = [
            result(duration="nan"),
            result(duration=-1),
            result(20, "example.Other", 0, count=1, failures=1, errors=1),
            result(30, "", 0),
            result("", "example.Other", 0),
            result(40, "example.Other", -1),
            [*good, "unexpected"],
            good[:-1],
        ]
        self.make_project([good, *invalid])
        project = self.project(self.audit())
        raw = project["raw"]
        self.assertEqual(raw["rows"], 1 + len(invalid))
        self.assertEqual(raw["valid_rows"], 1)
        self.assertEqual(raw["invalid_rows"], len(invalid))
        self.assertEqual(raw["jobs"], 1)
        self.assertEqual(raw["tests"], 1)
        self.assertEqual(raw["failed_jobs"], 0)
        self.assertEqual(sum(raw["invalid_reasons"].values()), len(invalid))
        quality = project["quality"]
        self.assertEqual(quality["distinct_job_class_pairs"], 1)
        self.assertEqual(quality["repeated_job_class_pairs"], 0)
        self.assertEqual(quality["exact_duplicate_extra_rows"], 0)
        self.assertEqual(quality["repeated_job_position_pairs"], 0)

    def test_atypical_and_unqualified_names_are_counted_without_exclusion(self) -> None:
        self.make_project([
            result(10, "//module/path:Test", 0),
            result(10, "proxy", 1),
            result(10, "example.QualifiedTest", 2),
        ])
        project = self.project(self.audit())
        self.assertEqual(project["raw"]["valid_rows"], 3)
        self.assertEqual(project["raw"]["tests"], 3)
        self.assertEqual(project["quality"]["atypical_name_rows"], 1)
        self.assertEqual(project["quality"]["unqualified_name_rows"], 1)

    def test_missing_required_header_and_unknown_project_raise(self) -> None:
        path = self.make_project([result()])
        with self.assertRaises(ValueError):
            self.audit(projects=["unknown@project"])
        write_csv(path, [field for field in RAW_HEADER if field != "errors"], [])
        with self.assertRaises(ValueError):
            self.audit()

    def test_audit_never_changes_the_raw_source(self) -> None:
        row = result()
        path = self.make_project([row, row, result(failures=1)])
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        self.audit()
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)

    def test_partial_selection_and_report_roundtrip(self) -> None:
        self.make_project([result(), result()])
        self.make_project([result(20, "other.Test")], project="other@library")
        report = self.audit(projects=[PROJECT])
        project = self.project(report)
        self.assertFalse(project["metadata"]["available"])
        output = self.directory / "reports"
        write_reports(report, output)
        self.assertEqual(json.loads((output / "audit.json").read_text(encoding="utf-8")), report)
        markdown = (output / "audit.md").read_text(encoding="utf-8")
        self.assertIn(PROJECT, markdown)
        self.assertNotIn("other@library", markdown)

    def test_partition_count_does_not_change_audit_counts(self) -> None:
        self.make_project([
            result(10, "example.A", 0),
            result(20, "example.B", 0),
            result(10, "example.A", 1, failures=1),
            result(30, "example.C", 0, duration="0.600"),
            result(20, "example.B", 0),
            result(10, "example.D", 0),
            result(30, "example.C", 0, duration="0.60"),
        ])
        first = self.project(self.audit(partitions=1))
        second = self.project(self.audit(partitions=7))
        self.assertEqual(first["raw"], second["raw"])
        self.assertEqual(first["quality"], second["quality"])
        for quality in (first["quality"], second["quality"]):
            self.assertEqual(quality["repeated_job_class_pairs"],
                             quality["consistent_nonfailure_pairs"]
                             + quality["consistent_failure_pairs"]
                             + quality["conflicting_label_pairs"])

    def test_header_only_csv_has_zero_counts_undefined_rates_and_serializable_report(self) -> None:
        self.make_project([])
        report = self.audit()
        project = self.project(report)
        for field in ("rows", "valid_rows", "invalid_rows", "jobs", "tests", "failed_jobs"):
            with self.subTest(field=field):
                self.assertEqual(project["raw"][field], 0)
        quality = project["quality"]
        for field in (
            "distinct_job_class_pairs", "repeated_job_class_pairs", "repeated_pair_rows",
            "exact_duplicate_extra_rows", "conflicting_label_pairs", "position_collision_pairs",
        ):
            with self.subTest(field=field):
                self.assertEqual(quality[field], 0)
        self.assertIsNone(quality["repeated_pair_rate"])
        for field in ("build_coverage", "failed_job_build_coverage", "nonfailed_job_build_coverage"):
            self.assertIsNone(project["metadata"][field])
        output = self.directory / "empty-reports"
        write_reports(report, output)
        self.assertEqual(json.loads((output / "audit.json").read_text(encoding="utf-8")), report)
        # JSON disallows NaN/Infinity when strict serialization is requested.
        json.dumps(report, allow_nan=False)

    def test_metadata_coverage_is_separate_by_label_and_excludes_conflicting_jobs(self) -> None:
        self.make_project([
            result(10, failures=1), result(20, failures=1), result(30), result(40),
            result(50, errors=1),
        ])
        path = self.directory / "metadata.sqlite"
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "CREATE TABLE jobs(project TEXT,job_id TEXT,build_id TEXT,"
                "started_at TEXT,finished_at TEXT,conflict INTEGER)"
            )
            connection.execute(
                "CREATE TABLE job_commits(project TEXT,job_id TEXT,commit_sha TEXT,source TEXT)"
            )
            connection.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?)", [
                (PROJECT, "10", "100", "2016-01-01T10:00:00+00:00", "2016-01-01T10:05:00+00:00", 0),
                (PROJECT, "20", None, None, None, 0),
                (PROJECT, "30", "200", "2016-01-01T11:00:00+00:00", None, 0),
                (PROJECT, "40", None, None, None, 0),
                (PROJECT, "50", "500", "2016-01-01T12:00:00+00:00", "2016-01-01T12:05:00+00:00", 1),
                (PROJECT, "999", "900", None, None, 0),  # Not observed in the selected raw CSV.
                ("other@repo", "10", "999", None, None, 0),
            ])
            connection.executemany("INSERT INTO job_commits VALUES (?,?,?,?)", [
                (PROJECT, "10", "sha-a", "fixture"),
                (PROJECT, "10", "sha-b", "fixture"),
                (PROJECT, "40", "sha-c", "fixture"),  # Commit coverage does not require a build.
                (PROJECT, "50", "sha-d", "fixture"),  # Conflicted metadata is excluded.
                (PROJECT, "999", "sha-e", "fixture"),
                ("other@repo", "10", "sha-f", "fixture"),
            ])
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        report = audit_dataset(self.root, metadata_database=path, work_dir=self.work, partitions=4)
        project = self.project(report)
        metadata = project["metadata"]
        self.assertTrue(metadata["available"])
        self.assertEqual(metadata["jobs_with_build"], 2)
        self.assertEqual(metadata["failed_jobs_with_build"], 1)
        self.assertEqual(metadata["nonfailed_jobs_with_build"], 1)
        self.assertAlmostEqual(metadata["build_coverage"], 2 / 5)
        self.assertAlmostEqual(metadata["failed_job_build_coverage"], 1 / 3)
        self.assertAlmostEqual(metadata["nonfailed_job_build_coverage"], 1 / 2)
        self.assertEqual(metadata["jobs_with_commits"], 2)
        self.assertEqual(metadata["conflicts"], 1)
        self.assertEqual(metadata["jobs_with_start"], 2)
        self.assertEqual(metadata["jobs_with_finish"], 1)
        self.assertEqual(metadata["temporal_ready_jobs"], 1)
        self.assertEqual(metadata["builds"], 2)
        self.assertEqual(metadata["builds_with_observed_test_failure"], 1)
        self.assertEqual(project["raw"]["failed_jobs"], 3)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)

    def test_missing_metadata_database_is_not_created(self) -> None:
        self.make_project([result()])
        missing = self.directory / "missing.sqlite"
        with self.assertRaises(ValueError):
            audit_dataset(self.root, metadata_database=missing, work_dir=self.work, partitions=4)
        self.assertFalse(missing.exists())

    def test_work_directory_inside_source_dataset_is_refused(self) -> None:
        path = self.make_project([result()])
        before = path.read_bytes()
        unsafe_work = self.root / "audit-work"
        with self.assertRaises(ValueError):
            audit_dataset(self.root, work_dir=unsafe_work, partitions=4)
        self.assertFalse(unsafe_work.exists())
        self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
