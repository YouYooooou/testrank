import json
import unittest
from unittest.mock import patch
from ml.scripts import run_maven_capture as runner
from ml.tests import test_run_maven_capture as fixtures


class ForkCountTests(unittest.TestCase):
    def setUp(self):
        self.fx=fixtures.MavenCaptureTests('test_lifecycle_preserves_failure_results_with_zero_process_exit')
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()

    def test_in_process_option_is_recorded_without_changing_sources_or_selector(self):
        before=(self.fx.repository/'pom.xml').read_bytes()
        result=self.fx.capture(tests='example.A,example.B',record_decision=True,surefire_fork_count=0)
        self.assertEqual(result['status'],'collected')
        self.assertEqual(result['command'][-1],'-DforkCount=0')
        self.assertEqual(result['surefire_fork_count'],0)
        executor=json.loads(self.fx.query("SELECT value_json FROM provenance WHERE key='executor'")[0]['value_json'])
        self.assertEqual(executor['surefire_fork_count'],0)
        self.assertEqual(before,(self.fx.repository/'pom.xml').read_bytes())
        self.assertIsNotNone(result['decision'])

    def test_invalid_values_are_refused_before_output_or_process(self):
        for value in (True,False,-1,2,0.0,'0',[],{}):
            with self.subTest(value=value),patch.object(runner,'_versions') as versions,self.assertRaises(ValueError):
                self.fx.capture(surefire_fork_count=value)
            versions.assert_not_called()
            self.assertFalse(self.fx.output.exists())

    def test_default_command_has_no_override(self):
        result=self.fx.capture()
        self.assertIsNone(result['surefire_fork_count'])
        self.assertFalse(any(arg.startswith('-DforkCount=') for arg in result['command']))

    def test_cli_forwards_explicit_one_fork(self):
        args=['run_maven_capture.py','--repository',str(self.fx.repository),'--project','example@demo','--run-id','run-1','--surefire-fork-count','1']
        with patch.object(runner.sys,'argv',args),patch.object(runner,'run_maven_capture',return_value={'runner_exit_code':0}) as capture,patch('builtins.print'):
            self.assertEqual(runner.main(),0)
        self.assertEqual(capture.call_args.kwargs['surefire_fork_count'],1)


if __name__=='__main__': unittest.main()
