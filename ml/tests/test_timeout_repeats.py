"""Fixed-commit diagnostic fixtures with real XML bytes; never launch Maven."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

from ml.scripts import audit_timeout_repeats as audit
from ml.scripts.collect_prospective import init_registry


CLASSES = ['example.A', 'example.B']
HEAD = 'a' * 40
PROJECT = 'example@demo'
BASE = datetime(2020, 1, 1, tzinfo=timezone.utc)
BASE_NS = int(BASE.timestamp()) * 1_000_000_000
TIMEOUT = 'org.junit.runners.model.TestTimedOutException'


def stamp(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat()


def method(name='one', status='no_failure_reported', duration=0.25, error_type=None):
    return {'name': name, 'status': status, 'duration_seconds': duration, 'error_type': error_type}


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def planned_run(run_id, mode='baseline'):
    return {'run_id': run_id, 'mode': mode, 'full_test_stacktraces': mode != 'baseline',
            'surefire_run_order': 'reversealphabetical' if mode == 'order_control' else None}


def report_bytes(groups):
    root = ET.Element('testsuites')
    for classname, cases in groups:
        counts = {name: sum(case['status'] == status for case in cases)
                  for name, status in (('failures', 'failure'), ('errors', 'error'), ('skipped', 'skipped'))}
        suite = ET.SubElement(root, 'testsuite', {'name': classname, 'tests': str(len(cases)),
                                                **{key: str(value) for key, value in counts.items()}})
        for case in cases:
            attributes = {'classname': classname}
            if case['name'] is not None:
                attributes['name'] = case['name']
            if case['duration_seconds'] is not None:
                attributes['time'] = str(case['duration_seconds'])
            node = ET.SubElement(suite, 'testcase', attributes)
            if case['status'] in ('failure', 'error', 'skipped'):
                error = ET.SubElement(node, case['status'])
                if case['error_type'] is not None:
                    error.set('type', case['error_type'])
                error.text = 'Synthetic fixture evidence, not a real project result.'
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


class TimeoutRepeatAuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='timeout-diagnostic-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / 'registry.sqlite'
        self.protocol_path = self.root / 'protocol.json'
        self.repository = str(self.root / 'repository')
        self.planned = []
        self.archives = []
        init_registry(self.database)
        self.connection = sqlite3.connect(self.database)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys=ON')
        self.addCleanup(self.connection.close)

    def make_run(self, run_id, groups=None, *, mode='baseline', state='finished_with_reports', head=HEAD,
                 project=PROJECT, repository=None, process_start=1, process_end=2, process_code=None,
                 xml_override=None, json_override=None, archive_relative_override=None,
                 selector_classes=None, mutate_executor=None):
        planned = planned_run(run_id, mode)
        self.planned.append(planned)
        self.connection.execute(
            'INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
            'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (run_id, project, repository or self.repository, head, 'b' * 64, '{}', '{}', stamp(0), BASE_NS, 'begun'))
        if state != 'finished_with_reports':
            self.connection.execute('UPDATE runs SET state=?,aborted_at=? WHERE run_id=?',
                                    (state, stamp(4) if state == 'aborted' else None, run_id))
            self.connection.commit()
            return
        groups = [(name, [method()]) for name in CLASSES] if groups is None else groups
        raw = report_bytes(groups) if xml_override is None else xml_override
        sha = hashlib.sha256(raw).hexdigest()
        archive = self.root / 'registry.sqlite.reports' / run_id / (sha + '.xml')
        archive.parent.mkdir(parents=True, exist_ok=True)
        archive.write_bytes(raw)
        self.archives.append(archive)
        relative = archive.relative_to(self.root).as_posix() if archive_relative_override is None else archive_relative_override
        report = self.connection.execute(
            'INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,source_mtime_ns,'
            'archive_relative_path) VALUES(?,?,?,?,?,?,?)',
            (run_id, 0, 'target/surefire-reports/TEST-fixture.xml', sha, len(raw), BASE_NS + 2_000_000_000, relative))
        failed = False
        for suite_index, (classname, cases) in enumerate(groups):
            counts = {name: sum(case['status'] == status for case in cases)
                      for name, status in (('failures', 'failure'), ('errors', 'error'), ('skipped', 'skipped'))}
            failed = failed or bool(counts['failures'] or counts['errors'])
            duration = sum(case['duration_seconds'] for case in cases) if all(case['duration_seconds'] is not None for case in cases) else None
            normalized = [{key: case[key] for key in ('name', 'status', 'duration_seconds')} for case in cases]
            if json_override is not None:
                normalized = json_override(normalized)
            self.connection.execute(
                'INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,'
                'skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)',
                (report.lastrowid, suite_index, classname, len(cases), counts['failures'], counts['errors'],
                 counts['skipped'], duration, json_text(normalized)))
        code = int(failed)
        selector_classes = CLASSES if selector_classes is None else selector_classes
        command = ['fixture-mvn', '--batch-mode', '--no-transfer-progress', 'test', '-DfailIfNoTests=true',
                   '-Dsurefire.failIfNoSpecifiedTests=true', '-Dtest=' + ','.join(selector_classes)]
        if planned['full_test_stacktraces']:
            command.append('-DtrimStackTrace=false')
        if planned['surefire_run_order'] is not None:
            command.append('-Dsurefire.runOrder=' + planned['surefire_run_order'])
        executor = {'kind': 'supervised_local_process', 'command': command,
                    'full_test_stacktraces': planned['full_test_stacktraces'],
                    'surefire_run_order': planned['surefire_run_order']}
        if mutate_executor:
            mutate_executor(executor)
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)',
                                (run_id, 'executor', json_text(executor)))
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)',
                                (run_id, 'process_exit', json_text({'started_at': stamp(process_start),
                                    'ended_at': stamp(process_end), 'exit_code': code if process_code is None else process_code})))
        self.connection.execute(
            'UPDATE runs SET state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,'
            'report_count=?,observation_count=? WHERE run_id=?',
            (state, code, stamp(3), stamp(4), 1, len(groups), run_id))
        self.connection.commit()

    def protocol(self, *, classes=None, runs=None, mutate=None):
        value = {'schema_version': 1, 'kind': 'fixed_commit_timeout_diagnostic', 'project': PROJECT,
                 'head_sha': HEAD, 'candidate_classes': CLASSES if classes is None else classes,
                 'runs': self.planned if runs is None else runs, 'method_timeout_ms': 5000}
        if mutate:
            mutate(value)
        self.protocol_path.write_text(json_text(value), encoding='utf-8')
        return value

    def read(self, **kwargs):
        return audit.audit_repeats(self.database, self.protocol_path, **kwargs)

    def aggregated(self, result, classname='example.A', name='one'):
        return next(row for row in result['baseline_variability']['methods']
                    if row['classname'] == classname and row['name'] == name)

    def test_three_mixed_baselines_preserve_methods_hashes_and_observed_variation(self):
        self.make_run('r1')
        self.make_run('r2', [('example.A', [method(status='error', error_type=TIMEOUT)]), ('example.B', [method()])])
        self.make_run('r3', [('example.A', [method(status='error', error_type='java.lang.IllegalStateException')]),
                             ('example.B', [method()])])
        self.protocol()
        before = {path: audit.file_sha256(path) for path in [self.database, self.protocol_path, *self.archives]}
        result = self.read(expected_sha256=before[self.database])
        self.assertEqual(result['source']['sha256'], before[self.database])
        self.assertEqual(result['protocol']['sha256'], before[self.protocol_path])
        self.assertEqual([run['status'] for run in result['runs']], ['complete'] * 3)
        self.assertEqual(result['runs'][1]['counts'], {'classes': 2, 'methods': 2, 'failures': 0, 'errors': 1, 'skipped': 0})
        row = self.aggregated(result)
        self.assertEqual(row['observations'], 3)
        self.assertEqual(row['observed_statuses'], ['error', 'no_failure_reported'])
        self.assertTrue(row['outcome_variation'])
        self.assertEqual(row['timeout_count'], 1)
        self.assertTrue(row['coverage_complete'])
        self.assertFalse(result['training_or_ranking'])
        self.assertFalse(result['model_used'])
        self.assertEqual({path: audit.file_sha256(path) for path in before}, before)

    def test_all_timeouts_are_a_constant_observed_status_not_proven_stability(self):
        for run_id in ('r1', 'r2', 'r3'):
            self.make_run(run_id, [('example.A', [method(status='error', error_type=TIMEOUT)]), ('example.B', [method()])])
        self.protocol()
        row = self.aggregated(self.read())
        self.assertEqual(row['timeout_count'], 3)
        self.assertEqual(row['observed_statuses'], ['error'])
        self.assertFalse(row['outcome_variation'])

    def test_no_failures_do_not_create_timeouts_from_method_name_or_duration(self):
        for run_id in ('r1', 'r2', 'r3'):
            self.make_run(run_id, [('example.A', [method('testTimeout', duration=5.5)]), ('example.B', [method(duration=0)])])
        self.protocol()
        result = self.read()
        row = self.aggregated(result, name='testTimeout')
        self.assertEqual(row['timeout_count'], 0)
        self.assertFalse(row['outcome_variation'])
        self.assertEqual(result['runs'][0]['counts']['errors'], 0)

    def test_instrumentation_modes_are_separate_and_never_pooled(self):
        self.make_run('baseline')
        for run_id, mode in (('trace', 'full_stacktrace'), ('order', 'order_control')):
            self.make_run(run_id, [('example.A', [method(status='error', error_type=TIMEOUT)]), ('example.B', [method()])], mode=mode)
        self.protocol()
        result = self.read()
        self.assertEqual(result['baseline_variability']['complete_run_ids'], ['baseline'])
        self.assertEqual(self.aggregated(result)['observations'], 1)
        self.assertEqual(self.aggregated(result)['timeout_count'], 0)
        self.assertEqual(result['instrumentation']['run_ids'], ['trace', 'order'])
        self.assertFalse(result['instrumentation']['included_in_variability'])
        self.assertTrue(result['runs'][1]['methods'][0]['timeout'])

    def test_missing_aborted_and_pending_runs_are_all_reported(self):
        self.make_run('done')
        self.make_run('abandoned', state='aborted')
        self.make_run('pending', state='begun')
        runs = [*self.planned, planned_run('absent')]
        self.protocol(runs=runs)
        result = self.read()
        self.assertEqual([row['run_id'] for row in result['runs']], ['done', 'abandoned', 'pending', 'absent'])
        self.assertEqual([row['status'] for row in result['runs']], ['complete'] + ['not_evaluable'] * 3)
        self.assertEqual(result['runs'][-1]['reason'], 'run_not_found')
        self.assertIsNone(result['runs'][-1]['counts'])
        self.assertEqual(self.aggregated(result)['missing_run_ids'], ['abandoned', 'pending', 'absent'])
        self.assertFalse(self.aggregated(result)['coverage_complete'])

    def test_wrong_commit_or_project_is_refused(self):
        self.make_run('wrong-head', head='f' * 40)
        self.make_run('wrong-project', project='other@project')
        for run_id in ('wrong-head', 'wrong-project'):
            self.protocol(runs=[planned_run(run_id)])
            with self.subTest(run_id=run_id), self.assertRaises(ValueError):
                self.read()

    def test_different_repository_is_refused_even_at_same_commit(self):
        self.make_run('one')
        self.make_run('other', repository=self.repository + '-other')
        self.protocol()
        with self.assertRaises(ValueError):
            self.read()

    def test_class_coverage_reports_missing_extra_and_repeated_without_aggregation(self):
        self.make_run('bad', [('example.A', [method()]), ('example.A', [method()]), ('example.Extra', [method()])])
        self.protocol()
        result = self.read()
        row = result['runs'][0]
        self.assertEqual(row['status'], 'not_evaluable')
        self.assertEqual(row['coverage'], {'missing': ['example.B'], 'unexpected': ['example.Extra'],
                                           'repeated': ['example.A'], 'all_skipped': []})
        self.assertEqual(result['baseline_variability']['methods'], [])

    def test_all_skipped_class_is_not_accepted_as_success(self):
        self.make_run('skipped', [('example.A', [method(status='skipped')]), ('example.B', [method()])])
        self.protocol()
        row = self.read()['runs'][0]
        self.assertEqual(row['status'], 'not_evaluable')
        self.assertEqual(row['coverage']['all_skipped'], ['example.A'])
        self.assertEqual(row['counts']['skipped'], 1)

    def test_missing_method_is_explicit_and_never_treated_as_changed_status(self):
        self.make_run('one', [('example.A', [method('one'), method('two')])], selector_classes=['example.A'])
        self.make_run('two', [('example.A', [method('one')])], selector_classes=['example.A'])
        self.protocol(classes=['example.A'])
        result = self.read()
        row = self.aggregated(result, name='two')
        self.assertEqual(row['observations'], 1)
        self.assertEqual(row['expected_run_count'], 2)
        self.assertEqual(row['missing_run_ids'], ['two'])
        self.assertFalse(row['coverage_complete'])
        self.assertFalse(row['outcome_variation'])

    def test_duplicate_method_identity_excludes_the_run(self):
        self.make_run('duplicate', [('example.A', [method(), method()]), ('example.B', [method()])])
        self.protocol()
        row = self.read()['runs'][0]
        self.assertEqual(row['status'], 'not_evaluable')
        self.assertEqual(row['reason'], 'ambiguous_method_identity')
        self.assertEqual(row['method_coverage']['repeated'], [{'classname': 'example.A', 'name': 'one', 'occurrences': 2}])

    def test_xml_hash_mismatch_is_refused(self):
        self.make_run('one')
        self.protocol()
        self.archives[0].write_bytes(self.archives[0].read_bytes().replace(b'example.A', b'example.Z'))
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.read()

    def test_sql_json_counter_disagreement_is_refused(self):
        def changed(cases):
            cases[0]['status'] = 'failure'
            return cases
        self.make_run('one', json_override=changed)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'counters.*JSON'):
            self.read()

    def test_dtd_is_refused_even_when_raw_hash_is_correct(self):
        data = b'<!DOCTYPE testsuite [<!ENTITY x "boom">]><testsuite/>'
        self.make_run('one', xml_override=data)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'DTD|entity'):
            self.read()

    def test_process_chronology_and_exit_code_must_match(self):
        cases = [('before-begin', {'process_start': -1}), ('after-reception', {'process_end': 5}),
                 ('wrong-exit', {'process_code': 9})]
        for run_id, arguments in cases:
            self.make_run(run_id, **arguments)
            self.protocol(runs=[planned_run(run_id)])
            with self.subTest(run_id=run_id), self.assertRaises(ValueError):
                self.read()

    def test_archive_path_cannot_escape_snapshot_directory(self):
        self.make_run('one', archive_relative_override='../outside.xml')
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'path'):
            self.read()

    def test_expected_database_hash_and_protocol_modes_are_checked(self):
        self.make_run('one')
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'SHA-256'):
            self.read(expected_sha256='0' * 64)
        self.protocol(runs=[planned_run('one', 'thread_sample')])
        with self.assertRaises(ValueError):
            self.read()
        self.protocol(runs=[planned_run('one')] * 2)
        with self.assertRaises(ValueError):
            self.read()

    def test_baseline_cannot_hide_reverse_order_executor_settings(self):
        def reverse(executor):
            executor['surefire_run_order'] = 'reversealphabetical'
            executor['command'].append('-Dsurefire.runOrder=reversealphabetical')
        self.make_run('baseline-with-reverse', mutate_executor=reverse)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'executor settings'):
            self.read()

    def test_baseline_cannot_hide_full_stacktrace_executor_settings(self):
        def full(executor):
            executor['full_test_stacktraces'] = True
            executor['command'].append('-DtrimStackTrace=false')
        self.make_run('baseline-with-full-stack', mutate_executor=full)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'executor settings'):
            self.read()

    def test_actual_selector_must_match_exact_declared_candidate_order(self):
        def reverse_selector(executor):
            executor['command'][-1] = '-Dtest=' + ','.join(reversed(CLASSES))
        self.make_run('wrong-selector', mutate_executor=reverse_selector)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'command'):
            self.read()

    def test_phase_instrumented_run_cannot_masquerade_as_baseline(self):
        self.make_run('instrumented', mutate_executor=lambda executor: executor.update(
            {'phase_instrumentation': {'kind': 'jvm_phase_agent'}}))
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'phase-instrumented'):
            self.read()

    def test_duplicate_or_conflicting_command_properties_and_goals_are_refused(self):
        cases = [('-Dtest=' + ','.join(CLASSES)), '-DtrimStackTrace=false', '-DtrimStackTrace=true',
                 '-Dsurefire.runOrder=filesystem', '-Dsurefire.runOrder=reversealphabetical', 'deploy']
        for index, argument in enumerate(cases):
            run_id = 'bad-command-' + str(index)
            self.make_run(run_id, mutate_executor=lambda executor, value=argument: executor['command'].append(value))
            self.protocol(runs=[planned_run(run_id)])
            with self.subTest(argument=argument), self.assertRaisesRegex(ValueError, 'command'):
                self.read()

    def test_planned_mode_requires_explicit_supported_flags(self):
        self.make_run('one')
        invalid = [
            {'run_id': 'one', 'mode': 'baseline', 'surefire_run_order': None},
            {'run_id': 'one', 'mode': 'baseline', 'full_test_stacktraces': False},
            {**planned_run('one'), 'full_test_stacktraces': 0},
            {**planned_run('one'), 'full_test_stacktraces': True},
            {**planned_run('one'), 'surefire_run_order': 'reversealphabetical'},
            {**planned_run('one', 'full_stacktrace'), 'full_test_stacktraces': False},
            {**planned_run('one', 'order_control'), 'surefire_run_order': None},
            {**planned_run('one', 'order_control'), 'surefire_run_order': 'random'},
        ]
        for planned in invalid:
            self.protocol(runs=[planned])
            with self.subTest(planned=planned), self.assertRaises(ValueError):
                self.read()

    def test_old_executor_without_diagnostic_flags_is_refused(self):
        def old(executor):
            executor.pop('full_test_stacktraces')
            executor.pop('surefire_run_order')
        self.make_run('old', mutate_executor=old)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'executor settings'):
            self.read()

    def test_cli_output_is_exclusive_and_raw_output_is_refused(self):
        self.make_run('one')
        self.protocol()
        output = self.root / 'audit.json'
        arguments = ['audit_timeout_repeats.py', '--database', str(self.database), '--protocol', str(self.protocol_path),
                     '--output', str(output)]
        with patch.object(sys, 'argv', arguments), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main(), 0)
            before = output.read_bytes()
            self.assertEqual(audit.main(), 1)
            self.assertEqual(output.read_bytes(), before)
        forbidden = self.root / 'data/raw/never-created.json'
        with patch.object(audit, 'ROOT', self.root), patch.object(sys, 'argv', arguments[:-1] + [str(forbidden)]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main(), 1)
        self.assertFalse(forbidden.exists())


if __name__ == '__main__':
    unittest.main()
