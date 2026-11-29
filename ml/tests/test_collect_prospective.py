"""Offline local collection lifecycle; repositories and registries are temporary."""

from contextlib import closing
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts.collect_prospective import abort_run, begin_run, finish_run, init_registry, parse_surefire


SIMPLE = b'<testsuite><testcase classname="example.A" name="one" time="0.5"/></testsuite>'


class CollectionLifecycleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repository = self.root / "maven repository"
        self.repository.mkdir()
        self.database = self.root / "registry.sqlite"
        self.reports = self.repository / "target/surefire-reports"
        (self.repository / "pom.xml").write_text("<project><artifactId>fixture</artifactId></project>\n", encoding="utf-8")
        (self.repository / ".gitignore").write_text("target/\n", encoding="utf-8")
        (self.repository / "Test.java").write_text("class Test {}\n", encoding="utf-8")
        self.git("init", "-q")
        self.commit()
        init_registry(self.database)

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.repository), *arguments], check=True,
                              capture_output=True, encoding="utf-8").stdout

    def commit(self):
        self.git("add", ".")
        self.git("-c", "user.name=Collector Test", "-c", "user.email=collector@example.invalid",
                 "commit", "-qm", "temporary fixture")

    def query(self, sql, parameters=()):
        with closing(sqlite3.connect(self.database)) as database:
            database.row_factory = sqlite3.Row
            return [dict(row) for row in database.execute(sql, parameters)]

    def begin(self):
        return begin_run(self.database, self.repository, "example/demo", "run-1")

    def write_report(self, data=SIMPLE, name="TEST-report.xml"):
        self.reports.mkdir(parents=True, exist_ok=True)
        path = self.reports / name
        path.write_bytes(data)
        return path

    def finish(self, exit_code=0):
        return finish_run(self.database, "run-1", exit_code, self.reports)

    def assert_pending_without_evidence(self):
        self.assertEqual(self.query("SELECT state FROM runs"), [{"state": "begun"}])
        self.assertEqual(self.query("SELECT * FROM observations"), [])
        self.assertEqual(self.query("SELECT * FROM run_reports"), [])
        self.assertFalse((self.database.with_name(self.database.name + ".reports") / "run-1").exists())

    def test_init_is_empty_and_never_overwrites_existing_file(self):
        self.assertEqual(self.query("SELECT * FROM runs"), [])
        self.assertEqual(self.query("SELECT * FROM observations"), [])
        before = self.database.read_bytes()
        with self.assertRaises(FileExistsError):
            init_registry(self.database)
        self.assertEqual(self.database.read_bytes(), before)

    def test_only_one_active_run_per_repository_in_registry(self):
        self.begin()
        before = self.query("SELECT * FROM runs")
        with self.assertRaisesRegex(ValueError, "active run already exists"):
            begin_run(self.database, self.repository, "example/demo", "run-2")
        self.assertEqual(self.query("SELECT * FROM runs"), before)
        indexes = self.query("PRAGMA index_list(runs)")
        self.assertTrue(any(row['name'] == 'one_active_run_per_repository' and row['unique'] and row['partial'] for row in indexes))

    def test_abort_after_code_change_releases_run_without_creating_results(self):
        self.begin()
        self.write_report()
        (self.repository / "Test.java").write_text("class Changed {}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Tracked"):
            self.finish()
        self.assertEqual(abort_run(self.database, "run-1", "source changed")["state"], "aborted")
        run = self.query("SELECT * FROM runs")[0]
        self.assertIsNone(run['observed_available_at'])
        self.assertIsNone(run['completion_declared_at'])
        self.assertIsNotNone(run['aborted_at'])
        self.assertEqual(self.query("SELECT * FROM observations"), [])
        reason = json.loads(self.query("SELECT value_json FROM provenance WHERE scope='run-1' AND key='abort'")[0]['value_json'])
        self.assertEqual(reason['reason'], 'source changed')
        with self.assertRaisesRegex(ValueError, 'already finalized'):
            abort_run(self.database, "run-1", "again")
        (self.repository / "Test.java").write_text("class Test {}\n", encoding="utf-8")
        self.assertEqual(begin_run(self.database, self.repository, "example/demo", "run-2")['run_id'], 'run-2')

    def test_assume_unchanged_and_skip_worktree_cannot_hide_code_changes(self):
        self.begin()
        self.write_report()
        for flag in ('assume-unchanged', 'skip-worktree'):
            with self.subTest(flag=flag):
                self.git('update-index', '--' + flag, '--', 'Test.java')
                (self.repository / 'Test.java').write_text('class HiddenChange {}\n', encoding='utf-8')
                self.assertEqual(self.git('status', '--porcelain=v1', '--untracked-files=no'), '')
                with self.assertRaisesRegex(ValueError, 'Git index flags'):
                    self.finish()
                self.assert_pending_without_evidence()
                self.git('update-index', '--no-' + flag, '--', 'Test.java')
                (self.repository / 'Test.java').write_text('class Test {}\n', encoding='utf-8')

    def test_sparse_checkout_is_refused(self):
        self.git('config', 'core.sparseCheckout', 'true')
        with self.assertRaisesRegex(ValueError, 'Sparse checkout'):
            self.begin()
        self.assertEqual(self.query('SELECT * FROM runs'), [])

    def test_mixed_classes_use_testcase_names_and_archive_exact_bytes(self):
        self.begin()
        data = b'''<testsuite name="not.the.Class" tests="4" failures="1" errors="1" skipped="1">
        <testcase classname="example.A" name="ok" time="0.1"/>
        <testcase classname="example.A" name="failed" time="0.2"><failure/></testcase>
        <testcase classname="example.B" name="error" time="0.3"><error/></testcase>
        <testcase classname="example.B" name="ignored"><skipped/></testcase>
        </testsuite>'''
        self.write_report(data, "TEST-not-the-class.xml")
        result = self.finish(1)
        self.assertEqual(result["reports"], 1)
        self.assertEqual(result["observations"], 2)
        rows = self.query("SELECT classname,testcase_count,failures,errors,skipped,duration_seconds FROM observations ORDER BY classname")
        self.assertEqual(rows[0]["classname"], "example.A")
        self.assertEqual((rows[0]["testcase_count"], rows[0]["failures"], rows[0]["errors"], rows[0]["skipped"]), (2, 1, 0, 0))
        self.assertAlmostEqual(rows[0]["duration_seconds"], 0.3)
        self.assertEqual(rows[1], {"classname": "example.B", "testcase_count": 2, "failures": 0, "errors": 1, "skipped": 1, "duration_seconds": None})
        saved = self.query("SELECT * FROM run_reports")[0]
        self.assertEqual(saved["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual((self.database.parent / saved["archive_relative_path"]).read_bytes(), data)
        run = self.query("SELECT * FROM runs")[0]
        self.assertLessEqual(datetime.fromisoformat(run["begun_at"]), datetime.fromisoformat(run["completion_declared_at"]))
        self.assertLessEqual(datetime.fromisoformat(run["completion_declared_at"]), datetime.fromisoformat(run["observed_available_at"]))
        self.assertEqual(run["completion_kind"], "manual_local_declaration")
        self.assertNotIn("label", {r["name"] for r in self.query("PRAGMA table_info(observations)")})
        self.assertEqual(self.query("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.query("PRAGMA integrity_check"), [{"integrity_check": "ok"}])

    def test_repeated_class_suites_and_files_remain_separate_observations(self):
        self.begin()
        self.write_report(b'<testsuites><testsuite><testcase classname="example.A" name="same"/></testsuite>'
                          b'<testsuite><testcase classname="example.A" name="same"><failure/></testcase></testsuite></testsuites>', "TEST-first.xml")
        self.write_report(SIMPLE, "TEST-second.xml")
        self.assertEqual(self.finish(1)["observations"], 3)
        self.assertEqual(len(self.query("SELECT * FROM observations WHERE classname='example.A'")), 3)
        self.assertEqual([r["testcase_count"] for r in self.query("SELECT testcase_count FROM observations")], [1, 1, 1])

    def test_unchanged_existing_report_is_stale(self):
        self.write_report()
        self.assertEqual(self.begin()["baseline_reports"], 1)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_renamed_copy_of_old_content_is_still_stale(self):
        old = self.write_report()
        self.begin()
        old.unlink()
        self.write_report(SIMPLE, "TEST-new-name.xml")
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_new_content_with_old_timestamp_is_rejected(self):
        self.begin()
        path = self.write_report()
        old = self.query("SELECT begun_at_ns FROM runs")[0]["begun_at_ns"] - 60_000_000_000
        os.utime(path, ns=(old, old))
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_tracked_code_change_between_begin_and_finish_is_rejected(self):
        self.begin()
        self.write_report()
        (self.repository / "Test.java").write_text("class Changed {}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Tracked"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_changed_head_is_rejected_even_after_commit(self):
        self.begin()
        (self.repository / "Test.java").write_text("class Changed {}\n", encoding="utf-8")
        self.commit()
        self.write_report()
        with self.assertRaisesRegex(ValueError, "HEAD, POM"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_untracked_inventory_is_recorded_and_changes_are_rejected(self):
        note = self.repository / "local-note.txt"
        note.write_bytes(b"kept stable")
        self.begin()
        inventory = json.loads(self.query("SELECT untracked_json FROM runs")[0]["untracked_json"])
        self.assertEqual(inventory["local-note.txt"]["sha256"], hashlib.sha256(b"kept stable").hexdigest())
        note.write_bytes(b"changed")
        self.write_report()
        with self.assertRaisesRegex(ValueError, "inventory changed"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_begin_rejects_dirty_repository_without_creating_run(self):
        (self.repository / "pom.xml").write_text("<project>changed</project>", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Tracked"):
            self.begin()
        self.assertEqual(self.query("SELECT * FROM runs"), [])

    def test_output_exclusion_must_be_committed(self):
        (self.repository / ".gitignore").unlink()
        self.commit()
        with self.assertRaisesRegex(ValueError, "excluded"):
            self.begin()
        self.assertEqual(self.query("SELECT * FROM runs"), [])

    def test_malformed_second_report_rolls_back_first_report_and_observations(self):
        self.begin()
        self.write_report(SIMPLE, "TEST-0-valid.xml")
        self.write_report(b'<testsuite><testcase', "TEST-1-bad.xml")
        with self.assertRaisesRegex(ValueError, "Malformed"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_dtd_report_is_rejected_without_any_import(self):
        self.begin()
        self.write_report(b'<!DOCTYPE testsuite [<!ENTITY x "bad">]><testsuite><testcase classname="example.A" name="&x;"/></testsuite>')
        with self.assertRaisesRegex(ValueError, "DTD"):
            self.finish()
        self.assert_pending_without_evidence()

    def test_finalized_run_cannot_be_finished_or_edited_again(self):
        self.begin()
        self.write_report()
        self.finish()
        with self.assertRaisesRegex(ValueError, "already finalized"):
            self.finish()
        with closing(sqlite3.connect(self.database)) as database:
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                database.execute("UPDATE runs SET exit_code=5 WHERE run_id='run-1'")
            with self.assertRaisesRegex(sqlite3.IntegrityError, "immutable"):
                database.execute("DELETE FROM observations")

    def test_nonzero_completion_without_reports_is_explicitly_distinguished(self):
        self.begin()
        result = self.finish(1)
        self.assertEqual(result["state"], "no_reports_nonzero_exit")
        self.assertEqual(result["reports"], 0)
        self.assertEqual(result["observations"], 0)
        self.assertEqual(self.query("SELECT * FROM observations"), [])

    def test_zero_exit_without_reports_is_refused(self):
        self.begin()
        with self.assertRaisesRegex(ValueError, "without Surefire reports"):
            self.finish(0)
        self.assert_pending_without_evidence()

    def test_zero_testcase_report_does_not_create_success_observations(self):
        self.begin()
        self.write_report(b'<testsuite tests="0"/>')
        self.assertEqual(self.finish()["observations"], 0)
        self.assertEqual(self.query("SELECT * FROM observations"), [])

    def test_report_size_limit_rolls_back(self):
        self.begin()
        self.write_report()
        with patch("ml.scripts.collect_prospective.MAX_REPORT_BYTES", 10):
            with self.assertRaisesRegex(ValueError, "size limit"):
                self.finish()
        self.assert_pending_without_evidence()

    def test_registry_inside_source_repository_is_rejected(self):
        inside = self.repository / "target/registry.sqlite"
        init_registry(inside)
        with self.assertRaisesRegex(ValueError, "outside"):
            begin_run(inside, self.repository, "example/demo", "run-1")

    def test_init_refuses_raw_source_tree_before_creating_directories(self):
        with patch("ml.scripts.collect_prospective.ROOT", self.root):
            with self.assertRaisesRegex(ValueError, "outside data/raw"):
                init_registry(self.root / "data/raw/source/registry.sqlite")
        self.assertFalse((self.root / "data").exists())

    def test_clock_rollback_during_reading_does_not_finalize(self):
        self.begin()
        self.write_report()
        run = self.query("SELECT begun_at,begun_at_ns FROM runs")[0]
        with patch("ml.scripts.collect_prospective._now", side_effect=[
            (run["begun_at"], run["begun_at_ns"] + 10_000_000_000),
            (run["begun_at"], run["begun_at_ns"] + 9_000_000_000),
        ]):
            with self.assertRaisesRegex(ValueError, "clock moved backwards during"):
                self.finish()
        self.assert_pending_without_evidence()

    def test_exit_zero_does_not_override_failure_elements(self):
        self.begin()
        self.write_report(b'<testsuite tests="1" failures="1"><testcase classname="example.A"><failure/></testcase></testsuite>')
        self.finish(0)
        self.assertEqual(self.query("SELECT exit_code FROM runs"), [{"exit_code": 0}])
        self.assertEqual(self.query("SELECT testcase_count,failures FROM observations"), [{"testcase_count": 1, "failures": 1}])


class SurefireParsingTests(unittest.TestCase):
    def test_flaky_and_rerun_outcomes_are_explicitly_rejected(self):
        for tag in ('flakyFailure', 'flakyError', 'rerunFailure', 'rerunError'):
            with self.subTest(tag=tag), self.assertRaisesRegex(ValueError, "rerun/flaky"):
                parse_surefire(f'<testsuite><testcase classname="A"><{tag}/></testcase></testsuite>'.encode())

    def test_invalid_or_inconsistent_declared_suite_counts_are_rejected(self):
        for attributes in ('tests="1"', 'tests="-1"', 'errors="nan"', 'skipped="1"', 'failures="2"'):
            with self.subTest(attributes=attributes), self.assertRaisesRegex(ValueError, "testsuite counter"):
                parse_surefire(f'<testsuite {attributes}/>'.encode())

    def test_xml_entity_declarations_and_utf16_are_rejected(self):
        for data in (b'<!ENTITY x "boom"><testsuite/>', '<!DOCTYPE testsuite><testsuite/>'.encode('utf-16')):
            with self.subTest(data=data), self.assertRaises((ValueError, UnicodeError)):
                parse_surefire(data)

    def test_missing_classname_and_conflicting_case_outcomes_are_rejected(self):
        for xml in (b'<testsuite><testcase name="no-class"/></testsuite>',
                    b'<testsuite><testcase classname="A"><failure/><skipped/></testcase></testsuite>'):
            with self.subTest(xml=xml), self.assertRaises(ValueError):
                parse_surefire(xml)

    def test_nonfinite_or_negative_case_durations_are_rejected(self):
        for value in ('nan', 'inf', '-0.1', 'invalid'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "duration"):
                parse_surefire(f'<testsuite><testcase classname="A" time="{value}"/></testsuite>'.encode())

    def test_namespaced_surefire_uses_direct_child_outcomes(self):
        data = b'<testsuite xmlns="urn:fixture"><testcase classname="A" time="0"><failure><detail/></failure></testcase></testsuite>'
        row = parse_surefire(data)[0]
        self.assertEqual((row['testcase_count'], row['failures'], row['duration_seconds']), (1, 1, 0))


if __name__ == "__main__":
    unittest.main()
