"""Sequential simulations and frozen comparison plans; no Maven is executed."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ml.scripts.collect_prospective import init_registry
from ml.scripts.prospective_features import calculate_features
from ml.scripts import evaluate_comparisons as evaluation


CLASSES = ['example.A', 'example.B', 'example.C']
BASE = datetime(2020, 1, 1, 12, tzinfo=timezone.utc)
BASE_NS = int(BASE.timestamp()) * 1_000_000_000
ORDERS = {
    'selector_declared': [CLASSES[0], CLASSES[1], CLASSES[2]],
    'random_seeded': [CLASSES[2], CLASSES[0], CLASSES[1]],
    'history_failure_first': [CLASSES[1], CLASSES[2], CLASSES[0]],
    'short_history_duration_first': [CLASSES[2], CLASSES[1], CLASSES[0]],
    'changed_name_proximity_first': [CLASSES[1], CLASSES[0], CLASSES[2]],
}


def stamp(seconds):
    return (BASE + timedelta(seconds=seconds)).isoformat()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def outcome(failed=False, duration=1.0):
    return {'failed': failed, 'duration_seconds': duration}


class EvaluateOrderTests(unittest.TestCase):
    def test_original_and_reordered_fictional_example(self):
        outcomes = {'example.A': outcome(duration=6), 'example.B': outcome(True, 1), 'example.C': outcome(duration=3)}
        original = evaluation.evaluate_order(['example.A', 'example.B', 'example.C'], outcomes)
        reordered = evaluation.evaluate_order(['example.B', 'example.A', 'example.C'], outcomes)
        self.assertEqual(original['kind'], 'sequential_simulation')
        self.assertEqual((original['class_count'], original['failed_class_count']), (3, 1))
        self.assertEqual(original['recall_at_k'], {'1': 0.0, '2': 1.0, '3': 1.0})
        self.assertEqual(original['first_failing_class_rank'], 2)
        self.assertEqual(original['reported_duration_prefix_to_first_failure_seconds'], 7)
        self.assertEqual(reordered['first_failing_class_rank'], 1)
        self.assertEqual(reordered['reported_duration_prefix_to_first_failure_seconds'], 1)

    def test_recall_denominator_counts_failed_classes(self):
        outcomes = {'example.A': outcome(), 'example.B': outcome(True), 'example.C': outcome(), 'example.D': outcome(True)}
        result = evaluation.evaluate_order(['example.A', 'example.D', 'example.B', 'example.C'], outcomes)
        self.assertEqual(result['failed_class_count'], 2)
        self.assertEqual(result['recall_at_k'], {'1': 0.0, '2': 0.5, '3': 1.0, '4': 1.0})
        self.assertEqual(result['first_failing_class_rank'], 2)

    def test_no_failure_has_unknown_recall_and_no_first_failure(self):
        result = evaluation.evaluate_order(['example.A', 'example.B'], {'example.A': outcome(duration=None), 'example.B': outcome(duration=0)})
        self.assertEqual(result['failed_class_count'], 0)
        self.assertEqual(result['recall_at_k'], {'1': None, '2': None})
        self.assertIsNone(result['first_failing_class_rank'])
        self.assertIsNone(result['reported_duration_prefix_to_first_failure_seconds'])

    def test_single_failed_class_with_zero_duration(self):
        result = evaluation.evaluate_order(['example.A'], {'example.A': outcome(True, 0.0)})
        self.assertEqual(result['recall_at_k'], {'1': 1.0})
        self.assertEqual(result['first_failing_class_rank'], 1)
        self.assertEqual(result['reported_duration_prefix_to_first_failure_seconds'], 0.0)

    def test_unknown_duration_before_or_at_failure_makes_prefix_unknown(self):
        for durations in ((None, 2), (2, None)):
            with self.subTest(durations=durations):
                result = evaluation.evaluate_order(['example.A', 'example.B'], {'example.A': outcome(duration=durations[0]),
                                                                               'example.B': outcome(True, durations[1])})
                self.assertEqual(result['first_failing_class_rank'], 2)
                self.assertIsNone(result['reported_duration_prefix_to_first_failure_seconds'])
                self.assertEqual(result['recall_at_k'], {'1': 0.0, '2': 1.0})

    def test_unknown_duration_after_failure_does_not_poison_prefix(self):
        result = evaluation.evaluate_order(['example.A', 'example.B', 'example.C'],
                                           {'example.A': outcome(duration=0), 'example.B': outcome(True, 2), 'example.C': outcome(duration=None)})
        self.assertEqual(result['reported_duration_prefix_to_first_failure_seconds'], 2)

    def test_zero_duration_before_failure_is_known(self):
        result = evaluation.evaluate_order(['example.A', 'example.B'], {'example.A': outcome(duration=0), 'example.B': outcome(True, 0)})
        self.assertEqual(result['reported_duration_prefix_to_first_failure_seconds'], 0)

    def test_overflowing_duration_prefix_is_unknown_without_losing_rank(self):
        result = evaluation.evaluate_order(['example.A', 'example.B'],
                                           {'example.A': outcome(duration=1e308), 'example.B': outcome(True, 1e308)})
        self.assertIsNone(result['reported_duration_prefix_to_first_failure_seconds'])
        self.assertEqual(result['first_failing_class_rank'], 2)
        self.assertEqual(result['recall_at_k'], {'1': 0.0, '2': 1.0})

    def test_inexact_and_duplicate_permutations_are_refused(self):
        outcomes = {'example.A': outcome(), 'example.B': outcome(True)}
        for order in ([], ['example.A'], ['example.A', 'example.A'], ['example.A', 'example.B', 'example.C'],
                      ['example.A', 'example.C'], ['example.A', None], 'example.A'):
            with self.subTest(order=order), self.assertRaises(ValueError):
                evaluation.evaluate_order(order, outcomes)

    def test_invalid_outcomes_are_refused(self):
        invalid = (None, [], {'example.A': None}, {'example.A': {}}, {'example.A': {'failed': False}},
                   {'example.A': {'failed': True}}, {'example.A': outcome(1)}, {'example.A': outcome('false')},
                   {'example.A': outcome(duration=-1)}, {'example.A': outcome(duration=float('nan'))},
                   {'example.A': outcome(duration=float('inf'))}, {'example.A': outcome(duration=True)},
                   {'example.A': outcome(duration='1.0')})
        for outcomes in invalid:
            with self.subTest(outcomes=outcomes), self.assertRaises(ValueError):
                evaluation.evaluate_order(['example.A'], outcomes)

    def test_input_order_and_outcomes_are_not_mutated(self):
        order = ['example.B', 'example.A']
        outcomes = {'example.A': outcome(duration=1), 'example.B': outcome(True, 2)}
        before = canonical({'order': order, 'outcomes': outcomes})
        evaluation.evaluate_order(order, outcomes)
        self.assertEqual(canonical({'order': order, 'outcomes': outcomes}), before)


class EvaluateRunTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='comparison-evaluation-')
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'registry.sqlite'
        init_registry(self.database)
        self.connection = sqlite3.connect(self.database)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute('PRAGMA foreign_keys=ON')
        self.addCleanup(self.connection.close)
        self.connection.execute(
            'INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,'
            'baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
            ('target', 'example@demo', str(Path(temporary.name) / 'repository'), 'a' * 40,
             'b' * 64, '{}', '{}', stamp(0), BASE_NS, 'begun'))
        self.connection.execute(
            'CREATE TABLE decisions(run_id TEXT PRIMARY KEY REFERENCES runs(run_id),schema_version INTEGER NOT NULL,'
            'recorded_at TEXT NOT NULL,recorded_at_ns INTEGER NOT NULL,policy_version TEXT NOT NULL,'
            'payload_json TEXT NOT NULL,payload_sha256 TEXT NOT NULL)')
        self.connection.commit()

    def decision(self, *, with_plan=True, mutate=None, recorded_seconds=1):
        payload = calculate_features(self.connection, 'target', CLASSES)
        payload.update({'kind': 'pre_execution_feature_snapshot', 'recorded_at': stamp(recorded_seconds),
                        'recorded_at_ns': BASE_NS + recorded_seconds * 1_000_000_000,
                        'history_read_started_at': stamp(recorded_seconds),
                        'history_read_completed_at': stamp(recorded_seconds),
                        'candidate_population_source': 'explicit_pre_execution_selector',
                        'requested_selector_order': list(CLASSES),
                        'ordering_meaning': 'selector declaration only; Surefire execution order is not controlled'})
        if with_plan:
            change = {'base_sha': 'c' * 40, 'head_sha': 'a' * 40,
                      'base_meaning': 'exact_first_parent', 'files': []}
            change['snapshot_sha256'] = digest(change)
            payload['comparison_plan'] = {
                'policy_version': 'local-comparison-plan-v1', 'seed': 20261101,
                'change': change,
                'class_change_features': [],
                'orders': {key: list(order) for key, order in ORDERS.items()},
                'ordering_applied': False, 'model_used': False,
            }
        if mutate is not None:
            mutate(payload)
        self.connection.execute('INSERT INTO decisions VALUES(?,?,?,?,?,?,?)',
                                ('target', 1, stamp(recorded_seconds), BASE_NS + recorded_seconds * 1_000_000_000,
                                 payload['policy_version'], canonical(payload), digest(payload)))
        self.connection.commit()
        return payload

    def finish(self, *, classes=None, failures=None, skipped=(), durations=None, state='finished_with_reports',
               surefire_run_order=None, phase_instrumentation=None):
        classes = list(CLASSES) if classes is None else classes
        failures = {CLASSES[1]} if failures is None else set(failures)
        durations = {} if durations is None else durations
        if classes:
            report = self.connection.execute(
                'INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,source_mtime_ns,'
                'archive_relative_path) VALUES(?,?,?,?,?,?,?)',
                ('target', 0, 'target/surefire-reports/TEST-fixture.xml', 'd' * 64, 42,
                 BASE_NS + 9_000_000_000, 'reports/target/TEST-fixture.xml'))
            for suite_index, classname in enumerate(classes):
                is_skipped = classname in skipped
                is_failed = classname in failures and not is_skipped
                duration = durations.get(classname, 1.0)
                self.connection.execute(
                    'INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,'
                    'skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)',
                    (report.lastrowid, suite_index, classname, 1, int(is_failed), 0, int(is_skipped),
                     duration, canonical([{'name': 'one', 'status': 'skipped' if is_skipped else 'failure' if is_failed else 'no_failure_reported',
                                           'duration_seconds': duration}])))
        executor = {'kind': 'supervised_local_process'}
        if surefire_run_order is not None:
            executor['surefire_run_order'] = surefire_run_order
        if phase_instrumentation is not None:
            executor['phase_instrumentation'] = phase_instrumentation
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)',
                                ('target', 'executor', canonical(executor)))
        self.connection.execute('INSERT INTO provenance VALUES(?,?,?)',
                                ('target', 'process_exit', canonical({'started_at': stamp(3), 'ended_at': stamp(9), 'exit_code': 0})))
        self.connection.execute(
            'UPDATE runs SET state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,'
            'report_count=?,observation_count=? WHERE run_id=?',
            (state, 0, stamp(10), stamp(11), int(bool(classes)), len(classes), 'target'))
        self.connection.commit()

    def evaluate(self):
        return evaluation.evaluate_run(self.connection, 'target')

    def assert_not_evaluated(self, result, **expected_coverage):
        self.assertEqual(result['status'], 'not_evaluable')
        self.assertFalse(result.get('metrics'))
        for key, value in expected_coverage.items():
            self.assertEqual(result['coverage'][key], value, key)

    def test_complete_coverage_evaluates_only_the_five_frozen_orders(self):
        self.decision()
        self.finish()
        before = list(self.connection.iterdump())
        result = self.evaluate()
        self.assertEqual(result['status'], 'evaluated')
        self.assertEqual(set(result['metrics']), set(ORDERS))
        self.assertFalse(result['ordering_applied'])
        self.assertFalse(result['model_used'])
        outcomes = {name: outcome(name == CLASSES[1]) for name in CLASSES}
        for key, order in ORDERS.items():
            self.assertEqual(result['metrics'][key], evaluation.evaluate_order(order, outcomes))
        self.assertEqual(result['metrics']['random_seeded']['first_failing_class_rank'], 3)
        self.assertEqual(result['metrics']['history_failure_first']['first_failing_class_rank'], 1)
        self.assertEqual(list(self.connection.iterdump()), before)

    def test_missing_class_blocks_all_metrics(self):
        self.decision()
        self.finish(classes=[CLASSES[0], CLASSES[2]])
        self.assert_not_evaluated(self.evaluate(), missing=[CLASSES[1]], unexpected=[], repeated=[], all_skipped=[])

    def test_explicit_surefire_order_control_is_outside_unapplied_order_simulator(self):
        self.decision()
        self.finish(surefire_run_order='reversealphabetical')
        result = self.evaluate()
        self.assert_not_evaluated(result)
        self.assertEqual(result['reason'], 'explicit_surefire_order_control')
        self.assertEqual(result['surefire_run_order_requested'], 'reversealphabetical')
        self.assertIsNone(result['ordering_applied'])

    def test_phase_instrumentation_cannot_be_presented_as_an_ordinary_simulation(self):
        self.decision()
        self.finish(phase_instrumentation={'kind': 'jvm_phase_agent'})
        result = self.evaluate()
        self.assert_not_evaluated(result)
        self.assertEqual(result['reason'], 'phase_instrumented_diagnostic')
        self.assertIsNone(result['ordering_applied'])

    def test_unexpected_class_is_not_silently_discarded(self):
        self.decision()
        self.finish(classes=CLASSES + ['example.Extra'])
        self.assert_not_evaluated(self.evaluate(), missing=[], unexpected=['example.Extra'], repeated=[], all_skipped=[])

    def test_repeated_class_is_not_collapsed_even_if_outcomes_agree(self):
        self.decision()
        self.finish(classes=CLASSES + [CLASSES[0]])
        self.assert_not_evaluated(self.evaluate(), missing=[], unexpected=[], repeated=[CLASSES[0]], all_skipped=[])

    def test_all_skipped_class_blocks_metrics_instead_of_becoming_success(self):
        self.decision()
        self.finish(skipped=[CLASSES[0]])
        self.assert_not_evaluated(self.evaluate(), missing=[], unexpected=[], repeated=[], all_skipped=[CLASSES[0]])

    def test_coverage_reports_all_independent_problems_together(self):
        self.decision()
        self.finish(classes=[CLASSES[0], CLASSES[0], CLASSES[1], 'example.Extra'], skipped=[CLASSES[1]])
        self.assert_not_evaluated(self.evaluate(), missing=[CLASSES[2]], unexpected=['example.Extra'],
                                  repeated=[CLASSES[0]], all_skipped=[CLASSES[1]])

    def test_old_feature_only_decision_is_not_retroactively_given_a_plan(self):
        self.decision(with_plan=False)
        self.finish()
        result = self.evaluate()
        self.assert_not_evaluated(result)
        self.assertEqual(result['reason'], 'no_pre_execution_comparison_plan')

    def test_complete_no_failure_run_has_no_invented_perfect_recall(self):
        self.decision()
        self.finish(failures=[])
        result = self.evaluate()
        self.assertEqual(result['status'], 'evaluated')
        for metric in result['metrics'].values():
            self.assertEqual(metric['failed_class_count'], 0)
            self.assertTrue(all(value is None for value in metric['recall_at_k'].values()))
            self.assertIsNone(metric['first_failing_class_rank'])

    def test_unknown_duration_changes_prefix_but_not_recall_or_rank(self):
        self.decision()
        self.finish(durations={CLASSES[0]: None, CLASSES[1]: 0.0})
        result = self.evaluate()
        declared = result['metrics']['selector_declared']
        first_failure = result['metrics']['history_failure_first']
        self.assertEqual(declared['first_failing_class_rank'], 2)
        self.assertIsNone(declared['reported_duration_prefix_to_first_failure_seconds'])
        self.assertEqual(first_failure['reported_duration_prefix_to_first_failure_seconds'], 0)
        self.assertEqual(declared['recall_at_k'], {'1': 0.0, '2': 1.0, '3': 1.0})

    def test_corrupt_payload_hash_is_refused(self):
        self.decision()
        self.connection.execute("UPDATE decisions SET payload_sha256=? WHERE run_id='target'", ('0' * 64,))
        self.connection.commit()
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_hash_valid_plan_with_invalid_permutation_is_refused(self):
        def mutate(payload):
            payload['comparison_plan']['orders']['random_seeded'] = [CLASSES[0]] * 3
        self.decision(mutate=mutate)
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_hash_valid_plan_with_wrong_order_names_is_refused(self):
        def mutate(payload):
            payload['comparison_plan']['orders']['after_the_fact'] = payload['comparison_plan']['orders'].pop('random_seeded')
        self.decision(mutate=mutate)
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_valid_outer_hash_does_not_hide_corrupt_change_snapshot_hash(self):
        def mutate(payload):
            payload['comparison_plan']['change']['snapshot_sha256'] = '0' * 64
        payload = self.decision(mutate=mutate)
        self.assertEqual(self.connection.execute('SELECT payload_sha256 FROM decisions').fetchone()[0], digest(payload))
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_change_head_mismatch_is_refused_with_valid_inner_and_outer_hashes(self):
        def mutate(payload):
            change = payload['comparison_plan']['change']
            change['head_sha'] = 'f' * 40
            change['snapshot_sha256'] = digest({key: value for key, value in change.items()
                                                if key != 'snapshot_sha256'})
        payload = self.decision(mutate=mutate)
        change = payload['comparison_plan']['change']
        self.assertEqual(change['snapshot_sha256'], digest({key: value for key, value in change.items()
                                                           if key != 'snapshot_sha256'}))
        self.assertEqual(self.connection.execute('SELECT payload_sha256 FROM decisions').fetchone()[0], digest(payload))
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_decision_at_process_start_is_not_pre_execution(self):
        self.decision(recorded_seconds=3)
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_payload_head_must_match_the_captured_run(self):
        self.decision(mutate=lambda payload: payload['target'].update({'head_sha': 'f' * 40}))
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_payload_cutoff_cannot_be_moved_forward(self):
        def mutate(payload):
            payload['cutoff'] = stamp(2)
            payload['cutoff_ns'] = BASE_NS + 2_000_000_000
        self.decision(mutate=mutate)
        self.finish()
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_missing_target_run_is_refused(self):
        with self.assertRaises(ValueError):
            evaluation.evaluate_run(self.connection, 'missing')

    def test_unfinished_run_with_valid_plan_is_not_evaluated(self):
        self.decision()
        result = self.evaluate()
        self.assert_not_evaluated(result)
        self.assertEqual(result['reason'], 'run_not_finished_with_reports')


if __name__ == '__main__':
    unittest.main()
