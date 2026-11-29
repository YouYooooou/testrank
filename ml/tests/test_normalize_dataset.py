"""Normalization preserves observations and attaches uncertainty without choosing winners."""

from __future__ import annotations

from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.normalize_dataset import normalize_dataset, write_reports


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
    job: object = 10, test: str = "example.Test", index: object = 0,
    *, duration: object = "0.60", count: object = 1, failures: object = 0,
    errors: object = 0, skipped: object = 0,
) -> list[object]:
    return [job, test, index, duration, count, failures, errors, skipped]


class NormalizeDatasetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "MSR2"
        self.root.mkdir()
        self.database = self.directory / "normalized.sqlite"

    def make_project(self, rows: list[list[object]]) -> Path:
        path = self.root / PROJECT / f"{PROJECT}.csv"
        write_csv(path, RAW_HEADER, rows)
        return path

    def normalize(self, metadata: Path | None = None) -> dict:
        return normalize_dataset(
            self.root, self.database, projects=[PROJECT], metadata_database=metadata
        )

    def query(self, sql: str, arguments: tuple = ()) -> list[dict]:
        with closing(sqlite3.connect(self.database)) as connection:
            connection.row_factory = sqlite3.Row
            return [dict(row) for row in connection.execute(sql, arguments)]

    def flags(self) -> dict[int, set[str]]:
        grouped: dict[int, set[str]] = {}
        for row in self.query("SELECT execution_id,code FROM execution_flags"):
            grouped.setdefault(row["execution_id"], set()).add(row["code"])
        return grouped

    def metadata(self, *, conflict: int = 0, with_issues: bool = False) -> Path:
        path = self.directory / "ci.sqlite"
        with closing(sqlite3.connect(path)) as connection, connection:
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
            connection.executemany("INSERT INTO jobs VALUES (?,?,?,?,?,?,?,?,?,?)", [
                (PROJECT, "10", "100", "7", "2016-01-01T10:00:00+00:00", None,
                 "failed", "original-sha", "fixture", conflict),
                (PROJECT, "999", "900", "8", None, None, "passed", "other-sha", "fixture", 0),
            ])
            connection.executemany("INSERT INTO job_commits VALUES (?,?,?,?)", [
                (PROJECT, "10", "first-sha", "fixture-a"),
                (PROJECT, "10", "second-sha", "fixture-b"),
                (PROJECT, "999", "other-sha", "fixture-a"),
            ])
            if with_issues:
                connection.execute("CREATE TABLE job_issues(project TEXT,job_id TEXT,reason TEXT)")
                connection.execute("INSERT INTO job_issues VALUES (?,?,?)", (PROJECT, "10", "conflicting_build_id"))
        return path

    def test_pass_fail_fail_preserves_all_observations_and_flags_every_group_member(self) -> None:
        passed = result(index=0)
        failed = result(index=1, failures=1)
        self.make_project([passed, failed, failed])
        report = self.normalize()
        self.assertEqual(report["totals"]["rows"], 3)
        self.assertEqual(report["totals"]["valid_rows"], 3)
        self.assertEqual(report["totals"]["rejected_rows"], 0)
        self.assertEqual(report["totals"]["failed_observations"], 2)
        executions = self.query("SELECT * FROM test_executions ORDER BY record_number")
        self.assertEqual(len(executions), 3)
        self.assertEqual([row["failed_observed"] for row in executions], [0, 1, 1])
        flags = self.flags()
        for row in executions:
            self.assertIn("repeated_class", flags[row["execution_id"]])
            self.assertIn("opposing_observed_labels", flags[row["execution_id"]])
        self.assertNotIn("exact_text_copy", flags[executions[0]["execution_id"]])
        for row in executions[1:]:
            self.assertIn("exact_text_copy", flags[row["execution_id"]])
            self.assertIn("position_repeated", flags[row["execution_id"]])
        self.assertEqual(report["totals"]["flags"]["exact_text_copy"], 2)

    def test_numeric_conversion_does_not_erase_distinct_csv_text(self) -> None:
        self.make_project([result(duration="0.60"), result(duration="0.600")])
        self.normalize()
        executions = self.query("SELECT * FROM test_executions ORDER BY record_number")
        self.assertEqual([row["duration_seconds"] for row in executions], [0.6, 0.6])
        self.assertNotEqual(executions[0]["raw_signature"], executions[1]["raw_signature"])
        raw_durations = [dict(json.loads(row["raw_values_json"]))["duration"] for row in executions]
        self.assertEqual(raw_durations, ["0.60", "0.600"])
        self.assertFalse(any("exact_text_copy" in flags for flags in self.flags().values()))

    def test_multiline_csv_keeps_record_number_and_physical_line_end(self) -> None:
        self.make_project([result(test="example.\nMultilineTest"), result(20, "proxy")])
        self.normalize()
        executions = self.query("SELECT * FROM test_executions ORDER BY record_number")
        self.assertEqual([row["record_number"] for row in executions], [1, 2])
        self.assertEqual([row["source_line_end"] for row in executions], [3, 4])
        self.assertEqual(executions[0]["test_name"], "example.\nMultilineTest")
        flags = self.flags()
        self.assertIn("name_atypical", flags[executions[0]["execution_id"]])
        self.assertIn("name_unqualified", flags[executions[1]["execution_id"]])

    def test_no_non_skipped_methods_are_not_reported_as_passed(self) -> None:
        self.make_project([
            result(10, count=0, duration=0), result(20, count=3, skipped=3),
            result(30), result(40, errors=1),
        ])
        self.normalize()
        executions = self.query("SELECT * FROM test_executions ORDER BY record_number")
        self.assertEqual([row["reported_non_skipped_count"] for row in executions], [0, 0, 1, 1])
        self.assertEqual([row["observation_status"] for row in executions], [
            "no_non_skipped_methods_reported", "no_non_skipped_methods_reported",
            "no_failure_observed", "failure_observed",
        ])
        flags = self.flags()
        self.assertIn("duration_zero", flags[executions[0]["execution_id"]])
        self.assertIn("no_methods_reported", flags[executions[0]["execution_id"]])
        self.assertIn("all_methods_skipped", flags[executions[1]["execution_id"]])

    def test_rejected_rows_retain_reversible_raw_fields_including_extra_columns(self) -> None:
        good = result()
        self.make_project([
            good, [*good, "extra", "another"], good[:-1], result(20, duration=-1),
            result(30, count=1, failures=1, errors=1),
        ])
        report = self.normalize()
        self.assertEqual(report["totals"]["rows"], 5)
        self.assertEqual(report["totals"]["valid_rows"], 1)
        self.assertEqual(report["totals"]["rejected_rows"], 4)
        rejected = self.query("SELECT * FROM rejected_rows ORDER BY record_number")
        self.assertEqual([row["record_number"] for row in rejected], [2, 3, 4, 5])
        extra = dict(json.loads(rejected[0]["raw_values_json"]))
        self.assertEqual(extra[None], ["extra", "another"])
        self.assertEqual(extra["duration"], "0.60")
        short = dict(json.loads(rejected[1]["raw_values_json"]))
        self.assertIsNone(short["skipped"])
        self.assertEqual(dict(json.loads(rejected[2]["raw_values_json"]))["duration"], "-1")
        self.assertTrue(all(row["reason"] for row in rejected))
        self.assertEqual(len(self.query("SELECT * FROM test_executions")), 1)

    def test_many_to_many_commits_do_not_multiply_execution_context_and_finish_stays_null(self) -> None:
        self.make_project([result(test="example.A"), result(test="example.B", index=1)])
        metadata = self.metadata()
        before = metadata.read_bytes()
        self.normalize(metadata)
        self.assertEqual(len(self.query("SELECT * FROM test_executions")), 2)
        self.assertEqual(len(self.query("SELECT * FROM execution_context")), 2)
        commits = self.query("SELECT job_id,commit_sha FROM job_commits")
        self.assertEqual({(str(row["job_id"]), row["commit_sha"]) for row in commits}, {
            ("10", "first-sha"), ("10", "second-sha")
        })
        job = self.query("SELECT * FROM jobs")[0]
        self.assertEqual(str(job["build_id"]), "100")
        self.assertEqual(str(job["build_number"]), "7")
        self.assertEqual(job["metadata_present"], 1)
        self.assertEqual(job["metadata_conflict"], 0)
        self.assertIsNone(job["build_finished_at"])
        self.assertEqual(job["ci_status"], "failed")
        self.assertEqual(job["original_commit"], "original-sha")
        self.assertEqual(metadata.read_bytes(), before)

    def test_jobs_without_metadata_remain_explicitly_unmapped(self) -> None:
        self.make_project([result(20)])
        self.normalize()
        job = self.query("SELECT * FROM jobs")[0]
        self.assertEqual(job["metadata_present"], 0)
        for field in ("build_id", "build_number", "build_started_at", "build_finished_at", "ci_status", "original_commit"):
            self.assertIsNone(job[field])

    def test_metadata_conflict_and_issue_remain_visible_without_changing_observed_label(self) -> None:
        self.make_project([result()])
        self.normalize(self.metadata(conflict=1, with_issues=True))
        job = self.query("SELECT * FROM jobs")[0]
        self.assertEqual(job["metadata_present"], 1)
        self.assertEqual(job["metadata_conflict"], 1)
        reasons = self.query("SELECT reason FROM job_issues WHERE project=? AND job_id=?", (PROJECT, "10"))
        self.assertIn("conflicting_build_id", {row["reason"] for row in reasons})
        execution = self.query("SELECT failed_observed,observation_status FROM test_executions")[0]
        self.assertEqual(execution["failed_observed"], 0)
        self.assertEqual(execution["observation_status"], "no_failure_observed")

    def test_bad_header_preserves_previously_normalized_database(self) -> None:
        path = self.make_project([result()])
        self.normalize()
        before = self.database.read_bytes()
        write_csv(path, [field for field in RAW_HEADER if field != "errors"], [])
        with self.assertRaises(ValueError):
            self.normalize()
        self.assertEqual(self.database.read_bytes(), before)

    def test_missing_metadata_preserves_previously_normalized_database(self) -> None:
        self.make_project([result()])
        self.normalize()
        before = self.database.read_bytes()
        missing = self.directory / "missing-ci.sqlite"
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.normalize(missing)
        self.assertFalse(missing.exists())
        self.assertEqual(self.database.read_bytes(), before)

    def test_destination_cannot_overwrite_raw_or_metadata_sources(self) -> None:
        path = self.make_project([result()])
        raw_before = path.read_bytes()
        with self.assertRaises(ValueError):
            normalize_dataset(self.root, self.root / "normalized.sqlite", projects=[PROJECT])
        self.assertFalse((self.root / "normalized.sqlite").exists())
        metadata = self.metadata()
        metadata_before = metadata.read_bytes()
        with self.assertRaises(ValueError):
            normalize_dataset(self.root, metadata, projects=[PROJECT], metadata_database=metadata)
        self.assertEqual(metadata.read_bytes(), metadata_before)
        self.assertEqual(path.read_bytes(), raw_before)

    def test_source_digest_and_reports_preserve_original_observations(self) -> None:
        path = self.make_project([result(), result(failures=1)])
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        report = self.normalize()
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
        source = self.query("SELECT * FROM source_files")[0]
        self.assertEqual(source["sha256"], before)
        self.assertEqual(source["bytes"], path.stat().st_size)
        self.assertEqual(json.loads(source["header_json"]), RAW_HEADER)
        output = self.directory / "reports"
        write_reports(report, output)
        self.assertEqual(json.loads((output / "normalization.json").read_text(encoding="utf-8")), report)
        self.assertIn(PROJECT, (output / "normalization.md").read_text(encoding="utf-8"))

    def test_positions_are_grouped_per_job_even_when_rows_are_interleaved(self) -> None:
        self.make_project([
            result(10, "example.A", 0), result(20, "example.A", 0),
            result(10, "example.B", 1), result(20, "example.B", 1),
        ])
        self.normalize()
        flags = self.flags()
        for observed in flags.values():
            self.assertNotIn("position_repeated", observed)
            self.assertNotIn("position_collision", observed)
            self.assertNotIn("repeated_class", observed)
        self.assertEqual(len(self.query("SELECT * FROM jobs")), 2)
        self.assertEqual(len(self.query("SELECT * FROM test_executions")), 4)

    def test_position_collision_flags_all_classes_sharing_a_job_position(self) -> None:
        self.make_project([
            result(10, "example.A", 0), result(10, "example.B", 0),
            result(20, "example.C", 0),
        ])
        self.normalize()
        executions = self.query("SELECT execution_id,job_id FROM test_executions ORDER BY record_number")
        flags = self.flags()
        for row in executions[:2]:
            self.assertIn("position_repeated", flags[row["execution_id"]])
            self.assertIn("position_collision", flags[row["execution_id"]])
        other_flags = flags.get(executions[2]["execution_id"], set())
        self.assertNotIn("position_repeated", other_flags)
        self.assertNotIn("position_collision", other_flags)

    def test_python_integers_outside_sqlite_range_are_rejected_without_losing_text(self) -> None:
        oversized = str(2**63)
        self.make_project([result(count=oversized), result(20, index=oversized), result(30)])
        report = self.normalize()
        self.assertEqual(report["totals"]["rows"], 3)
        self.assertEqual(report["totals"]["valid_rows"], 1)
        self.assertEqual(report["totals"]["rejected_rows"], 2)
        rejected = self.query("SELECT * FROM rejected_rows ORDER BY record_number")
        self.assertEqual([row["reason"] for row in rejected], [
            "integer_out_of_sqlite_range", "integer_out_of_sqlite_range"
        ])
        self.assertEqual(dict(json.loads(rejected[0]["raw_values_json"]))["count"], oversized)
        self.assertEqual(dict(json.loads(rejected[1]["raw_values_json"]))["index"], oversized)
        self.assertEqual(len(self.query("SELECT * FROM test_executions")), 1)

    def test_empty_and_all_invalid_csv_preserve_source_with_zero_valid_observations(self) -> None:
        for name, rows in (("header_only", []), ("all_invalid", [result(duration="invalid")])):
            with self.subTest(fixture=name):
                path = self.make_project(rows)
                report = self.normalize()
                self.assertEqual(report["totals"]["rows"], len(rows))
                self.assertEqual(report["totals"]["valid_rows"], 0)
                self.assertEqual(report["totals"]["rejected_rows"], len(rows))
                self.assertEqual(report["totals"]["jobs"], 0)
                self.assertEqual(report["totals"]["failed_observations"], 0)
                self.assertEqual(self.query("SELECT * FROM test_executions"), [])
                self.assertEqual(self.query("SELECT * FROM jobs"), [])
                sources = self.query("SELECT * FROM source_files")
                self.assertEqual(len(sources), 1)
                self.assertEqual(sources[0]["sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
                self.assertEqual(sources[0]["bytes"], path.stat().st_size)
                self.assertEqual(json.loads(sources[0]["header_json"]), RAW_HEADER)
                json.dumps(report, allow_nan=False)

    def test_multiple_projects_do_not_mix_identical_job_class_or_position_keys(self) -> None:
        first = result()
        failed = result(failures=1)
        self.make_project([first])
        other = "other@library"
        write_csv(self.root / other / f"{other}.csv", RAW_HEADER, [first, failed, failed])
        report = normalize_dataset(self.root, self.database, projects=[PROJECT, other])
        self.assertEqual(report["totals"]["rows"], 4)
        self.assertEqual(report["totals"]["valid_rows"], 4)
        self.assertEqual(report["totals"]["jobs"], 2)
        self.assertEqual({item["project"] for item in report["projects"]}, {PROJECT, other})
        self.assertEqual({row["project"] for row in self.query("SELECT * FROM source_files")}, {PROJECT, other})
        executions = self.query("SELECT * FROM test_executions ORDER BY project,record_number")
        self.assertEqual(len(executions), 4)
        self.assertEqual(len(self.query("SELECT * FROM execution_context")), 4)
        self.assertEqual(len(self.query("SELECT * FROM jobs")), 2)
        flags = self.flags()
        first_execution = next(row for row in executions if row["project"] == PROJECT)
        self.assertFalse(flags.get(first_execution["execution_id"], set()) & {
            "repeated_class", "opposing_observed_labels", "position_repeated", "exact_text_copy"
        })
        for row in executions:
            if row["project"] == other:
                self.assertIn("repeated_class", flags[row["execution_id"]])
                self.assertIn("opposing_observed_labels", flags[row["execution_id"]])
                self.assertIn("position_repeated", flags[row["execution_id"]])

    def test_metadata_sidecar_refuses_import_and_preserves_source_and_previous_output(self) -> None:
        path = self.make_project([result()])
        self.normalize()
        previous = self.database.read_bytes()
        raw_before = path.read_bytes()
        metadata = self.metadata()
        metadata_before = metadata.read_bytes()
        sidecar = metadata.with_name(metadata.name + "-wal")
        sidecar.write_bytes(b"synthetic source sidecar")
        with self.assertRaises(ValueError):
            self.normalize(metadata)
        self.assertEqual(self.database.read_bytes(), previous)
        self.assertEqual(metadata.read_bytes(), metadata_before)
        self.assertEqual(sidecar.read_bytes(), b"synthetic source sidecar")
        self.assertEqual(path.read_bytes(), raw_before)

    def test_empty_destination_sidecar_refuses_replacement_and_preserves_old_bytes(self) -> None:
        path = self.make_project([result()])
        self.normalize()
        previous = self.database.read_bytes()
        raw_before = path.read_bytes()
        sidecar = self.database.with_name(self.database.name + "-journal")
        sidecar.write_bytes(b"")
        with self.assertRaises(ValueError):
            self.normalize()
        self.assertEqual(self.database.read_bytes(), previous)
        self.assertTrue(sidecar.exists())
        self.assertEqual(sidecar.read_bytes(), b"")
        self.assertEqual(path.read_bytes(), raw_before)


if __name__ == "__main__":
    unittest.main()
