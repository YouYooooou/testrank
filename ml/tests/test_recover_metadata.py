"""Synthetic metadata joins, including cases that could leak future CI results."""

from __future__ import annotations

import csv
from contextlib import closing
import gzip
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.recover_metadata import recover_metadata


PROJECT = "example@demo"
RAW_HEADER = [
    "travisJobId", "testName", "index", "duration", "count", "failures", "errors", "skipped"
]
BASELINE_HEADER = ["travisBuildNumber", "travisBuildId", *RAW_HEADER]
METADATA_HEADER = [
    "tr_job_id", "tr_build_id", "gh_project_name", "git_commit", "tr_started_at",
    "tr_finished_at", "tr_status", "tr_duration", "gh_committed_at",
]
SHA_A = "a" * 40
SHA_B = "b" * 40
SHA_C = "c" * 40


def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    opener = gzip.open if path.suffix == ".gz" else Path.open
    # Both open functions accept a Path as their first argument.
    mode = "wt" if path.suffix == ".gz" else "w"
    with opener(path, mode, encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


def raw_row(job: int, *, failed: bool = False, duration: object = 1) -> list[object]:
    return [job, "example.Test", 0, duration, 1, int(failed), 0, 0]


def metadata_row(
    job: int,
    build: int,
    *,
    project: str = "example/demo",
    commit: str = SHA_A,
    start: str = "2016-01-01T10:00:00Z",
    finish: str = "2016-01-01T10:05:00Z",
    status: str = "passed",
    duration: object = 300,
    committed: str = "2016-01-01T09:00:00Z",
) -> list[object]:
    return [job, build, project, commit, start, finish, status, duration, committed]


class RecoverMetadataTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name)
        self.root = self.directory / "MSR2"
        self.root.mkdir()
        self.database = self.directory / "metadata.sqlite"

    def make_project(self, rows: list[list[object]], project: str = PROJECT) -> None:
        write_csv(self.root / project / f"{project}.csv", RAW_HEADER, rows)

    def recover(self, rows: list[list[object]], *, compressed: bool = False) -> dict:
        metadata = self.directory / ("travistorrent.csv.gz" if compressed else "travistorrent.csv")
        write_csv(metadata, METADATA_HEADER, rows)
        return recover_metadata(self.root, metadata, self.database)

    def jobs(self) -> dict[str, dict]:
        with closing(sqlite3.connect(self.database)) as connection:
            connection.row_factory = sqlite3.Row
            return {
                str(row["job_id"]): dict(row)
                for row in connection.execute("SELECT * FROM jobs ORDER BY project, job_id")
            }

    def project_report(self, report: dict, project: str = PROJECT) -> dict:
        return next(item for item in report["projects"] if item["project"] == project)

    def test_plaintext_join_recovers_passed_and_failed_jobs_and_shared_build(self) -> None:
        rows = [raw_row(10, failed=True), raw_row(20), raw_row(30), raw_row(40)]
        self.make_project(rows)
        write_csv(
            self.root / PROJECT / "baseline" / "demo@untreated.csv",
            BASELINE_HEADER,
            [[1, 100, *rows[0]]],
        )
        report = self.recover([
            metadata_row(10, 100, status="failed"),
            metadata_row(20, 200),
            metadata_row(30, 200),
            metadata_row(999, 999),  # Metadata outside the raw dataset is ignored.
        ])
        expected = {
            "raw_jobs": 4,
            "baseline_jobs_mapped": 1,
            "metadata_jobs_mapped": 3,
            "jobs_with_build": 3,
            "jobs_with_start": 3,
            "jobs_with_finish": 3,
            "temporal_ready_jobs": 3,
            "conflicts": 0,
        }
        project = self.project_report(report)
        for field, value in expected.items():
            with self.subTest(field=field):
                self.assertEqual(project[field], value)
                self.assertEqual(report["totals"][field], value)
        jobs = self.jobs()
        self.assertEqual(set(jobs), {"10", "20", "30", "40"})
        self.assertEqual(str(jobs["10"]["build_id"]), "100")
        self.assertEqual(str(jobs["10"]["build_number"]), "1")
        self.assertEqual(jobs["10"]["status"], "failed")
        self.assertEqual(jobs["20"]["status"], "passed")
        self.assertEqual(jobs["20"]["build_id"], jobs["30"]["build_id"])
        self.assertEqual(jobs["20"]["commit_sha"], SHA_A)
        self.assertEqual(jobs["40"]["project"], PROJECT)
        for field in ("build_id", "started_at", "finished_at", "commit_sha"):
            self.assertIsNone(jobs["40"][field])

    def test_gzip_metadata_join_and_consistent_duplicates_are_idempotent(self) -> None:
        self.make_project([raw_row(10), raw_row(10)])
        row = metadata_row(10, 100)
        report = self.recover([row, row], compressed=True)
        project = self.project_report(report)
        self.assertEqual(project["raw_jobs"], 1)
        self.assertEqual(project["metadata_jobs_mapped"], 1)
        self.assertEqual(project["temporal_ready_jobs"], 1)
        self.assertEqual(project["conflicts"], 0)
        self.assertEqual(len(self.jobs()), 1)

    def test_inventory_keeps_jobs_with_invalid_raw_result_values(self) -> None:
        self.make_project([raw_row(10, duration="invalid"), raw_row(20, duration=-1)])
        report = self.recover([metadata_row(10, 100), metadata_row(20, 200)])
        self.assertEqual(self.project_report(report)["raw_jobs"], 2)
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 2)

    def test_duration_and_commit_date_cannot_invent_missing_ci_finish(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([metadata_row(10, 100, finish="", duration=300)])
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 0)
        job = self.jobs()["10"]
        self.assertIsNotNone(job["started_at"])
        self.assertIsNone(job["finished_at"])

    def test_missing_ci_start_cannot_be_replaced_by_commit_date(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([metadata_row(10, 100, start="")])
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 0)
        self.assertIsNone(self.jobs()["10"]["started_at"])

    def test_calendar_date_cannot_invent_midnight_ci_start(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([metadata_row(10, 100, start="2016-01-01")])
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 0)
        self.assertIsNone(self.jobs()["10"]["started_at"])
        self.assertEqual(self.jobs()["10"]["conflict"], 1)

    def test_many_to_many_commit_links_are_retained_with_both_root_headers(self) -> None:
        self.make_project([raw_row(10)])
        for header in ("git_commit_id", "sha"):
            with self.subTest(header=header):
                self.database = self.directory / f"{header}.sqlite"
                write_csv(
                    self.root / "tr_all_built_commits.csv",
                    ["tr_job_id", header],
                    [[10, SHA_A], [10, SHA_B], [10, SHA_A], [999, SHA_C]],
                )
                self.recover([metadata_row(10, 100, commit=SHA_C)])
                with closing(sqlite3.connect(self.database)) as connection:
                    links = connection.execute(
                        "SELECT project, job_id, commit_sha FROM job_commits"
                    ).fetchall()
                self.assertEqual({(project, str(job), sha) for project, job, sha in links}, {
                    (PROJECT, "10", SHA_A), (PROJECT, "10", SHA_B), (PROJECT, "10", SHA_C)
                })
                self.assertEqual(self.jobs()["10"]["commit_sha"], SHA_C)

    def test_wrong_project_is_not_joined_and_is_quarantined(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([metadata_row(10, 100, project="other/demo")])
        project = self.project_report(report)
        self.assertEqual(project["metadata_jobs_mapped"], 0)
        self.assertEqual(project["temporal_ready_jobs"], 0)
        self.assertEqual(project["conflicts"], 1)
        job = self.jobs()["10"]
        self.assertEqual(job["conflict"], 1)
        self.assertIsNone(job["build_id"])
        self.assertIsNone(job["started_at"])

    def test_baseline_build_conflict_preserves_baseline_and_quarantines_job(self) -> None:
        row = raw_row(10)
        self.make_project([row])
        write_csv(
            self.root / PROJECT / "baseline" / "demo@untreated.csv",
            BASELINE_HEADER,
            [[1, 100, *row]],
        )
        report = self.recover([metadata_row(10, 999)])
        self.assertEqual(str(self.jobs()["10"]["build_id"]), "100")
        self.assertEqual(self.jobs()["10"]["conflict"], 1)
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 0)

    def test_conflicting_duplicate_metadata_never_becomes_temporally_ready(self) -> None:
        variants = {
            "build": metadata_row(10, 999),
            "commit": metadata_row(10, 100, commit=SHA_B),
            "start": metadata_row(10, 100, start="2016-01-01T10:01:00Z"),
            "finish": metadata_row(10, 100, finish="2016-01-01T10:06:00Z"),
            "status": metadata_row(10, 100, status="failed"),
        }
        self.make_project([raw_row(10)])
        for field, other in variants.items():
            with self.subTest(field=field):
                self.database = self.directory / f"conflict-{field}.sqlite"
                report = self.recover([metadata_row(10, 100), other])
                project = self.project_report(report)
                self.assertEqual(project["conflicts"], 1)
                self.assertEqual(project["temporal_ready_jobs"], 0)
                self.assertEqual(self.jobs()["10"]["conflict"], 1)

    def test_malformed_reversed_and_timezone_aware_times(self) -> None:
        self.make_project([raw_row(job) for job in (10, 20, 30, 40)])
        report = self.recover([
            metadata_row(10, 100, start="not-a-date"),
            metadata_row(20, 200, finish="not-a-date"),
            metadata_row(30, 300, start="2016-01-01T10:06:00Z"),
            # UTC comparison gives 10:00 <= 10:05, despite local hour strings.
            metadata_row(40, 400, start="2016-01-01T11:00:00+01:00"),
        ])
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 1)

    def test_minimal_metadata_schema_maps_build_without_claiming_ci_dates(self) -> None:
        self.make_project([raw_row(10)])
        path = self.directory / "minimal.csv"
        write_csv(path, ["tr_job_id", "tr_build_id", "gh_project_name"], [[10, 100, "example/demo"]])
        report = recover_metadata(self.root, path, self.database)
        self.assertEqual(self.project_report(report)["jobs_with_build"], 1)
        self.assertEqual(self.project_report(report)["temporal_ready_jobs"], 0)
        job = self.jobs()["10"]
        self.assertIsNone(job["started_at"])
        self.assertIsNone(job["finished_at"])

    def test_project_totals_sum_separate_repositories(self) -> None:
        self.make_project([raw_row(10)])
        self.make_project([raw_row(20)], project="other@demo")
        report = self.recover([
            metadata_row(10, 100), metadata_row(20, 200, project="other/demo")
        ])
        self.assertEqual(len(report["projects"]), 2)
        for field in (
            "raw_jobs", "baseline_jobs_mapped", "metadata_jobs_mapped", "jobs_with_build",
            "jobs_with_start", "jobs_with_finish", "temporal_ready_jobs", "conflicts",
        ):
            with self.subTest(field=field):
                self.assertEqual(report["totals"][field], sum(p[field] for p in report["projects"]))
        self.assertEqual(report["totals"]["temporal_ready_jobs"], 2)

    def test_archive_header_aliases_preserve_original_and_all_built_commits(self) -> None:
        self.make_project([raw_row(10)])
        path = self.directory / "archive.csv.gz"
        write_csv(path, [
            "tr_job_id", "tr_build_id", "gh_project_name", "gh_build_started_at",
            "tr_original_commit", "git_trigger_commit", "git_all_built_commits",
            "tr_status", "tr_duration",
        ], [[
            10, 100, "example/demo", "2016-01-01 10:00:00 UTC",
            SHA_C, SHA_A, f"{SHA_A}#{SHA_B}", "passed", 300,
        ]])
        report = recover_metadata(self.root, path, self.database)
        project = self.project_report(report)
        self.assertEqual(project["jobs_with_start"], 1)
        self.assertEqual(project["jobs_with_finish"], 0)
        self.assertEqual(project["temporal_ready_jobs"], 0)
        self.assertEqual(self.jobs()["10"]["commit_sha"], SHA_C)
        self.assertEqual(self.jobs()["10"]["started_at"], "2016-01-01T10:00:00+00:00")
        self.assertIsNone(self.jobs()["10"]["finished_at"])
        with closing(sqlite3.connect(self.database)) as connection:
            commits = {row[0] for row in connection.execute("SELECT DISTINCT commit_sha FROM job_commits")}
        self.assertEqual(commits, {SHA_A, SHA_B, SHA_C})

    def test_complementary_duplicate_rows_fill_blanks_without_conflict(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([
            metadata_row(10, 100, commit="", finish="", status=""),
            metadata_row(10, 100, start=""),
        ])
        project = self.project_report(report)
        self.assertEqual(project["metadata_jobs_mapped"], 1)
        self.assertEqual(project["conflicts"], 0)
        self.assertEqual(project["temporal_ready_jobs"], 1)
        job = self.jobs()["10"]
        self.assertEqual(job["commit_sha"], SHA_A)
        self.assertEqual(job["status"], "passed")
        self.assertIsNotNone(job["started_at"])
        self.assertIsNotNone(job["finished_at"])

    def test_conflicting_baseline_builds_remain_quarantined_after_metadata(self) -> None:
        row = raw_row(10)
        self.make_project([row])
        write_csv(
            self.root / PROJECT / "baseline" / "demo@untreated.csv", BASELINE_HEADER,
            [[1, 100, *row], [2, 200, *row]],
        )
        report = self.recover([metadata_row(10, 100)])
        project = self.project_report(report)
        self.assertEqual(project["conflicts"], 1)
        self.assertEqual(project["temporal_ready_jobs"], 0)
        self.assertEqual(project["jobs_with_build"], 0)
        self.assertEqual(self.jobs()["10"]["conflict"], 1)

    def test_missing_required_metadata_column_preserves_existing_database(self) -> None:
        self.make_project([raw_row(10)])
        self.recover([metadata_row(10, 100)])
        before = self.database.read_bytes()
        path = self.directory / "missing-project.csv"
        write_csv(path, ["tr_job_id", "tr_build_id"], [[10, 999]])
        with self.assertRaises(ValueError):
            recover_metadata(self.root, path, self.database)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(str(self.jobs()["10"]["build_id"]), "100")

    def test_equivalent_duplicate_timestamps_with_offsets_do_not_conflict(self) -> None:
        self.make_project([raw_row(10)])
        report = self.recover([
            metadata_row(10, 100),
            metadata_row(10, 100, start="2016-01-01T11:00:00+01:00",
                         finish="2016-01-01T11:05:00+01:00"),
        ])
        project = self.project_report(report)
        self.assertEqual(project["conflicts"], 0)
        self.assertEqual(project["temporal_ready_jobs"], 1)

    def test_contradictory_build_status_quarantines_all_its_jobs(self) -> None:
        self.make_project([raw_row(10), raw_row(20)])
        report = self.recover([
            metadata_row(10, 100, status="passed"), metadata_row(20, 100, status="failed")
        ])
        project = self.project_report(report)
        self.assertEqual(project["conflicts"], 2)
        self.assertEqual(project["temporal_ready_jobs"], 0)
        self.assertEqual({row["conflict"] for row in self.jobs().values()}, {1})

    def test_recovery_rerun_replaces_old_rows_and_refreshes_inventory(self) -> None:
        self.make_project([raw_row(10)])
        self.recover([metadata_row(10, 100)])
        self.make_project([raw_row(200), raw_row(300)])
        report = self.recover([metadata_row(200, 2000)])
        self.assertEqual(set(self.jobs()), {"200", "300"})
        self.assertEqual(self.project_report(report)["raw_jobs"], 2)
        self.assertEqual(self.project_report(report)["metadata_jobs_mapped"], 1)
        with closing(sqlite3.connect(self.database)) as connection:
            commits = {str(row[0]) for row in connection.execute("SELECT DISTINCT job_id FROM job_commits")}
        self.assertEqual(commits, {"200"})

    def test_multiple_sources_recover_disjoint_jobs_with_consistent_build_facts(self) -> None:
        self.make_project([raw_row(10), raw_row(20)])
        first = self.directory / "first.csv"
        second = self.directory / "second.csv.gz"
        write_csv(first, METADATA_HEADER, [metadata_row(10, 100)])
        write_csv(second, METADATA_HEADER, [metadata_row(20, 100)])
        report = recover_metadata(self.root, [first, second], self.database)
        project = self.project_report(report)
        self.assertEqual(project["metadata_jobs_mapped"], 2)
        self.assertEqual(project["jobs_with_build"], 2)
        self.assertEqual(project["temporal_ready_jobs"], 2)
        self.assertEqual(project["conflicts"], 0)
        self.assertEqual(self.jobs()["10"]["build_id"], self.jobs()["20"]["build_id"])
        self.assertEqual(len(report["source"]["metadata_sources"]), 2)

    def test_overlapping_consistent_sources_do_not_duplicate_jobs_or_commit_links(self) -> None:
        self.make_project([raw_row(10)])
        sources = [self.directory / "first.csv", self.directory / "second.csv"]
        for path in sources:
            write_csv(path, METADATA_HEADER, [metadata_row(10, 100)])
        report = recover_metadata(self.root, sources, self.database)
        project = self.project_report(report)
        self.assertEqual(project["metadata_jobs_mapped"], 1)
        self.assertEqual(project["temporal_ready_jobs"], 1)
        self.assertEqual(project["conflicts"], 0)
        self.assertEqual(len(self.jobs()), 1)
        with closing(sqlite3.connect(self.database)) as connection:
            commits = connection.execute(
                "SELECT DISTINCT project,job_id,commit_sha FROM job_commits"
            ).fetchall()
        self.assertEqual([(project, str(job), sha) for project, job, sha in commits], [
            (PROJECT, "10", SHA_A)
        ])

    def test_contradictory_sources_quarantine_the_overlapping_job(self) -> None:
        self.make_project([raw_row(10)])
        first = self.directory / "first.csv"
        second = self.directory / "second.csv"
        write_csv(first, METADATA_HEADER, [metadata_row(10, 100)])
        write_csv(second, METADATA_HEADER, [metadata_row(10, 999)])
        report = recover_metadata(self.root, [first, second], self.database)
        project = self.project_report(report)
        self.assertEqual(project["conflicts"], 1)
        self.assertEqual(project["temporal_ready_jobs"], 0)
        self.assertEqual(self.jobs()["10"]["conflict"], 1)
        self.assertEqual(str(self.jobs()["10"]["build_id"]), "100")

    def test_missing_second_source_preserves_the_existing_database(self) -> None:
        self.make_project([raw_row(10)])
        self.recover([metadata_row(10, 100)])
        before = self.database.read_bytes()
        first = self.directory / "first.csv"
        write_csv(first, METADATA_HEADER, [metadata_row(10, 999)])
        missing = self.directory / "missing.csv.gz"
        with self.assertRaises(FileNotFoundError):
            recover_metadata(self.root, [first, missing], self.database)
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(str(self.jobs()["10"]["build_id"]), "100")


if __name__ == "__main__":
    unittest.main()
