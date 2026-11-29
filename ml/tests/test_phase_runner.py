"""Phase-agent orchestration uses a fake Maven and isolated files only."""
import hashlib
import json
import os
import unittest
from unittest.mock import patch

from ml.scripts import run_maven_capture as runner
from ml.tests import test_run_maven_capture as fixtures


class PhaseRunnerTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.MavenCaptureTests('test_lifecycle_preserves_failure_results_with_zero_process_exit')
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.agent = self.fixture.root / 'timing agent.jar'
        self.agent.write_bytes(b'fixture agent, no JVM launched')
        self.events = self.fixture.root / 'phase events'

    def capture(self, **kwargs):
        return self.fixture.capture(phase_agent=self.agent, phase_events_dir=self.events, **kwargs)

    def test_child_injection_is_quoted_preserves_parent_and_records_evidence(self):
        self.fixture.fake_python.write_text("import json,os\nprint(json.dumps({'options':os.environ.get('JAVA_TOOL_OPTIONS')}),flush=True)\n" +
                                           self.fixture.fake_python.read_text(encoding='utf-8'), encoding='utf-8')
        with patch.dict(os.environ, {'JAVA_TOOL_OPTIONS':'-Dfixture.keep=true'}):
            parent=os.environ.copy()
            with patch.object(runner, '_versions', return_value={'fixture':'versions'}) as versions:
                result=self.capture(java_max_heap_mb=512)
            self.assertEqual(parent,os.environ.copy())
        expected='-Dfixture.keep=true -Xmx512m "-javaagent:'+self.agent.resolve().as_posix()+'='+self.events.resolve().as_posix()+'"'
        self.assertEqual(versions.call_args.args[3]['JAVA_TOOL_OPTIONS'], expected)
        self.assertEqual(result['status'],'collected')
        log=self.fixture.assert_recorded(result)
        self.assertEqual(json.loads(log.splitlines()[0])['options'], expected)
        self.assertTrue(self.events.is_dir())
        evidence=result['phase_instrumentation']
        self.assertEqual(evidence['agent_sha256'],hashlib.sha256(self.agent.read_bytes()).hexdigest())
        executor=json.loads(self.fixture.query("SELECT value_json FROM provenance WHERE key='executor'")[0]['value_json'])
        self.assertEqual(executor['phase_instrumentation'],evidence)

    def test_incomplete_existing_or_internal_outputs_fail_before_probes_or_logs(self):
        existing=self.fixture.root/'existing'
        existing.mkdir()
        cases=[(None,self.events),(self.agent,None),(self.agent,existing),
               (self.agent,self.fixture.repository/'events'),(self.agent,self.fixture.root/'data/raw/events')]
        for agent,events in cases:
            with self.subTest(agent=agent,events=events), patch.object(runner,'ROOT',self.fixture.root), \
                 patch.object(runner,'_versions') as versions, self.assertRaises(ValueError):
                self.fixture.capture(phase_agent=agent,phase_events_dir=events)
            versions.assert_not_called()
            self.assertFalse(self.fixture.output.exists())
        self.assertEqual(self.fixture.query('SELECT * FROM runs'),[])

    def test_feature_journal_is_incompatible_with_instrumentation(self):
        with patch.object(runner,'_versions') as versions, self.assertRaises(ValueError):
            self.capture(record_decision=True,tests='example.A,example.B')
        versions.assert_not_called()
        self.assertFalse(self.fixture.output.exists())

    def test_agent_mutation_during_probes_prevents_begin(self):
        def versions(*args):
            self.agent.write_bytes(b'changed')
            return {'fixture':'versions'}
        with patch.object(runner,'_versions',side_effect=versions), patch.object(runner,'_spawn') as spawn:
            result=self.capture()
        spawn.assert_not_called()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(self.fixture.query('SELECT * FROM runs'),[])
        self.assertIn('changed',result['error']['message'])

    def test_agent_mutation_after_process_prevents_report_import(self):
        real_wait=runner._wait_for_process
        def wait(*args):
            code=real_wait(*args)
            self.agent.write_bytes(b'changed after test process')
            return code
        with patch.object(runner,'_wait_for_process',side_effect=wait):
            result=self.capture()
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['collector']['state'],'aborted')
        self.assertEqual(self.fixture.query('SELECT * FROM observations'),[])
        self.assertIsNotNone(result['process_ended_at'])

    def test_default_capture_does_not_create_an_instrumentation_context(self):
        result=self.fixture.capture()
        self.assertIsNone(result['phase_instrumentation'])
        self.assertFalse(self.events.exists())

    def test_cli_forwards_both_phase_paths(self):
        args=['run_maven_capture.py','--repository',str(self.fixture.repository),'--project','example@demo','--run-id','run-1',
              '--phase-agent',str(self.agent),'--phase-events-dir',str(self.events)]
        with patch.object(runner.sys,'argv',args),patch.object(runner,'run_maven_capture',return_value={'runner_exit_code':0}) as capture,patch('builtins.print'):
            self.assertEqual(runner.main(),0)
        self.assertEqual(capture.call_args.kwargs['phase_agent'],self.agent)
        self.assertEqual(capture.call_args.kwargs['phase_events_dir'],self.events)


if __name__=='__main__':
    unittest.main()
