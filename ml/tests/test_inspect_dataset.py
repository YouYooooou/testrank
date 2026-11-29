"""Small, synthetic checks for RTPTorrent inspection without the real dataset."""

from __future__ import annotations

import csv
import json
from pathlib import Path
import tempfile
import unittest

from ml.scripts.inspect_dataset import inspect_dataset, write_reports


RAW_HEADER = [
    "travisJobId", "testName", "index", "duration", "count", "failures", "errors", "skipped"
]
BASELINE_HEADER = ["travisBuildNumber", "travisBuildId", *RAW_HEADER]
PROJECT = "example@demo"


def write_csv(path: Path, header: list[str], rows: list[list[object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)


class InspectDatasetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "MSR2"
        self.root.mkdir()

    def make_project(
        self, rows: list[list[object]], project: str = PROJECT
    ) -> Path:
        path = self.root / project / f"{project}.csv"
        write_csv(path, RAW_HEADER, rows)
        return path

    def inspect_project(self) -> dict:
        report = inspect_dataset(self.root)
        self.assertEqual(report["schema_version"], 1)
        self.assertEqual(len(report["projects"]), 1)
        return report["projects"][0]

    def test_labels_job_grouping_and_relationship_coverage(self) -> None:
        # Job 20 precedes job 10 and occurs twice: row order is not chronology.
        rows = [
            [20, "example.SkippedTest", 0, 0, 2, 0, 0, 2],
            [10, "example.FailureTest", 0, 1.25, 3, 1, 0, 0],
            [20, "example.ErrorsTest", 1, 2, 1, 0, 1, 0],
            [30, "example.HealthyTest", 0, 0.5, 1, 0, 0, 0],
            [40, "example.FailureTest", 0, 1.5, 2, 0, 0, 0],
        ]
        self.make_project(rows)
        write_csv(
            self.root / PROJECT / "baseline" / "demo@untreated.csv",
            BASELINE_HEADER,
            [[2, 200, *rows[0]], [1, 100, *rows[1]], [2, 200, *rows[2]], [2, 200, *rows[3]]],
        )
        write_csv(
            self.root / "tr_all_built_commits.csv",
            ["tr_job_id", "git_commit_id"],
            [[10, "sha-a"], [10, "sha-b"], [10, "sha-a"], [20, "sha-a"], [30, "sha-c"], [999, "other"]],
        )
        # This is a repository container, not an additional RTPTorrent project.
        self.make_project([[999, "IgnoreMe", 0, 1, 1, 1, 0, 0]], project="repo")

        project = self.inspect_project()
        self.assertEqual(project["project"], PROJECT)
        raw = project["raw"]
        expected = {
            "rows": 5,
            "valid_rows": 5,
            "invalid_rows": 0,
            "jobs": 4,
            "failed_jobs": 2,
            "tests": 4,
            "failed_test_executions": 2,
            "zero_duration_rows": 1,
        }
        for key, value in expected.items():
            with self.subTest(statistic=key):
                self.assertEqual(raw[key], value)
        self.assertAlmostEqual(raw["failure_rate"], 2 / 5)
        self.assertAlmostEqual(raw["failed_job_rate"], 2 / 4)
        self.assertEqual(raw["methods"], {"count": 9, "failures": 1, "errors": 1, "skipped": 2})
        self.assertEqual(raw["invalid_reasons"], {})
        self.assertEqual(raw["invalid_examples"], [])

        mapping = project["build_mapping"]
        self.assertTrue(mapping["available"])
        self.assertEqual(mapping["jobs_mapped"], 3)
        self.assertEqual(mapping["jobs_unmapped"], 1)
        self.assertEqual(mapping["builds"], 2)
        self.assertEqual(mapping["failed_builds"], 2)
        self.assertEqual(mapping["jobs_with_multiple_builds"], 0)

        commits = project["commits"]
        self.assertEqual(commits["jobs_mapped"], 3)
        self.assertEqual(commits["jobs_unmapped"], 1)
        self.assertEqual(commits["distinct_commits"], 3)
        self.assertEqual(commits["jobs_with_multiple_commits"], 1)

    def test_skipped_only_job_does_not_fail(self) -> None:
        self.make_project([[7, "example.SkippedTest", 0, 0, 2, 0, 0, 2]])
        raw = self.inspect_project()["raw"]
        self.assertEqual(raw["failed_jobs"], 0)
        self.assertEqual(raw["failed_test_executions"], 0)
        self.assertEqual(raw["failure_rate"], 0)

    def test_invalid_numeric_fields_and_missing_identifiers_are_excluded(self) -> None:
        good = [10, "example.GoodTest", 0, 1, 2, 0, 0, 0]
        invalid_rows = []
        for column, value in [
            (3, -1),
            (3, "nan"),
            (3, "inf"),
            (3, "-inf"),
            (4, -1),
            (4, "not-a-number"),
            (4, "1.5"),
            (5, -1),
            (6, -1),
            (7, -1),
            (0, ""),
            (1, ""),
        ]:
            row = good.copy()
            row[column] = value
            invalid_rows.append(row)
        # Individual counters are nonnegative, but their total exceeds count.
        invalid_rows.append([20, "example.BadTotalsTest", 0, 1, 2, 1, 1, 1])
        self.make_project([good, *invalid_rows])

        raw = self.inspect_project()["raw"]
        self.assertEqual(raw["rows"], 1 + len(invalid_rows))
        self.assertEqual(raw["valid_rows"], 1)
        self.assertEqual(raw["invalid_rows"], len(invalid_rows))
        self.assertEqual(raw["jobs"], 1)
        self.assertEqual(raw["tests"], 1)
        self.assertEqual(raw["failed_test_executions"], 0)
        self.assertEqual(raw["methods"], {"count": 2, "failures": 0, "errors": 0, "skipped": 0})
        self.assertTrue(raw["invalid_reasons"])
        self.assertTrue(raw["invalid_examples"])

    def test_both_documented_and_actual_commit_headers(self) -> None:
        self.make_project([[1, "example.Test", 0, 1, 1, 0, 0, 0]])
        for commit_header in ("sha", "git_commit_id"):
            with self.subTest(commit_header=commit_header):
                write_csv(
                    self.root / "tr_all_built_commits.csv",
                    ["tr_job_id", commit_header],
                    [[1, "first-sha"], [1, "second-sha"], [1, "first-sha"]],
                )
                commits = self.inspect_project()["commits"]
                self.assertEqual(commits["jobs_mapped"], 1)
                self.assertEqual(commits["jobs_unmapped"], 0)
                self.assertEqual(commits["distinct_commits"], 2)
                self.assertEqual(commits["jobs_with_multiple_commits"], 1)

    def test_missing_mapping_files_leave_visible_zero_coverage(self) -> None:
        self.make_project([[1, "example.Test", 0, 1, 1, 1, 0, 0]])
        report = inspect_dataset(self.root)
        project = report["projects"][0]
        self.assertFalse(project["build_mapping"]["available"])
        self.assertEqual(project["build_mapping"]["jobs_mapped"], 0)
        self.assertEqual(project["build_mapping"]["jobs_unmapped"], 1)
        self.assertEqual(project["commits"]["jobs_mapped"], 0)
        self.assertEqual(project["commits"]["jobs_unmapped"], 1)
        self.assertEqual(project["commits"]["distinct_commits"], 0)
        self.assertTrue(project["warnings"] or report["warnings"])

    def test_ambiguous_build_mapping_is_excluded_from_build_counts(self) -> None:
        rows = [
            [1, "example.AmbiguousFailure", 0, 1, 1, 1, 0, 0],
            [2, "example.HealthyTest", 0, 1, 1, 0, 0, 0],
            [3, "example.KnownFailure", 0, 1, 1, 0, 1, 0],
        ]
        self.make_project(rows)
        write_csv(
            self.root / PROJECT / "baseline" / "demo@untreated.csv",
            BASELINE_HEADER,
            [
                [1, 100, *rows[0]],
                [2, 200, *rows[0]],
                [1, 100, *rows[0]],
                [3, 300, *rows[1]],
                [4, 400, *rows[2]],
            ],
        )
        project = self.inspect_project()
        mapping = project["build_mapping"]
        self.assertEqual(mapping["jobs_mapped"], 3)
        self.assertEqual(mapping["jobs_unmapped"], 0)
        self.assertEqual(mapping["jobs_with_multiple_builds"], 1)
        self.assertEqual(mapping["builds"], 2)
        self.assertEqual(mapping["failed_builds"], 1)
        self.assertEqual(project["raw"]["failed_jobs"], 2)
        self.assertTrue(project["warnings"])

    def test_missing_required_result_header_raises_value_error(self) -> None:
        path = self.make_project([])
        write_csv(path, [column for column in RAW_HEADER if column != "errors"], [])
        with self.assertRaises(ValueError):
            inspect_dataset(self.root)

    def test_no_valid_rows_has_undefined_rates_and_serializable_reports(self) -> None:
        fixtures = {"header_only": [], "all_invalid": [["", "example.Test", 0, 1, 1, 0, 0, 0]]}
        for name, rows in fixtures.items():
            with self.subTest(fixture=name):
                self.make_project(rows)
                report = inspect_dataset(self.root)
                project = report["projects"][0]
                raw = project["raw"]
                self.assertEqual(raw["rows"], len(rows))
                self.assertEqual(raw["valid_rows"], 0)
                self.assertEqual(raw["invalid_rows"], len(rows))
                self.assertEqual(raw["jobs"], 0)
                self.assertEqual(raw["tests"], 0)
                self.assertIsNone(raw["failure_rate"])
                self.assertIsNone(raw["failed_job_rate"])
                self.assertTrue(project["warnings"])
                output = Path(self.temporary.name) / "reports" / name
                write_reports(report, output)
                saved = json.loads((output / "inspection.json").read_text(encoding="utf-8"))
                self.assertEqual(saved, report)
                self.assertIn("n/a", (output / "inspection.md").read_text(encoding="utf-8"))

    def test_extra_and_short_result_rows_are_invalid(self) -> None:
        good = [1, "example.GoodTest", 0, 1, 1, 0, 0, 0]
        self.make_project([good, [*good, "extra-field"], good[:-1]])
        raw = self.inspect_project()["raw"]
        self.assertEqual(raw["rows"], 3)
        self.assertEqual(raw["valid_rows"], 1)
        self.assertEqual(raw["invalid_rows"], 2)
        self.assertEqual(raw["jobs"], 1)
        self.assertEqual(raw["methods"]["count"], 1)
        self.assertEqual(sum(raw["invalid_reasons"].values()), 2)
        self.assertEqual(len(raw["invalid_examples"]), 2)

    def test_project_filter_and_unknown_project(self) -> None:
        self.make_project([[1, "example.Test", 0, 1, 1, 0, 0, 0]])
        self.make_project([[2, "other.Test", 0, 1, 1, 0, 0, 0]], project="other@library")
        report = inspect_dataset(self.root, projects=[PROJECT])
        self.assertEqual([item["project"] for item in report["projects"]], [PROJECT])
        with self.assertRaises(ValueError):
            inspect_dataset(self.root, projects=["missing@project"])

    def test_report_files_are_created_and_json_matches_result(self) -> None:
        self.make_project([[1, "example.Test", 0, 1, 1, 0, 0, 0]])
        report = inspect_dataset(self.root)
        output = Path(self.temporary.name) / "reports" / "inspection"
        write_reports(report, output)
        self.assertEqual(json.loads((output / "inspection.json").read_text(encoding="utf-8")), report)
        markdown = (output / "inspection.md").read_text(encoding="utf-8")
        self.assertIn(PROJECT, markdown)
        self.assertGreater(len(markdown.strip()), 0)


if __name__ == "__main__":
    unittest.main()
