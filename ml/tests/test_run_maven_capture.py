"""Supervision tests use temporary Git repositories and a fake Maven only."""

from contextlib import closing
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from ml.scripts.collect_prospective import finish_run, init_registry
from ml.scripts import run_maven_capture as runner

PROBE_VERSIONS = runner._versions


FAKE_MAVEN = r'''
import json, os, pathlib, subprocess, sys, time
if '--version' in sys.argv:
    print('Picked up JAVA_TOOL_OPTIONS: not-public-fixture-value')
    print('Apache Maven 3.9.10 fixture')
    sys.exit(0)
mode = pathlib.Path(__file__).with_suffix('.mode').read_text().strip()
print(json.dumps({'arguments': sys.argv[1:], 'java_home': os.environ.get('JAVA_HOME'),
                  'path_first': os.environ.get('PATH', '').split(os.pathsep)[0]}), flush=True)
target = pathlib.Path('target')
target.mkdir(exist_ok=True)
if mode == 'sleep':
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])
    (target / 'child-pids.json').write_text(json.dumps([os.getpid(), child.pid]))
    time.sleep(120)
    sys.exit(0)
if mode in ('nonzero_empty', 'empty_success'):
    sys.exit(7 if mode == 'nonzero_empty' else 0)
reports = target / 'surefire-reports'
reports.mkdir(exist_ok=True)
if mode == 'bad_xml':
    xml = '<testsuite>'
else:
    xml = '<testsuite tests="2" failures="1" errors="0" skipped="0">' \
          '<testcase classname="example.A" name="one" time="0.1"/>' \
          '<testcase classname="example.B" name="two" time="0.2"><failure/></testcase></testsuite>'
(reports / 'TEST-fixture.xml').write_text(xml)
print('Fake test process completed.', flush=True)
'''


def alive(pid):
    if os.name == 'nt':
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
        kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
        kernel.CloseHandle.argtypes = [ctypes.c_void_p]
        handle = kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        stat = Path(f'/proc/{pid}/stat')
        return not (stat.exists() and stat.read_text().split()[2] == 'Z')
    except ProcessLookupError:
        return False


class MavenCaptureTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='runner fixture ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repository = self.root / 'maven repository'
        self.repository.mkdir()
        (self.repository / 'pom.xml').write_text('<project/>\n', encoding='utf-8')
        (self.repository / '.gitignore').write_text('target/\n', encoding='utf-8')
        (self.repository / 'Test.java').write_text('class Test {}\n', encoding='utf-8')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Runner Test', '-c', 'user.email=runner@example.invalid',
                 'commit', '-qm', 'temporary fixture')
        self.database = self.root / 'registry.sqlite'
        init_registry(self.database)
        self.output = self.root / 'logs'
        self.fake_python = self.root / 'fake_maven.py'
        self.fake_python.write_text(FAKE_MAVEN, encoding='utf-8')
        self.mode = self.fake_python.with_suffix('.mode')
        self.mode.write_text('good', encoding='utf-8')
        self.maven = self.root / ('fake maven.cmd' if os.name == 'nt' else 'fake maven')
        if os.name == 'nt':
            self.maven.write_text(f'@echo off\n"{sys.executable}" "{self.fake_python}" %*\nexit /b %errorlevel%\n')
        else:
            self.maven.write_text('#!/bin/sh\nexec ' + shlex.quote(sys.executable) + ' ' + shlex.quote(str(self.fake_python)) + ' "$@"\n')
            self.maven.chmod(0o755)
        self.version_patch = patch.object(runner, '_versions', return_value={'fixture': 'public versions'})
        self.version_patch.start()
        self.addCleanup(self.version_patch.stop)

    def git(self, *arguments):
        subprocess.run(['git', '-C', str(self.repository), *arguments], check=True, capture_output=True)

    def query(self, sql, parameters=()):
        with closing(sqlite3.connect(self.database)) as database:
            database.row_factory = sqlite3.Row
            return [dict(row) for row in database.execute(sql, parameters)]

    def capture(self, **kwargs):
        options = dict(maven=self.maven, output_dir=self.output)
        options.update(kwargs)
        return runner.run_maven_capture(self.database, self.repository, 'example@demo', 'run-1', **options)

    def assert_recorded(self, result):
        self.assertEqual(json.loads((self.output / 'run-1.json').read_text(encoding='utf-8')), result)
        data = (self.output / 'run-1.maven.log').read_bytes()
        self.assertEqual(result['log']['sha256'], hashlib.sha256(data).hexdigest())
        self.assertEqual(result['log']['bytes'], len(data))
        return data

    def test_before_test_observes_stored_decision_before_launch(self):
        base = subprocess.check_output(["git", "-C", str(self.repository), "rev-parse", "HEAD"], text=True).strip()
        self.git("-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid",
                 "commit", "--allow-empty", "-qm", "next fixture")
        recorded = []

        def before_test(decision):
            self.assertEqual(self.query("SELECT payload_sha256 FROM decisions"), [
                {"payload_sha256": decision["payload_sha256"]}])
            self.assertFalse(self.query("SELECT 1 FROM provenance WHERE key='executor'"))
            self.assertFalse((self.repository / "target").exists())
            recorded.append(decision["run_id"])

        result = self.capture(tests="example.A,example.B", record_decision=True, change_base=base,
                              before_test=before_test)
        self.assertEqual(result["status"], "collected")
        self.assertEqual(recorded, ["run-1"])

    def test_before_test_failure_prevents_maven_launch(self):
        base = subprocess.check_output(["git", "-C", str(self.repository), "rev-parse", "HEAD"], text=True).strip()
        self.git("-c", "user.name=Runner Test", "-c", "user.email=runner@example.invalid",
                 "commit", "--allow-empty", "-qm", "next fixture")
        callback = Mock(side_effect=OSError("model receipt could not be saved"))
        with patch.object(runner, "_spawn") as spawn:
            result = self.capture(tests="example.A,example.B", record_decision=True, change_base=base,
                                  before_test=callback)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["collector"]["state"], "aborted")
        spawn.assert_not_called()
        callback.assert_called_once()

    def test_automatic_selection_reference_reaches_sealed_decision(self):
        manifest = self.root / 'discovery.json'
        document = {'kind': 'automatic_junit4_bytecode_discovery',
                    'policy_version': 'junit4-default-surefire-discovery-v1',
                    'candidate_classes': ['example.A', 'example.B']}
        manifest.write_text(json.dumps(document), encoding='utf-8')
        selection = {**document, 'manifest_path': str(manifest),
                     'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}
        result = self.capture(tests='example.A,example.B', record_decision=True, candidate_selection=selection)
        self.assertEqual(result['status'], 'collected')
        self.assertEqual(result['decision']['payload']['candidate_selection'], selection)
        self.assertEqual(result['decision']['payload']['candidate_population_source'],
                         'automatic_junit4_bytecode_discovery')

    def test_automatic_selection_without_decision_is_rejected_before_process(self):
        with patch.object(runner, '_spawn') as spawn, self.assertRaisesRegex(ValueError, 'pre-execution feature decision'):
            self.capture(tests='example.A', candidate_selection={})
        spawn.assert_not_called()
        self.assertEqual(self.query('SELECT * FROM runs'), [])

    def test_lifecycle_preserves_failure_results_with_zero_process_exit(self):
        result = self.capture(tests='example.A,example.B')
        data = self.assert_recorded(result)
        self.assertEqual(result['status'], 'collected')
        self.assertEqual(result['process_exit_code'], 0)
        self.assertEqual(result['runner_exit_code'], 0)
        self.assertEqual(result['collector']['observation_count'], 2)
        self.assertEqual(result['collector']['completion_kind'], 'manual_local_declaration')
        self.assertEqual(self.query('SELECT classname,failures FROM observations ORDER BY classname'),
                         [{'classname': 'example.A', 'failures': 0}, {'classname': 'example.B', 'failures': 1}])
        expected = ['--batch-mode', '--no-transfer-progress', 'test', '-DfailIfNoTests=true',
                    '-Dsurefire.failIfNoSpecifiedTests=true', '-Dtest=example.A,example.B']
        self.assertEqual(result['command'][1:], expected)
        self.assertEqual(json.loads(data.splitlines()[0])['arguments'], expected)
        provenance = {row['key']: json.loads(row['value_json']) for row in self.query('SELECT * FROM provenance')}
        self.assertEqual(provenance['executor']['kind'], 'supervised_local_process')
        self.assertEqual(provenance['process_exit']['ended_at'], result['process_ended_at'])
        self.assertFalse(result['ci_attestation'])

    def test_nonzero_process_without_xml_is_distinct_collected_outcome(self):
        self.mode.write_text('nonzero_empty')
        result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'collected')
        self.assertEqual(result['process_exit_code'], 7)
        self.assertEqual(result['runner_exit_code'], 1)
        self.assertEqual(result['collector']['state'], 'no_reports_nonzero_exit')
        self.assertEqual(result['collector']['observation_count'], 0)

    def test_zero_exit_without_xml_aborts_and_preserves_original_exit_time(self):
        self.mode.write_text('empty_success')
        result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['collector']['state'], 'aborted')
        saved = json.loads(self.query("SELECT value_json FROM provenance WHERE key='process_exit'")[0]['value_json'])
        self.assertEqual(saved['ended_at'], result['process_ended_at'])
        self.assertEqual(self.query('SELECT * FROM observations'), [])

    def test_malformed_report_keeps_log_and_aborts_without_partial_import(self):
        self.mode.write_text('bad_xml')
        result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['collector']['state'], 'aborted')
        self.assertEqual(self.query('SELECT * FROM run_reports'), [])

    def test_error_after_finish_does_not_rewrite_finalized_run(self):
        def finish_then_fail(*args):
            finish_run(*args)
            raise OSError('simulated post-commit error')
        with patch.object(runner, 'finish_run', side_effect=finish_then_fail):
            result = self.capture()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['collector']['state'], 'finished_with_reports')
        self.assertEqual(result['collector']['observation_count'], 2)
        self.assertNotIn('abort', result)

    def test_spawn_failure_aborts_after_begin(self):
        with patch.object(runner, '_spawn', side_effect=OSError('cannot start fixture')):
            result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['collector']['state'], 'aborted')
        self.assertIsNone(result['process_ended_at'])

    def _assert_owned_tree_stopped(self, result):
        pids = json.loads((self.repository / 'target/child-pids.json').read_text())
        pids.append(result['process_pid'])
        for _ in range(50):
            if not any(alive(pid) for pid in pids):
                break
            time.sleep(0.02)
        self.assertTrue(result['termination']['tree_stop_confirmed'], result['termination'])
        self.assertFalse(any(alive(pid) for pid in pids), pids)
        self.assertEqual(result['collector']['state'], 'aborted')
        self.assertEqual(self.query('SELECT * FROM observations'), [])

    def test_timeout_stops_parent_and_child_and_aborts(self):
        self.mode.write_text('sleep')
        result = self.capture(timeout_seconds=2)
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'timeout')
        self.assertEqual(result['runner_exit_code'], 124)
        self._assert_owned_tree_stopped(result)

    def test_interruption_stops_parent_and_child_and_aborts(self):
        self.mode.write_text('sleep')
        def interrupt(process, timeout):
            deadline = time.monotonic() + 10
            while not (self.repository / 'target/child-pids.json').exists():
                if time.monotonic() > deadline:
                    raise AssertionError('fake child did not start')
                time.sleep(0.02)
            raise KeyboardInterrupt('simulated interruption')
        with patch.object(runner, '_wait_for_process', side_effect=interrupt):
            result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'interrupted')
        self.assertEqual(result['runner_exit_code'], 130)
        self._assert_owned_tree_stopped(result)

    def test_unconfirmed_tree_stop_keeps_run_active(self):
        process = Mock(pid=12345, returncode=None)
        with patch.object(runner, '_spawn', return_value=process), \
             patch.object(runner, '_wait_for_process', side_effect=subprocess.TimeoutExpired('fake', 1)), \
             patch.object(runner, '_terminate_tree', return_value={'tree_stop_confirmed': False}):
            result = self.capture()
        self.assertTrue(result['manual_cleanup_required'])
        self.assertEqual(result['collector']['state'], 'begun')
        self.assertNotIn('abort', result)
        self.assertEqual(self.query('SELECT * FROM observations'), [])

    @unittest.skipUnless(os.name == 'nt', 'Windows taskkill fallback')
    def test_taskkill_exception_uses_root_fallback_without_claiming_tree_stop(self):
        process = Mock(pid=12345, returncode=-9)
        process.wait.side_effect = [subprocess.TimeoutExpired('fake', 10), -9]
        process.poll.return_value = -9
        with patch.object(runner.subprocess, 'run', side_effect=subprocess.TimeoutExpired('taskkill', 15)):
            result = runner._terminate_tree(process)
        process.kill.assert_called_once()
        self.assertIn('tree_kill_error', result)
        self.assertFalse(result['tree_stop_confirmed'])

    def test_java_home_changes_child_environment_only(self):
        selected = self.root / 'selected jdk'
        (selected / 'bin').mkdir(parents=True)
        (selected / 'bin' / ('java.exe' if os.name == 'nt' else 'java')).write_bytes(b'fixture')
        before = os.environ.copy()
        result = self.capture(java_home=selected)
        data = self.assert_recorded(result)
        context = json.loads(data.splitlines()[0])
        self.assertEqual(context['java_home'], str(selected.resolve()))
        self.assertEqual(context['path_first'], str(selected.resolve() / 'bin'))
        self.assertEqual(os.environ.copy(), before)
        self.assertEqual(result['selected_java_home'], str(selected.resolve()))

    def test_public_version_filter_and_cmd_with_spaces(self):
        versions = runner._version([str(self.maven), '--version'], self.repository, os.environ.copy())
        self.assertEqual(versions['public_version_lines'], ['Apache Maven 3.9.10 fixture'])
        self.assertNotIn('not-public-fixture-value', json.dumps(versions))

    def test_version_probes_use_selected_context(self):
        environment = {'JAVA_HOME': 'selected', 'PATH': 'selected/bin'}
        with patch.object(runner, '_version', return_value={'public': 'version'}) as probe:
            PROBE_VERSIONS(self.maven, self.root / 'java', self.repository, environment)
        self.assertEqual(probe.call_args_list[0].args, ([str(self.maven), '--version'], self.repository, environment))
        self.assertEqual(probe.call_args_list[1].args, ([str(self.root / 'java'), '-version'], self.repository, environment))

    def test_exclusive_artifacts_never_overwrite_and_do_not_begin(self):
        self.output.mkdir()
        path = self.output / 'run-1.maven.log'
        path.write_bytes(b'prior proof')
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertEqual(path.read_bytes(), b'prior proof')
        self.assertEqual(self.query('SELECT * FROM runs'), [])
        path.unlink()
        metadata = self.output / 'run-1.json'
        metadata.write_text('prior metadata')
        with self.assertRaises(FileExistsError):
            self.capture()
        self.assertFalse(path.exists())
        self.assertEqual(metadata.read_text(), 'prior metadata')

    def test_invalid_selector_timeout_and_output_are_refused_before_begin(self):
        for selector in ('A;deploy', 'A&whoami', 'A*', 'A#method', 'A,B bad', 'A%PATH%', ''):
            with self.subTest(selector=selector), self.assertRaises(ValueError):
                self.capture(tests=selector)
        for timeout in (0, -1, float('nan'), float('inf'), 86401):
            with self.subTest(timeout=timeout), self.assertRaises(ValueError):
                self.capture(timeout_seconds=timeout)
        with self.assertRaises(ValueError):
            self.capture(output_dir=self.repository / 'logs')
        with self.assertRaises(ValueError):
            self.capture(output_dir=runner.ROOT / 'data/raw/runner-test-never-created')
        self.assertEqual(self.query('SELECT * FROM runs'), [])

    def test_preflight_error_records_artifacts_without_creating_run(self):
        with patch.object(runner, '_versions', side_effect=ValueError('version probe failed')):
            result = self.capture()
        self.assert_recorded(result)
        self.assertEqual(result['status'], 'failed')
        self.assertIsNone(result['collector'])
        self.assertEqual(self.query('SELECT * FROM runs'), [])


if __name__ == '__main__':
    unittest.main()
