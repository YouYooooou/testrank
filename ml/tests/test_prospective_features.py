"""Historical features and decisions on isolated SQL fixtures; no Git or Maven."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from ml.scripts.collect_prospective import init_registry
from ml.scripts import prospective_features as features


BASE = datetime(2020, 1, 1, 12, tzinfo=timezone.utc)
BASE_NS = int(BASE.timestamp()) * 1_000_000_000
PROJECT = 'example@demo'
CLASS = 'example.A'


def stamp(offset=0):
    return (BASE + timedelta(seconds=offset)).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def observation(classname=CLASS, *, count=1, failures=0, errors=0, skipped=0, duration=1.0):
    return {'classname': classname, 'testcase_count': count, 'failures': failures, 'errors': errors,
            'skipped': skipped, 'duration_seconds': duration}


class ProspectiveFeaturesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='prospective-features-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.database = self.root / 'registry.sqlite'
        self.repository = str(self.root / 'repository')
        init_registry(self.database)
        self.connection = sqlite3.connect(self.database)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys=ON')
        self.addCleanup(self.connection.close)
        self.connection.execute(
            'INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
            'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('target', PROJECT, self.repository, 'a' * 40, 'b' * 64, '{}', '{}', stamp(), BASE_NS, 'begun'))
        self.connection.commit()

    def query(self, sql, parameters=()):
        return [dict(row) for row in self.connection.execute(sql, parameters)]

    def add_report(self, run_id, observations):
        ordinal = self.connection.execute('SELECT COUNT(*) FROM run_reports WHERE run_id=?', (run_id,)).fetchone()[0]
        raw = canonical({'run_id': run_id, 'ordinal': ordinal, 'observations': observations}).encode('utf-8')
        report = self.connection.execute(
            'INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,source_mtime_ns,'
            'archive_relative_path) VALUES(?,?,?,?,?,?,?)',
            (run_id, ordinal, f'target/surefire-reports/TEST-{ordinal}.xml', hashlib.sha256(raw).hexdigest(),
             len(raw), BASE_NS - 100_000_000_000, f'reports/{run_id}/TEST-{ordinal}.xml'))
        for suite, item in enumerate(observations):
            cases = []
            for number in range(item['testcase_count']):
                if number < item['failures']:
                    status = 'failure'
                elif number < item['failures'] + item['errors']:
                    status = 'error'
                elif number < item['failures'] + item['errors'] + item['skipped']:
                    status = 'skipped'
                else:
                    status = 'no_failure_reported'
                cases.append({'name': f'test{number}', 'status': status,
                              'duration_seconds': None if item['duration_seconds'] is None else item['duration_seconds'] / item['testcase_count']})
            self.connection.execute(
                'INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,'
                'skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)',
                (report.lastrowid, suite, item['classname'], item['testcase_count'], item['failures'],
                 item['errors'], item['skipped'], item['duration_seconds'], canonical(cases)))
        self.connection.commit()

    def history(self, run_id, observations=None, *, received=-30, project=PROJECT, repository=None,
                state='finished_with_reports', exit_code=0, begun=-120,
                observed_at=..., declared_at=..., begun_at=None):
        repository = self.repository if repository is None else repository
        # Construct evidence while begun, then finalize it. A distinct temporary
        # repository keeps this SQL fixture compatible with the active-run index.
        provisional = str(self.root / ('constructing-' + run_id))
        self.connection.execute(
            'INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
            'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
            (run_id, project, provisional, 'c' * 40, 'd' * 64, '{}', '{}',
             stamp(begun) if begun_at is None else begun_at, BASE_NS + begun * 1_000_000_000, 'begun'))
        self.connection.commit()
        if observations is None:
            observations = [observation()] if state == 'finished_with_reports' else []
        if observations:
            self.add_report(run_id, observations)
        count = len(observations)
        observed = stamp(received) if observed_at is ... else observed_at
        declared = stamp(received - 1) if declared_at is ... else declared_at
        self.connection.execute(
            'UPDATE runs SET repository=?,state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,'
            'aborted_at=?,report_count=?,observation_count=? WHERE run_id=?',
            (repository, state, exit_code,
             declared if state in ('finished_with_reports', 'no_reports_nonzero_exit') else None,
             observed if state in ('finished_with_reports', 'no_reports_nonzero_exit') else None,
             stamp(received) if state == 'aborted' else None, int(bool(observations)), count, run_id))
        self.connection.commit()

    def calculate(self, classes=None):
        return features.calculate_features(self.connection, 'target', [CLASS] if classes is None else classes)

    def feature(self, payload, classname=CLASS):
        return next(item for item in payload['features'] if item['classname'] == classname)

    def record(self, classes=None, **kwargs):
        return features.record_decision(self.database, 'target', [CLASS] if classes is None else classes, **kwargs)

    def selection(self):
        manifest = self.root / 'discovery.json'
        document = {'kind': 'automatic_junit4_bytecode_discovery',
                    'policy_version': 'junit4-default-surefire-discovery-v1', 'candidate_classes': [CLASS]}
        manifest.write_text(canonical(document), encoding='utf-8')
        return {**document, 'manifest_path': str(manifest),
                'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}

    def decision_count(self):
        if not self.query("SELECT name FROM sqlite_master WHERE type='table' AND name='decisions'"):
            return 0
        return self.connection.execute('SELECT COUNT(*) FROM decisions').fetchone()[0]

    def evidence(self):
        return {table: self.query(f'SELECT * FROM {table} ORDER BY 1')
                for table in ('runs', 'run_reports', 'observations', 'provenance')}

    def test_absent_history_has_zero_counts_and_unknown_values(self):
        before = self.evidence()
        payload = self.calculate()
        row = self.feature(payload)
        self.assertEqual(row['history_count'], 0)
        self.assertEqual(row['failed_history_count'], 0)
        self.assertEqual(row['duration_count'], 0)
        for key in ('failure_rate', 'mean_duration_seconds', 'last_label', 'last_duration_seconds',
                    'seconds_since_last_observation', 'seconds_since_last_failure'):
            self.assertIsNone(row[key], key)
        self.assertFalse(row['last_observation_ambiguous'])
        self.assertEqual(payload['history_snapshot']['available_run_ids'], [])
        self.assertEqual(payload['history_snapshot']['groups'], [])
        self.assertEqual(payload['history_sha256'], digest(payload['history_snapshot']))
        self.assertEqual(self.evidence(), before)

    def test_cutoff_is_strict_and_uses_reception_not_old_commit_or_begin(self):
        self.history('before', received=-1)
        self.history('equal', received=0)
        self.history('after', received=1)
        payload = self.calculate()
        self.assertEqual(payload['history_snapshot']['available_run_ids'], ['before'])
        self.assertEqual(self.feature(payload)['history_count'], 1)
        self.assertEqual(self.feature(payload)['seconds_since_last_observation'], 1)

    def test_target_own_observations_never_enter_history(self):
        self.add_report('target', [observation(failures=1, duration=99)])
        payload = self.calculate()
        self.assertEqual(self.feature(payload)['history_count'], 0)
        self.assertNotIn('target', payload['history_snapshot']['available_run_ids'])

    def test_scope_requires_both_project_and_exact_repository(self):
        self.history('right')
        self.history('other-project', project='other@project')
        self.history('other-repository', repository=self.repository + '-other')
        payload = self.calculate()
        self.assertEqual(payload['history_snapshot']['available_run_ids'], ['right'])
        self.assertEqual(self.feature(payload)['history_count'], 1)

    def test_unfinished_aborted_and_no_report_runs_are_not_available(self):
        self.history('right')
        self.history('aborted', state='aborted')
        self.history('nonzero-without-reports', state='no_reports_nonzero_exit', exit_code=7)
        self.history('unfinished', state='begun', repository=self.repository + '-active')
        self.assertEqual(self.calculate()['history_snapshot']['available_run_ids'], ['right'])

    def test_nonzero_process_exit_does_not_remove_class_failure(self):
        self.history('failed-process', [observation(errors=1)], received=-10, exit_code=7)
        row = self.feature(self.calculate())
        self.assertEqual((row['history_count'], row['failed_history_count'], row['failure_rate']), (1, 1, 1.0))
        self.assertEqual(row['last_label'], 1)
        self.assertEqual(row['seconds_since_last_failure'], 10)

    def test_zero_process_exit_does_not_erase_xml_failure(self):
        self.history('ignored-test-failure', [observation(failures=1)], exit_code=0)
        row = self.feature(self.calculate())
        self.assertEqual(row['failed_history_count'], 1)
        self.assertEqual(row['last_label'], 1)

    def test_repeated_class_in_same_run_is_review_even_when_labels_agree(self):
        self.history('unique', received=-60)
        self.history('repeated', [observation(duration=2), observation(duration=3)], received=-10)
        payload = self.calculate()
        row = self.feature(payload)
        self.assertEqual(row['history_count'], 1)
        self.assertEqual(row['seconds_since_last_observation'], 60)
        repeated = next(group for group in payload['history_snapshot']['groups'] if group['run_id'] == 'repeated')
        self.assertEqual(repeated['status'], 'review')
        self.assertEqual(len(repeated['observations']), 2)
        self.assertTrue(repeated['reasons'])

    def test_opposite_labels_are_not_merged_into_one_failure(self):
        self.history('mixed', [observation(), observation(failures=1)])
        payload = self.calculate()
        self.assertEqual(self.feature(payload)['history_count'], 0)
        self.assertEqual(self.feature(payload)['failed_history_count'], 0)
        self.assertEqual(payload['history_snapshot']['groups'][0]['status'], 'review')

    def test_all_skipped_group_is_review_but_partial_skip_is_eligible(self):
        self.history('all-skipped', [observation(count=2, skipped=2)])
        self.history('some-skipped', [observation(count=2, skipped=1)], received=-10)
        payload = self.calculate()
        self.assertEqual(self.feature(payload)['history_count'], 1)
        statuses = {group['run_id']: group['status'] for group in payload['history_snapshot']['groups']}
        self.assertEqual(statuses, {'all-skipped': 'review', 'some-skipped': 'eligible'})

    def test_duration_zero_is_a_measurement_and_null_is_unknown(self):
        self.history('zero', [observation(duration=0)], received=-30)
        self.history('positive', [observation(duration=4, failures=1)], received=-20)
        self.history('unknown', [observation(duration=None)], received=-10)
        row = self.feature(self.calculate())
        self.assertEqual(row['history_count'], 3)
        self.assertEqual(row['duration_count'], 2)
        self.assertEqual(row['mean_duration_seconds'], 2.0)
        self.assertAlmostEqual(row['failure_rate'], 1 / 3)
        self.assertIsNone(row['last_duration_seconds'])
        self.assertEqual(row['last_label'], 0)
        self.assertEqual(row['seconds_since_last_failure'], 20)

    def test_latest_zero_duration_is_preserved(self):
        self.history('zero', [observation(duration=0)], received=-10)
        row = self.feature(self.calculate())
        self.assertEqual(row['last_duration_seconds'], 0.0)
        self.assertEqual(row['mean_duration_seconds'], 0.0)

    def test_all_unknown_durations_do_not_become_zero(self):
        self.history('unknown', [observation(duration=None)])
        row = self.feature(self.calculate())
        self.assertEqual(row['duration_count'], 0)
        self.assertIsNone(row['mean_duration_seconds'])
        self.assertIsNone(row['last_duration_seconds'])

    def test_class_histories_are_separate(self):
        self.history('both', [observation(duration=2), observation('example.B', failures=1, duration=8)])
        payload = self.calculate([CLASS, 'example.B', 'example.C'])
        self.assertEqual(len(payload['features']), 3)
        self.assertEqual(self.feature(payload)['failed_history_count'], 0)
        self.assertEqual(self.feature(payload, 'example.B')['failed_history_count'], 1)
        self.assertEqual(self.feature(payload, 'example.B')['mean_duration_seconds'], 8)
        self.assertEqual(self.feature(payload, 'example.C')['history_count'], 0)

    def test_latest_tied_receipts_are_ambiguous_without_losing_counts(self):
        self.history('one', [observation(duration=2)], received=-10)
        self.history('two', [observation(failures=1, duration=4)], received=-10)
        row = self.feature(self.calculate())
        self.assertEqual((row['history_count'], row['failed_history_count'], row['duration_count']), (2, 1, 2))
        self.assertEqual(row['mean_duration_seconds'], 3)
        self.assertTrue(row['last_observation_ambiguous'])
        self.assertIsNone(row['last_label'])
        self.assertIsNone(row['last_duration_seconds'])
        self.assertEqual(row['seconds_since_last_observation'], 10)
        self.assertEqual(row['seconds_since_last_failure'], 10)

    def test_latest_tie_is_ambiguous_even_when_outcomes_agree(self):
        self.history('one', received=-10)
        self.history('two', received=-10)
        row = self.feature(self.calculate())
        self.assertEqual(row['history_count'], 2)
        self.assertTrue(row['last_observation_ambiguous'])
        self.assertIsNone(row['last_label'])
        self.assertIsNone(row['last_duration_seconds'])

    def test_snapshot_sha_is_canonical_and_stable_under_sql_row_order(self):
        self.history('z-history', [observation(), observation('example.B')], received=-10)
        self.history('a-history', received=-30)
        first = self.calculate([CLASS, 'example.B'])
        self.connection.execute('PRAGMA reverse_unordered_selects=ON')
        second = self.calculate([CLASS, 'example.B'])
        self.assertEqual(first, second)
        self.assertEqual(first['history_sha256'], digest(first['history_snapshot']))

    def test_snapshot_preserves_references_and_source_values_of_review_groups(self):
        source = [observation(duration=0), observation(failures=1, duration=None)]
        self.history('review', source)
        group = self.calculate()['history_snapshot']['groups'][0]
        self.assertEqual((group['run_id'], group['classname'], group['status']), ('review', CLASS, 'review'))
        self.assertEqual(len(group['observations']), 2)
        stored = self.query('SELECT * FROM observations ORDER BY observation_id')
        for actual, expected in zip(sorted(group['observations'], key=lambda item: item['observation_id']), stored):
            for key in ('observation_id', 'report_id', 'suite_index', 'classname', 'testcase_count',
                        'failures', 'errors', 'skipped', 'duration_seconds'):
                self.assertEqual(actual[key], expected[key], key)
            report = self.query('SELECT sha256,source_relative_path FROM run_reports WHERE report_id=?',
                                (expected['report_id'],))[0]
            self.assertEqual(actual['report_sha256'], report['sha256'])
            self.assertEqual(actual['source_relative_path'], report['source_relative_path'])
            self.assertEqual(actual['testcases_sha256'], hashlib.sha256(expected['testcases_json'].encode('utf-8')).hexdigest())

    def test_short_non_ascii_wildcard_and_duplicate_candidate_names_are_refused(self):
        invalid = ([], ['A'], ['example.Tést'], ['example.*'], ['example.A#one'],
                   ['example.A', 'example.A'], ['example. A'], 'example.A')
        for classes in invalid:
            with self.subTest(classes=classes):
                with self.assertRaises(ValueError):
                    self.calculate(classes)
                with self.assertRaises(ValueError):
                    self.record(classes)
        self.assertEqual(self.decision_count(), 0)

    def test_explicit_class_order_is_preserved(self):
        payload = self.calculate(['example.B', CLASS])
        self.assertEqual([row['classname'] for row in payload['features']], ['example.B', CLASS])

    def test_utc_z_and_zero_offset_equal_receipts_are_tied(self):
        self.history('zero-offset', received=-10)
        self.history('z-offset', received=-10, observed_at=stamp(-10).replace('+00:00', 'Z'))
        row = self.feature(self.calculate())
        self.assertEqual(row['history_count'], 2)
        self.assertTrue(row['last_observation_ambiguous'])
        self.assertEqual(row['seconds_since_last_observation'], 10)

    def test_missing_availability_is_explicitly_excluded(self):
        self.history('missing-reception', observed_at=None)
        payload = self.calculate()
        self.assertEqual(self.feature(payload)['history_count'], 0)
        self.assertEqual(payload['history_snapshot']['available_run_ids'], [])
        self.assertIn({'run_id': 'missing-reception', 'reason': 'missing_availability'},
                      payload['history_snapshot']['excluded_runs'])

    def test_inconsistent_historical_chronology_is_refused(self):
        self.history('bad-chronology', observed_at=stamp(-40), declared_at=stamp(-30))
        with self.assertRaises(ValueError):
            self.calculate()
        with self.assertRaises(ValueError):
            self.record()
        self.assertEqual(self.decision_count(), 0)

    def test_naive_historical_availability_is_refused(self):
        self.history('bad-zone', observed_at='2020-01-01T11:59:30')
        with self.assertRaises(ValueError):
            self.calculate()

    def test_nonzero_timezone_offset_is_refused_even_for_same_instant(self):
        equivalent = (BASE - timedelta(seconds=30)).astimezone(timezone(timedelta(hours=1))).isoformat()
        self.history('non-utc', observed_at=equivalent)
        with self.assertRaises(ValueError):
            self.calculate()

    def test_cutoff_uses_earlier_of_consistent_microsecond_and_precise_begin(self):
        self.connection.execute('UPDATE runs SET begun_at_ns=? WHERE run_id=?', (BASE_NS - 500, 'target'))
        self.connection.commit()
        self.history('one-microsecond-earlier', received=-0.000001)
        self.history('equal-text-begin', received=0)
        payload = self.calculate()
        self.assertEqual(payload['cutoff_ns'], BASE_NS - 500)
        self.assertEqual(payload['history_snapshot']['available_run_ids'], ['one-microsecond-earlier'])
        self.assertEqual(self.feature(payload)['seconds_since_last_observation'], 0.0000005)

    def test_target_must_exist(self):
        with self.assertRaises(ValueError):
            features.calculate_features(self.connection, 'missing', [CLASS])

    def test_target_timestamp_and_nanoseconds_must_be_coherent(self):
        self.connection.execute('UPDATE runs SET begun_at_ns=begun_at_ns+2000 WHERE run_id=?', ('target',))
        self.connection.commit()
        with self.assertRaises(ValueError):
            self.calculate()
        with self.assertRaises(ValueError):
            self.record()
        self.assertEqual(self.decision_count(), 0)

    def test_naive_target_timestamp_is_refused(self):
        self.connection.execute('UPDATE runs SET begun_at=? WHERE run_id=?', ('2020-01-01T12:00:00', 'target'))
        self.connection.commit()
        with self.assertRaises(ValueError):
            self.calculate()

    def test_record_persists_canonical_payload_and_preserves_registry_version(self):
        self.history('past', [observation(errors=1, duration=0)], exit_code=2)
        before = self.evidence()
        with patch.object(features, '_now', return_value=(stamp(60), BASE_NS + 60_000_000_000)):
            result = self.record()
        self.assertEqual(result['run_id'], 'target')
        self.assertEqual(result['payload_sha256'], digest(result['payload']))
        self.assertEqual(result['payload']['history_sha256'], digest(result['payload']['history_snapshot']))
        saved = self.query('SELECT * FROM decisions')[0]
        self.assertEqual(saved['run_id'], 'target')
        self.assertEqual(saved['payload_json'], canonical(result['payload']))
        self.assertEqual(saved['payload_sha256'], result['payload_sha256'])
        self.assertEqual((saved['recorded_at'], saved['recorded_at_ns']), (stamp(60), BASE_NS + 60_000_000_000))
        self.assertTrue(saved['policy_version'])
        self.assertEqual(saved['schema_version'], 1)
        self.assertEqual(self.connection.execute('PRAGMA user_version').fetchone()[0], 1)
        self.assertEqual(self.query('PRAGMA foreign_key_check'), [])
        self.assertEqual(self.connection.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(self.evidence(), before)
        self.assertEqual(result['payload']['candidate_population_source'], 'explicit_pre_execution_selector')
        self.assertNotIn('candidate_selection', result['payload'])

    def test_automatic_selection_is_validated_and_sealed_in_decision_digest(self):
        selection = self.selection()
        original = json.loads(canonical(selection))
        result = self.record(candidate_selection=selection)
        payload = result['payload']
        self.assertEqual(payload['candidate_population_source'], 'automatic_junit4_bytecode_discovery')
        self.assertEqual(payload['candidate_selection'], original)
        self.assertEqual(result['payload_sha256'], digest(payload))
        stored = self.query('SELECT payload_json,payload_sha256 FROM decisions')[0]
        self.assertEqual(json.loads(stored['payload_json'])['candidate_selection'], original)
        selection['candidate_classes'].append('example.Changed')
        self.assertEqual(payload['candidate_selection'], original)
        modified = {**payload, 'candidate_selection': {**original, 'manifest_sha256': 'f' * 64}}
        self.assertNotEqual(digest(modified), stored['payload_sha256'])

    def test_automatic_selection_rejects_unsupported_or_inconsistent_references(self):
        valid = self.selection()
        invalid = [[], {}, {**valid, 'extra': True}, {**valid, 'kind': 'other'},
                   {**valid, 'policy_version': 'unknown'}, {**valid, 'candidate_classes': ['example.B']},
                   {**valid, 'candidate_classes': (CLASS,)}, {**valid, 'manifest_path': 'discovery.json'},
                   {**valid, 'manifest_path': str(self.root)}, {**valid, 'manifest_path': 1},
                   {**valid, 'manifest_sha256': 'G' * 64}, {**valid, 'manifest_sha256': '0' * 64}]
        for selection in invalid:
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.record(candidate_selection=selection)
            self.assertEqual(self.decision_count(), 0)

    def test_automatic_selection_rejects_manifest_content_inconsistent_with_reference(self):
        selection = self.selection()
        manifest = Path(selection['manifest_path'])
        for document in ({'kind': 'other'}, [], {'kind': selection['kind'],
                         'policy_version': selection['policy_version'], 'candidate_classes': ['example.B']}):
            manifest.write_text(canonical(document), encoding='utf-8')
            selection['manifest_sha256'] = hashlib.sha256(manifest.read_bytes()).hexdigest()
            with self.subTest(document=document), self.assertRaisesRegex(ValueError, 'differs from its reference'):
                self.record(candidate_selection=selection)
            self.assertEqual(self.decision_count(), 0)

    def test_manifest_changed_during_history_read_prevents_decision(self):
        selection = self.selection()
        original = features.calculate_features

        def mutate(*args):
            result = original(*args)
            Path(selection['manifest_path']).write_text('changed', encoding='utf-8')
            return result

        with patch.object(features, 'calculate_features', side_effect=mutate), \
                self.assertRaisesRegex(ValueError, 'SHA-256 changed'):
            self.record(candidate_selection=selection)
        self.assertEqual(self.decision_count(), 0)

    def test_automatic_selection_cannot_bypass_launch_intent_guard(self):
        selection = self.selection()
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)', ('target', 'executor', '{}'))
        self.connection.commit()
        with self.assertRaisesRegex(ValueError, 'after launch intent'):
            self.record(candidate_selection=selection)
        self.assertEqual(self.decision_count(), 0)

    def test_duplicate_decision_never_overwrites_existing_payload(self):
        self.record()
        before = self.query('SELECT * FROM decisions')
        with self.assertRaises(ValueError):
            self.record(['example.B'])
        self.assertEqual(self.query('SELECT * FROM decisions'), before)

    def test_decision_update_and_delete_are_blocked_even_while_run_is_active(self):
        self.record()
        before = self.query('SELECT * FROM decisions')
        for sql in ("UPDATE decisions SET payload_json='{}' WHERE run_id='target'",
                    "DELETE FROM decisions WHERE run_id='target'"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.connection.execute(sql)
            self.connection.rollback()
        self.assertEqual(self.query('SELECT * FROM decisions'), before)

    def test_finalized_run_refuses_new_decision(self):
        for state in ('aborted', 'no_reports_nonzero_exit', 'finished_with_reports'):
            self.history('done-' + state, state=state)
            with self.subTest(state=state), self.assertRaises(ValueError):
                features.record_decision(self.database, 'done-' + state, [CLASS])
        self.assertEqual(self.decision_count(), 0)

    def test_executor_or_process_exit_marker_refuses_late_decision(self):
        for key in ('executor', 'process_exit'):
            with self.subTest(marker=key):
                self.connection.execute('INSERT INTO provenance VALUES(?,?,?)', ('target', key, '{}'))
                self.connection.commit()
                with self.assertRaises(ValueError):
                    self.record()
                self.assertEqual(self.decision_count(), 0)
                self.connection.execute('DELETE FROM provenance WHERE scope=? AND key=?', ('target', key))
                self.connection.commit()

    def test_launch_marker_for_another_run_does_not_block_target(self):
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)', ('unrelated', 'executor', '{}'))
        self.connection.commit()
        self.assertEqual(self.record()['run_id'], 'target')

    def test_clock_reversal_refuses_decision_without_partial_record(self):
        before = self.evidence()
        with patch.object(features, '_now', return_value=(stamp(-1), BASE_NS - 1_000_000_000)):
            with self.assertRaises(ValueError):
                self.record()
        self.assertEqual(self.decision_count(), 0)
        self.assertEqual(self.evidence(), before)

    def test_clock_reversal_during_history_read_rolls_back_decision(self):
        before = self.evidence()
        moments = [(stamp(60), BASE_NS + 60_000_000_000), (stamp(59), BASE_NS + 59_000_000_000)]
        with patch.object(features, '_now', side_effect=moments):
            with self.assertRaises(ValueError):
                self.record()
        self.assertEqual(self.decision_count(), 0)
        self.assertEqual(self.evidence(), before)

    def test_recorded_decision_cannot_be_replaced_with_sql(self):
        self.record()
        before = self.query('SELECT * FROM decisions')
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute("INSERT OR REPLACE INTO decisions SELECT * FROM decisions WHERE run_id='target'")
        self.connection.rollback()
        self.assertEqual(self.query('SELECT * FROM decisions'), before)

    def test_recorded_context_is_immutable_but_abort_still_possible(self):
        self.record()
        for column, value in (('head_sha', 'f' * 40), ('pom_sha256', 'f' * 64),
                              ('repository', self.repository + '-other'), ('project', 'other@project'),
                              ('begun_at', stamp(-1)), ('begun_at_ns', BASE_NS - 1_000_000_000)):
            with self.subTest(column=column), self.assertRaises(sqlite3.IntegrityError):
                self.connection.execute(f'UPDATE runs SET {column}=? WHERE run_id=?', (value, 'target'))
            self.connection.rollback()
        self.connection.execute("UPDATE runs SET state='aborted',aborted_at=? WHERE run_id='target'", (stamp(60),))
        self.connection.commit()
        self.assertEqual(self.decision_count(), 1)

    def test_recorded_run_context_cannot_be_replaced_with_sql(self):
        self.record()
        before_runs = self.query('SELECT * FROM runs')
        before_decisions = self.query('SELECT * FROM decisions')
        with self.assertRaises(sqlite3.IntegrityError):
            self.connection.execute("INSERT OR REPLACE INTO runs SELECT * FROM runs WHERE run_id='target'")
        self.connection.rollback()
        self.assertEqual(self.query('SELECT * FROM runs'), before_runs)
        self.assertEqual(self.query('SELECT * FROM decisions'), before_decisions)

    def test_executor_marker_cannot_be_erased_after_decision(self):
        self.record()
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)', ('target', 'executor', '{}'))
        self.connection.commit()
        for sql in ("DELETE FROM provenance WHERE scope='target' AND key='executor'",
                    "UPDATE provenance SET key='renamed' WHERE scope='target' AND key='executor'",
                    "INSERT OR REPLACE INTO provenance VALUES('target','executor','{}')"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.connection.execute(sql)
            self.connection.rollback()

    def test_failed_insert_rolls_back_without_changing_source_or_other_decisions(self):
        self.record()
        self.connection.execute("UPDATE runs SET state='aborted',aborted_at=? WHERE run_id='target'", (stamp(1),))
        self.connection.execute(
            'INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
            'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('second', PROJECT, self.repository, 'a' * 40, 'b' * 64, '{}', '{}', stamp(), BASE_NS, 'begun'))
        self.connection.execute("CREATE TRIGGER injected_failure BEFORE INSERT ON decisions "
                                "WHEN NEW.run_id='second' BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        self.connection.commit()
        before_evidence = self.evidence()
        before_decisions = self.query('SELECT * FROM decisions')
        with self.assertRaises((sqlite3.IntegrityError, ValueError)):
            features.record_decision(self.database, 'second', [CLASS])
        self.assertEqual(self.query('SELECT * FROM decisions'), before_decisions)
        self.assertEqual(self.evidence(), before_evidence)


if __name__ == '__main__':
    unittest.main()
