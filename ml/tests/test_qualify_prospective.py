"""Qualification fixtures are SQL only; no project or Maven execution."""
from contextlib import redirect_stdout,redirect_stderr
import hashlib
import io
import json
import unittest
from unittest.mock import patch

from ml.scripts import qualify_prospective as qualification
from ml.tests import test_evaluate_comparisons as fixtures


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixtures.EvaluateRunTests('test_complete_coverage_evaluates_only_the_five_frozen_orders')
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()

    def decision(self,**kwargs):
        def changes(payload):
            payload['comparison_plan']['class_change_features']=[{'classname':name,'name_proximity_score':0.0} for name in fixtures.CLASSES]
        return self.fx.decision(mutate=changes,**kwargs)

    def read(self): return qualification.qualify_snapshot(self.fx.database)

    def test_complete_recorded_population_is_prepared_but_not_training_ready(self):
        self.decision()
        self.fx.finish()
        before=self.fx.database.read_bytes()
        result=self.read()
        self.assertEqual(result['counts']['eligible_class_rows'],3)
        self.assertEqual([r['observed_failure_label'] for r in result['records']],[0,1,0])
        self.assertFalse(result['readiness']['training_ready'])
        self.assertFalse(result['readiness']['partitions_created'])
        self.assertEqual(before,self.fx.database.read_bytes())

    def test_outcomes_without_a_decision_remain_visible_with_exclusion_reason(self):
        self.fx.finish()
        rows=self.read()['records']
        self.assertEqual([r['observed_failure_label'] for r in rows],[0,1,0])
        self.assertTrue(all('no_pre_execution_decision' in r['reasons'] for r in rows))
        self.assertTrue(all(r['features'] is None for r in rows))

    def test_feature_only_snapshot_is_preserved_but_lacks_a_common_change_plan(self):
        self.fx.decision(with_plan=False)
        self.fx.finish()
        rows=self.read()['records']
        self.assertTrue(all(r['features'] is not None for r in rows))
        self.assertTrue(all(not r['eligible_for_future_dataset'] for r in rows))
        self.assertTrue(all('no_pre_execution_change_plan' in r['reasons'] for r in rows))

    def test_explicit_order_is_diagnostic_and_cannot_supply_dataset_rows(self):
        self.decision()
        self.fx.finish(surefire_run_order='reversealphabetical')
        rows=self.read()['records']
        self.assertTrue(all('diagnostic_execution' in r['reasons'] for r in rows))
        self.assertTrue(all(not r['eligible_for_future_dataset'] for r in rows))
        self.assertEqual(rows[1]['observed_failure_label'],1)

    def test_skipped_and_repeated_classes_have_unknown_labels(self):
        self.decision()
        self.fx.finish(classes=[fixtures.CLASSES[0],fixtures.CLASSES[0],fixtures.CLASSES[1],fixtures.CLASSES[2]],skipped=[fixtures.CLASSES[1]])
        rows={r['classname']:r for r in self.read()['records']}
        self.assertIsNone(rows[fixtures.CLASSES[0]]['observed_failure_label'])
        self.assertIsNone(rows[fixtures.CLASSES[1]]['observed_failure_label'])
        self.assertIn('repeated_class_in_run',rows[fixtures.CLASSES[0]]['reasons'])
        self.assertIn('all_methods_skipped',rows[fixtures.CLASSES[1]]['reasons'])
        self.assertEqual(rows[fixtures.CLASSES[2]]['observed_failure_label'],0)
        self.assertFalse(rows[fixtures.CLASSES[2]]['eligible_for_future_dataset'])

    def test_late_decision_and_corrupt_hash_are_refused(self):
        self.decision(recorded_seconds=4)
        self.fx.finish()
        with self.assertRaises(ValueError): self.read()
        self.fx.connection.execute("UPDATE decisions SET payload_sha256=?",('0'*64,))
        self.fx.connection.commit()
        with self.assertRaisesRegex(ValueError,'hash'): self.read()

    def test_feature_only_decision_still_requires_actual_pre_execution_timing(self):
        self.fx.decision(with_plan=False,recorded_seconds=4)
        self.fx.finish()
        with self.assertRaisesRegex(ValueError,'before execution'): self.read()

    def test_unavailable_history_is_refused_even_with_matching_hash(self):
        def mutate(payload):
            target=payload['target']
            payload['history_snapshot']['runs']=[{'project':target['project'],'repository':target['repository'],
                                                  'observed_available_at':fixtures.stamp(0)}]
            payload['history_sha256']=fixtures.digest(payload['history_snapshot'])
        self.fx.decision(with_plan=False,mutate=mutate)
        self.fx.finish()
        with self.assertRaisesRegex(ValueError,'History'): self.read()

    def additional_run(self,run_id,project='example@demo'):
        db=self.fx.connection
        db.execute('INSERT INTO runs(run_id,project,repository,head_sha,pom_sha256,untracked_json,baseline_reports_json,begun_at,begun_at_ns,state) VALUES(?,?,?,?,?,?,?,?,?,?)',
                   (run_id,project,'different-clone','a'*40,'b'*64,'{}','{}',fixtures.stamp(20),fixtures.BASE_NS+20_000_000_000,'begun'))
        report=db.execute('INSERT INTO run_reports(run_id,ordinal,source_relative_path,sha256,bytes,source_mtime_ns,archive_relative_path) VALUES(?,?,?,?,?,?,?)',
                          (run_id,0,'target/surefire-reports/f.xml','d'*64,1,fixtures.BASE_NS+22_000_000_000,run_id+'.xml'))
        db.execute('INSERT INTO observations(report_id,suite_index,classname,testcase_count,failures,errors,skipped,duration_seconds,testcases_json) VALUES(?,?,?,?,?,?,?,?,?)',
                   (report.lastrowid,0,'example.A',1,0,0,0,0.1,'[]'))
        db.execute('UPDATE runs SET state=?,exit_code=?,completion_declared_at=?,observed_available_at=?,report_count=1,observation_count=1 WHERE run_id=?',
                   ('finished_with_reports',0,fixtures.stamp(23),fixtures.stamp(24),run_id))
        db.commit()

    def test_same_project_commit_repeats_across_clones_share_one_temporal_group(self):
        self.decision()
        self.fx.finish()
        self.additional_run('other-clone')
        result=self.read()
        self.assertEqual(result['counts']['project_commit_groups'],1)
        self.assertEqual(result['temporal_groups'][0]['run_ids'],['other-clone','target'])
        self.assertEqual(result['temporal_groups'][0]['last_available'],fixtures.stamp(24))
        self.assertEqual(result['counts']['eligible_class_rows'],3)

    def test_identical_sha_in_different_projects_is_not_one_group(self):
        self.fx.finish()
        self.additional_run('other-project',project='another@project')
        result=self.read()
        self.assertEqual(result['counts']['project_commit_groups'],2)
        self.assertEqual(result['counts']['projects'],2)

    def test_expected_source_hash_and_exclusive_output_are_enforced(self):
        self.fx.finish()
        with self.assertRaises(ValueError): qualification.qualify_snapshot(self.fx.database,'0'*64)
        output=self.fx.database.parent/'qualification.json'
        arguments=['qualify_prospective.py','--database',str(self.fx.database),'--output',str(output)]
        with patch.object(qualification.sys,'argv',arguments),redirect_stdout(io.StringIO()),redirect_stderr(io.StringIO()):
            self.assertEqual(qualification.main(),0)
            before=output.read_bytes()
            self.assertEqual(qualification.main(),1)
            self.assertEqual(before,output.read_bytes())


if __name__=='__main__': unittest.main()
