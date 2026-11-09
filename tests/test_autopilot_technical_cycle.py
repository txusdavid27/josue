"""Practice admission gate and isolation orchestration, without native Docker."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from josue.autopilot import technical_cycle as t
from josue.autopilot.controller import encoded


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root/t.STORE
        self.folder.mkdir(parents=True)
        repo = Path(t.__file__).resolve().parents[3]
        self.rows = [json.loads(line) for line in (repo/(t.DATA+'cases.jsonl')).read_bytes().splitlines()]

    def sandbox(self,outcome=None):
        correct = {encoded(t.bundle(row,row['candidate']['source'])) for row in self.rows}
        sandbox = Mock()
        sandbox.preflight.return_value = {'mock':True}
        def run(prepared,index):
            if outcome:
                return copy.deepcopy(outcome)
            passed = encoded(prepared) in correct
            return dict(status='passed' if passed else 'failed',passed=passed,cleanup={'status':'removed'})
        sandbox.run.side_effect = run
        return sandbox

    def test_four_references_eight_mutants_expected_in_mock_pipeline(self):
        sandbox = self.sandbox()
        with patch.object(t,'check',return_value=self.rows):
            result = t.verify(self.root,self.folder,'attempt-'+'1'*32,lambda *a:sandbox)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['references_passed'],4)
        self.assertEqual(result['mutants_rejected'],8)
        self.assertFalse(result['training_eligible'])
        self.assertEqual(len((self.folder/'checks.jsonl').read_text().splitlines()),12)

    def test_incorrect_reference_or_surviving_mutant_rejects_admission(self):
        sandbox = self.sandbox(dict(status='passed',passed=True,cleanup={'status':'removed'}))
        with patch.object(t,'check',return_value=self.rows):
            result = t.verify(self.root,self.folder,'attempt-'+'1'*32,lambda *a:sandbox)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['mutants_rejected'],0)

    def test_infrastructure_errors_stop_after_two_and_cleanup_failure_after_one(self):
        for index,status in enumerate(('timeout','cleanup_failed')):
            target = self.folder/str(index); target.mkdir()
            sandbox = self.sandbox(dict(status=status,passed=False))
            with patch.object(t,'check',return_value=self.rows):
                result = t.verify(self.root,target,'attempt-'+'1'*32,lambda *a:sandbox)
            self.assertEqual(result['status'],'failed')
            self.assertEqual(len(result['checks']),2 if status=='timeout' else 1)

    def test_java_wrapper_declares_no_imports(self):
        for row in self.rows:
            if row['language']=='java':
                source = t.bundle(row,row['candidate']['source'])['files']['Candidate.java']
                self.assertNotIn('import ',source)
                self.assertIn('java.',source)

    def test_bundle_keeps_code_as_data_and_does_not_execute(self):
        marker = self.root/'should-not-exist'
        malicious = 'open('+repr(str(marker))+',"w").write("executed")'
        payload = t.bundle(self.rows[0],malicious)
        self.assertIn(malicious,payload['files']['Candidate.py'])
        self.assertFalse(marker.exists())

    def test_supervisor_uses_known_command_and_fails_closed_on_live_unobservable_ram(self):
        proc = Mock(pid=123)
        proc.poll.return_value = None
        import subprocess
        proc.wait.side_effect = subprocess.TimeoutExpired('worker',0.05)
        with patch.object(t.subprocess,'Popen',return_value=proc) as popen, patch.object(t,'resident_bytes',side_effect=RuntimeError('RAM unavailable')), patch.object(t,'stop') as stop:
            with self.assertRaisesRegex(RuntimeError,'RAM unavailable'):
                t.supervise(self.root,self.folder)
            stop.assert_called_once_with(proc)
            self.assertNotIn('shell',popen.call_args.kwargs)
            self.assertIn('-S',popen.call_args.args[0])

    def test_existing_directory_never_overwritten(self):
        (self.folder/'summary.json').write_text('preserve')
        with patch.object(t,'check',return_value=self.rows):
            with self.assertRaises(FileExistsError):
                t.execute(self.root)
        self.assertEqual((self.folder/'summary.json').read_text(),'preserve')

    def test_report_preserves_incomplete_state(self):
        self.assertEqual(t.report(self.root)['status'],'incomplete')


if __name__ == '__main__':
    unittest.main()
