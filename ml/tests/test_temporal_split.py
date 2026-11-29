"""Temporal split safeguards on isolated SQL and in-memory fixtures; no Maven."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from ml.scripts import prepare_temporal_split as split
from ml.scripts.prospective_features import calculate_features
from ml.tests import test_evaluate_comparisons as fixtures


WEIGHTS = {'train': 60, 'validation': 20, 'test': 20}
MINIMUM = {name: {'groups': 1, 'positive_groups': 1, 'negative_rows': 1}
           for name in ('train', 'validation', 'test')}


def context(run_id, start, end, *, head=None, project='example@demo', repository='clone-a'):
    return {'run_id': run_id, 'project': project, 'repository': repository,
            'head_sha': head or hashlib.sha1(run_id.encode()).hexdigest(),
            'begun_at': fixtures.stamp(start), 'begun_at_ns': fixtures.BASE_NS + start * 1_000_000_000,
            'observed_available_at': fixtures.stamp(end) if end is not None else None}


def candidate(run, *, eligible=True, label=0, classname='example.A'):
    features = {'classname': classname, 'history_count': 0, 'failed_history_count': 0,
                'failure_rate': None, 'duration_count': 0, 'mean_duration_seconds': None,
                'last_label': None, 'last_duration_seconds': None, 'last_observation_ambiguous': False,
                'seconds_since_last_observation': None, 'seconds_since_last_failure': None}
    return {**{key: run[key] for key in ('run_id', 'project', 'head_sha', 'repository', 'observed_available_at')},
            'classname': classname, 'eligible_for_future_dataset': eligible,
            'observed_failure_label': label, 'reasons': [] if eligible else ['no_pre_execution_decision'],
            'features': features,
            'change_features': {'classname': classname, 'name_proximity_score': 0.0, 'changed_java_file_count': 0},
            'decision_sha256': 'c' * 64, 'observation_ids': [1], 'reports': [], 'execution_context': {}}


def partition(records, runs, minimum=None):
    return split.partition_qualified({'records': records}, runs, WEIGHTS, minimum or MINIMUM)


class TimeComponentTests(unittest.TestCase):
    def test_three_components_minimum_and_explicit_unavailable_allocation(self):
        for count in (0, 1, 2):
            with self.subTest(count=count): self.assertIsNone(split.allocate_components(count, WEIGHTS))
        self.assertEqual(split.allocate_components(3, WEIGHTS), {'train': 1, 'validation': 1, 'test': 1})
        self.assertEqual(split.allocate_components(4, WEIGHTS), {'train': 2, 'validation': 1, 'test': 1})

    def test_large_allocation_keeps_weights_and_reserves_test(self):
        self.assertEqual(split.allocate_components(100, WEIGHTS), {'train': 60, 'validation': 20, 'test': 20})
        allocated = split.allocate_components(3, {'train': 98, 'validation': 1, 'test': 1})
        self.assertEqual(allocated, {'train': 1, 'validation': 1, 'test': 1})

    def test_invalid_counts_and_weights_are_refused(self):
        for count in (-1, True, 2.5):
            with self.subTest(count=count), self.assertRaises(ValueError):
                split.allocate_components(count, WEIGHTS)
        for weights in ({'train': 100}, {'train': 0, 'validation': 50, 'test': 50},
                        {'train': 60, 'validation': 20, 'test': 21},
                        {'train': True, 'validation': 49, 'test': 50}):
            with self.subTest(weights=weights), self.assertRaises(ValueError):
                split.allocate_components(10, weights)

    def test_touching_nested_and_transitive_intervals_are_one_component(self):
        groups = [{'group_key': 'c', 'start_ns': 19, 'end_ns': 30},
                  {'group_key': 'a', 'start_ns': 0, 'end_ns': 10},
                  {'group_key': 'd', 'start_ns': 50, 'end_ns': 60},
                  {'group_key': 'nested', 'start_ns': 15, 'end_ns': 18},
                  {'group_key': 'b', 'start_ns': 10, 'end_ns': 20}]
        before = deepcopy(groups)
        result = split.merge_intervals(groups)
        self.assertEqual(len(result), 2)
        self.assertEqual((result[0]['start_ns'], result[0]['end_ns']), (0, 30))
        self.assertEqual(set(result[0]['group_keys']), {'a', 'b', 'c', 'nested'})
        self.assertEqual(result[1]['group_keys'], ['d'])
        self.assertEqual(groups, before)

    def test_strict_gap_can_start_a_new_component(self):
        groups = [{'group_key': 'a', 'start_ns': 0, 'end_ns': 10},
                  {'group_key': 'b', 'start_ns': 11, 'end_ns': 11}]
        self.assertEqual(len(split.merge_intervals(groups)), 2)
        self.assertEqual(split.merge_intervals([]), [])

    def test_duplicate_malformed_and_reversed_intervals_are_refused(self):
        valid = {'group_key': 'a', 'start_ns': 0, 'end_ns': 10}
        for groups in (None, {}, [None], [valid, deepcopy(valid)],
                       [{'group_key': 'a', 'start_ns': 10, 'end_ns': 9}],
                       [{'group_key': 'a', 'start_ns': False, 'end_ns': 10}]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                split.merge_intervals(groups)


class QualifiedPartitionTests(unittest.TestCase):
    def basic(self, count=4):
        runs = {f'r{i}': context(f'r{i}', i * 10, i * 10 + 5) for i in range(count)}
        return runs, [candidate(run, label=i % 2) for i, run in enumerate(runs.values())]

    def test_chronological_assignment_is_blind_to_observed_labels_and_input_order(self):
        runs, rows = self.basic()
        first = partition(rows, runs)
        changed = deepcopy(rows[::-1])
        for row in changed: row['observed_failure_label'] = 1 - row['observed_failure_label']
        second = partition(changed, runs)
        identity = lambda result: {r['identity']['run_id']: name for name, values in result['partitions'].items() for r in values}
        self.assertEqual(identity(first), identity(second))
        self.assertEqual(identity(first), {'r0': 'train', 'r1': 'train', 'r2': 'validation', 'r3': 'test'})
        self.assertTrue(all(b['strictly_before'] for b in first['boundaries']))

    def test_same_project_commit_repeats_across_clones_remain_together(self):
        shared = 'a' * 40
        values = [context('old', 0, 5, head=shared), context('clone', 20, 25, head=shared, repository='clone-b'),
                  context('middle', 10, 15), context('later', 30, 35), context('last', 40, 45)]
        result = partition([candidate(r) for r in values], {r['run_id']: r for r in values})
        self.assertEqual(len(result['components']), 3)
        repeated = next(g for g in result['groups'] if g['head_sha'] == shared)
        self.assertEqual(repeated['run_ids'], ['clone', 'old'])
        self.assertEqual(repeated['partition'], 'train')
        train = {r['identity']['run_id']: r['group_key'] for r in result['partitions']['train']}
        self.assertEqual(train['old'], train['clone'])
        self.assertIn('middle', train)

    def test_identical_sha_in_different_projects_is_not_a_single_group(self):
        sha = 'a' * 40
        values = [context('one', 0, 5, head=sha), context('two', 10, 15, head=sha, project='another@project'),
                  context('three', 20, 25)]
        result = partition([candidate(r) for r in values], {r['run_id']: r for r in values})
        self.assertEqual(len(result['groups']), 3)
        self.assertNotEqual(result['partitions']['train'][0]['group_key'], result['partitions']['validation'][0]['group_key'])

    def test_ineligible_late_member_extends_group_interval_but_remains_excluded(self):
        runs, rows = self.basic(5)
        late = context('late-without-decision', 18, 24, head=runs['r0']['head_sha'], repository='other-clone')
        runs[late['run_id']] = late
        rows.append(candidate(late, eligible=False))
        result = partition(rows, runs)
        group = next(g for g in result['groups'] if 'r0' in g['run_ids'])
        self.assertEqual(group['end_ns'], fixtures.BASE_NS + 24 * 1_000_000_000)
        self.assertEqual(len(result['components']), 3)
        self.assertEqual({r['identity']['run_id'] for r in result['partitions']['train']}, {'r0', 'r1', 'r2'})
        excluded = next(r for r in result['exclusions'] if r['run_id'] == late['run_id'])
        self.assertIn('no_pre_execution_decision', excluded['reasons'])

    def test_unreported_registry_member_is_still_used_for_commit_lifetime(self):
        runs, rows = self.basic(5)
        late = context('registry-only-repeat', 18, 24, head=runs['r0']['head_sha'], repository='other-clone')
        runs[late['run_id']] = late
        result = partition(rows, runs)
        self.assertEqual(len(result['components']), 3)
        group = next(g for g in result['groups'] if 'r0' in g['run_ids'])
        self.assertIn(late['run_id'], group['run_ids'])
        self.assertEqual(group['eligible_row_count'], 1)

    def test_unknown_member_availability_quarantines_the_entire_commit_group(self):
        runs, rows = self.basic(4)
        unknown = context('pending-repeat', 2, None, head=runs['r0']['head_sha'])
        runs[unknown['run_id']] = unknown
        result = partition(rows, runs)
        self.assertTrue(result['partitions_created'])
        group = next(g for g in result['groups'] if 'r0' in g['run_ids'])
        self.assertIsNone(group['partition'])
        self.assertIn('group_availability_unknown', group['reasons'])
        self.assertIn('r0', {r['run_id'] for r in result['exclusions']})

    def test_overlaps_can_leave_too_few_components_without_forcing_a_split(self):
        runs, rows = self.basic(3)
        runs['r0']['observed_available_at'] = fixtures.stamp(15)
        rows[0]['observed_available_at'] = fixtures.stamp(15)
        result = partition(rows, runs)
        self.assertFalse(result['partitions_created'])
        self.assertIsNone(result['allocation'])
        self.assertTrue(all(not values for values in result['partitions'].values()))
        self.assertEqual(len(result['exclusions']), 3)

    def test_model_features_use_recorded_allowlist_without_current_outcomes_or_identities(self):
        runs, rows = self.basic(3)
        rows[0]['features'].update({'actual_target_duration': 999, 'label': 1, 'repository': 'leak'})
        rows[0]['change_features']['actual_failure_message'] = 'leak'
        before = deepcopy(rows), deepcopy(runs)
        result = partition(rows, runs)
        exported = result['partitions']['train'][0]
        self.assertEqual(set(exported['features']), set(split.FEATURE_NAMES))
        self.assertNotIn('classname', exported['features'])
        self.assertNotIn('label', exported['features'])
        self.assertNotIn('actual_target_duration', exported['features'])
        self.assertEqual((rows, runs), before)

    def test_eligible_unknown_boolean_label_or_nonfinite_feature_is_refused(self):
        for label in (None, True, 2):
            runs, rows = self.basic(3)
            rows[0]['observed_failure_label'] = label
            with self.subTest(label=label), self.assertRaises(ValueError): partition(rows, runs)
        for number in (float('nan'), float('inf'), -1):
            runs, rows = self.basic(3)
            rows[0]['features']['mean_duration_seconds'] = number
            with self.subTest(number=number), self.assertRaises(ValueError): partition(rows, runs)

    def test_support_shortfalls_are_reported_without_reassigning_rows(self):
        runs, rows = self.basic(3)
        minimum = {name: {'groups': 2, 'positive_groups': 2, 'negative_rows': 2} for name in MINIMUM}
        result = partition(rows, runs, minimum)
        self.assertTrue(result['partitions_created'])
        self.assertIn('train:insufficient_groups', result['support_failures'])
        self.assertIn('validation:insufficient_positive_groups', result['support_failures'])
        self.assertEqual([len(result['partitions'][name]) for name in ('train', 'validation', 'test')], [1, 1, 1])


class SqlTemporalSplitTests(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.EvaluateRunTests('test_complete_coverage_evaluates_only_the_five_frozen_orders')
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.db = self.fx.connection
        self.repository = self.db.execute("SELECT repository FROM runs WHERE run_id='target'").fetchone()[0]
        self.db.execute("DELETE FROM runs WHERE run_id='target'")
        self.db.commit()
        self.protocol_path = self.fx.database.parent / 'protocol.json'

    def capture(self, run_id, start, head, *, decision=True, executor_changes=None, legacy=False):
        db = self.db
        db.execute('INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
                   'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (run_id, 'example@demo', self.repository, head, 'b' * 64, '{}', '{}',
                    fixtures.stamp(start), fixtures.BASE_NS + start * 1_000_000_000, 'begun'))
        if decision:
            payload = calculate_features(db, run_id, fixtures.CLASSES)
            payload.update({'kind': 'pre_execution_feature_snapshot', 'recorded_at': fixtures.stamp(start + 1),
                            'recorded_at_ns': fixtures.BASE_NS + (start + 1) * 1_000_000_000,
                            'history_read_started_at': fixtures.stamp(start + 1),
                            'history_read_completed_at': fixtures.stamp(start + 1),
                            'candidate_population_source': 'explicit_pre_execution_selector',
                            'requested_selector_order': list(fixtures.CLASSES),
                            'ordering_meaning': 'selector declaration only; Surefire execution order is not controlled'})
            change = {'base_sha': 'e' * 40, 'head_sha': head, 'base_meaning': 'exact_first_parent', 'files': []}
            change['snapshot_sha256'] = fixtures.digest(change)
            payload['comparison_plan'] = {
                'policy_version': 'local-comparison-plan-v1', 'seed': 20261101, 'change': change,
                'class_change_features': [{'classname': name, 'name_proximity_score': 0.0,
                                          'changed_java_file_count': 0} for name in fixtures.CLASSES],
                'orders': deepcopy(fixtures.ORDERS), 'ordering_applied': False, 'model_used': False}
            db.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?,?)',
                       (run_id, 1, fixtures.stamp(start + 1), fixtures.BASE_NS + (start + 1) * 1_000_000_000,
                        payload['policy_version'], fixtures.canonical(payload), fixtures.digest(payload)))
        report = db.execute('INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,'
                            'source_mtime_ns,archive_relative_path) VALUES(?,?,?,?,?,?,?)',
                            (run_id, 0, 'target/surefire-reports/fixture.xml', 'd' * 64, 42,
                             fixtures.BASE_NS + (start + 9) * 1_000_000_000, run_id + '/fixture.xml'))
        for index, name in enumerate(fixtures.CLASSES):
            failed = name == fixtures.CLASSES[1]
            cases = [{'name': 'one', 'status': 'failure' if failed else 'no_failure_reported', 'duration_seconds': 1.0}]
            db.execute('INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,'
                       'skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)',
                       (report.lastrowid, index, name, 1, int(failed), 0, 0, 1.0, fixtures.canonical(cases)))
        executor = {'kind': 'supervised_local_process', 'command': ['mvn', '-Dtest=' + ','.join(fixtures.CLASSES), 'test']}
        if not legacy: executor.update({'phase_instrumentation': None, 'surefire_run_order': None})
        executor.update(executor_changes or {})
        db.execute('INSERT INTO provenance VALUES(?,?,?)', (run_id, 'executor', fixtures.canonical(executor)))
        db.execute('INSERT INTO provenance VALUES(?,?,?)',
                   (run_id, 'process_exit', fixtures.canonical({'started_at': fixtures.stamp(start + 3),
                                                             'ended_at': fixtures.stamp(start + 9), 'exit_code': 1})))
        db.execute('UPDATE runs SET state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,'
                   'report_count=1,observation_count=3 WHERE run_id=?',
                   ('finished_with_reports', 1, fixtures.stamp(start + 10), fixtures.stamp(start + 11), run_id))
        db.commit()

    def three(self):
        for run_id, start, head in (('target', 0, 'a' * 40), ('next', 20, 'b' * 40), ('last', 40, 'c' * 40)):
            self.capture(run_id, start, head)

    def protocol(self, **changes):
        plan = {'schema_version': 1, 'kind': 'temporal_split_protocol', 'policy_version': split.POLICY,
                'retrospective': True, 'heldout_blind': False,
                'history_mode': 'progressive_observed_history_frozen_parameters',
                'partition_unit': 'overlap_components_of_project_commit_groups',
                'allocation_rule': 'floor_train_validation_min1_test_remainder_v1',
                'allow_legacy_supervised_history': False,
                'source_sha256': hashlib.sha256(self.fx.database.read_bytes()).hexdigest(),
                'recorded_at': fixtures.stamp(80), 'weights': deepcopy(WEIGHTS), 'minimum_support': deepcopy(MINIMUM)}
        plan.update(changes)
        self.protocol_path.write_text(json.dumps(plan), encoding='utf-8')
        return plan

    def prepare(self): return split.prepare_split(self.fx.database, self.protocol_path)

    def mutate_decision(self, run_id, mutate):
        payload = json.loads(self.db.execute('SELECT payload_json FROM decisions WHERE run_id=?', (run_id,)).fetchone()[0])
        mutate(payload)
        self.db.execute('UPDATE decisions SET payload_json=?,payload_sha256=? WHERE run_id=?',
                        (fixtures.canonical(payload), fixtures.digest(payload), run_id))
        self.db.commit()

    def test_real_sql_split_preserves_progressive_preexecution_features_and_sources(self):
        self.three()
        self.protocol()
        before = self.fx.database.read_bytes(), self.protocol_path.read_bytes()
        result = self.prepare()
        self.assertTrue(result['readiness']['technical_split_valid'])
        self.assertFalse(result['readiness']['training_ready'])
        self.assertFalse(result['readiness']['blind_holdout'])
        self.assertFalse(result['readiness']['model_trained'])
        self.assertEqual({name: result['support'][name]['rows'] for name in WEIGHTS}, {'train': 3, 'validation': 3, 'test': 3})
        test_row = result['partitions']['test'][0]
        self.assertEqual(test_row['features']['history_count'], 2)
        self.assertEqual({d['partition'] for d in test_row['lineage']['history_sources']}, {'train', 'validation'})
        self.assertEqual((self.fx.database.read_bytes(), self.protocol_path.read_bytes()), before)
        self.assertEqual(set(test_row['features']), set(split.FEATURE_NAMES))

    def test_same_partition_received_history_is_permitted_without_model_training(self):
        for index in range(4): self.capture('run' + str(index), index * 20, str(index + 1) * 40)
        self.protocol()
        result = self.prepare()
        train_second = next(r for r in result['partitions']['train'] if r['identity']['run_id'] == 'run1')
        self.assertEqual(train_second['features']['history_count'], 1)
        self.assertEqual(train_second['lineage']['history_sources'][0]['partition'], 'train')
        self.assertTrue(any(r['same_partition_history'] for r in result['history_audit']['rows']))
        self.assertFalse(result['readiness']['model_trained'])

    def test_result_available_exactly_at_target_cutoff_is_excluded_from_history(self):
        self.capture('earlier', -11, 'd' * 40)
        self.three()
        self.protocol()
        result = self.prepare()
        target = next(r for values in result['partitions'].values() for r in values if r['identity']['run_id'] == 'target')
        self.assertEqual(target['features']['history_count'], 0)
        self.assertEqual(target['lineage']['history_sources'], [])

    def test_phase_instrumented_history_is_refused_even_when_target_is_ordinary(self):
        self.capture('diagnostic', -20, 'd' * 40, decision=False,
                     executor_changes={'phase_instrumentation': {'kind': 'phase-agent'}})
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Diagnostic execution contributed'): self.prepare()

    def test_explicit_order_diagnostic_history_is_refused(self):
        self.capture('diagnostic', -20, 'd' * 40, decision=False,
                     executor_changes={'surefire_run_order': 'alphabetical'})
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Diagnostic execution contributed'): self.prepare()

    def command_diagnostic(self, option):
        self.capture('diagnostic', -20, 'd' * 40, decision=False,
                     executor_changes={'command': ['mvn', option, 'test']})
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Diagnostic execution contributed'): self.prepare()

    def test_command_only_order_diagnostic_history_is_refused(self):
        self.command_diagnostic('-Dsurefire.runOrder=alphabetical')

    def test_command_only_agent_diagnostic_history_is_refused(self):
        self.command_diagnostic('-javaagent:diagnostic.jar')

    def test_contributing_history_requires_supervised_execution(self):
        self.capture('older', -20, 'd' * 40, decision=False, executor_changes={'kind': 'manual'})
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'supervised'): self.prepare()

    def test_contributing_history_requires_command_provenance(self):
        self.capture('older', -20, 'd' * 40, decision=False, executor_changes={'command': []})
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'command'): self.prepare()

    def test_legacy_history_requires_explicit_permission_and_remains_disclosed(self):
        self.capture('legacy', -20, 'd' * 40, legacy=True)
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Legacy history'): self.prepare()
        self.protocol(allow_legacy_supervised_history=True)
        result = self.prepare()
        self.assertEqual(result['history_audit']['legacy_supervised_sources_without_explicit_diagnostic_flags'], ['legacy'])
        self.assertFalse(result['history_audit']['legacy_context_is_attestation'])

    def test_histories_from_an_excluded_group_are_not_implicitly_context_only(self):
        self.capture('context-without-decision', -20, 'd' * 40, decision=False)
        self.three()
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'excluded|unassigned'): self.prepare()

    def test_rehashed_but_false_frozen_inventory_is_refused(self):
        self.three()
        def change(payload):
            payload['history_snapshot']['available_run_ids'] = []
            payload['history_sha256'] = fixtures.digest(payload['history_snapshot'])
        self.mutate_decision('last', change)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Frozen history inventory'): self.prepare()

    def test_recorded_feature_aggregate_cannot_be_replaced_by_posthoc_values(self):
        self.three()
        def change(payload): payload['features'][0]['history_count'] = 99
        self.mutate_decision('last', change)
        self.protocol()
        with self.assertRaisesRegex(ValueError, 'Recorded features differ'): self.prepare()

    def test_expected_snapshot_hash_is_required_and_checked(self):
        self.three()
        self.protocol(source_sha256='0' * 64)
        with self.assertRaisesRegex(ValueError, 'SHA-256'): self.prepare()

    def test_protocol_refuses_duplicate_keys_nonfinite_or_unsupported_modes(self):
        self.three()
        original = self.protocol()
        self.protocol_path.write_text('{"schema_version":1,"schema_version":1}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Duplicate JSON key'): split.load_protocol(self.protocol_path)
        self.protocol_path.write_text('{"value":NaN}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Non-finite'): split.load_protocol(self.protocol_path)
        for changes in ({'heldout_blind': True}, {'retrospective': False}, {'history_mode': 'batch_frozen'},
                        {'allow_legacy_supervised_history': 'yes'}, {'recorded_at': '2026-11-08T10:00:00'},
                        {'minimum_support': {'train': {'groups': 0}}}):
            plan = {**original, **changes}
            self.protocol_path.write_text(json.dumps(plan), encoding='utf-8')
            with self.subTest(changes=changes), self.assertRaises(ValueError): split.load_protocol(self.protocol_path)

    def test_cli_writes_exclusively_and_never_overwrites_sources_or_sidecars(self):
        self.three()
        self.protocol()
        output = self.fx.database.parent / 'split.json'
        arguments = ['prepare_temporal_split.py', '--database', str(self.fx.database),
                     '--protocol', str(self.protocol_path), '--output', str(output)]
        before = self.fx.database.read_bytes(), self.protocol_path.read_bytes()
        with patch.object(split.sys, 'argv', arguments), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(split.main(), 0)
            contents = output.read_bytes()
            self.assertEqual(split.main(), 1)
            self.assertEqual(output.read_bytes(), contents)
        for destination in (self.fx.database, self.protocol_path,
                            *(Path(str(self.fx.database) + suffix) for suffix in ('-wal', '-shm', '-journal'))):
            args = arguments[:-1] + [str(destination)]
            with patch.object(split.sys, 'argv', args), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(split.main(), 1)
        self.assertEqual((self.fx.database.read_bytes(), self.protocol_path.read_bytes()), before)
        self.assertTrue(all(not Path(str(self.fx.database) + s).exists() for s in ('-wal', '-shm', '-journal')))


if __name__ == '__main__':
    unittest.main()
