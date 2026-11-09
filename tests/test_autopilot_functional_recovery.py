"""Exit-race regression and retrospective payload audit; no native processes."""
import copy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from josue.autopilot import functional_compare as f
from josue.autopilot import functional_recovery as recovery
from josue.autopilot.proposal import sha


class ExitRaceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root/'logs'
        self.folder.mkdir()

    def observe_failure(self,wait_exception=None,exit_code=0):
        proc = Mock(pid=123,returncode=exit_code)
        proc.poll.return_value = None
        if wait_exception:
            proc.wait.side_effect = wait_exception
        else:
            proc.wait.return_value = exit_code
        stack = (patch.object(f.subprocess,'Popen',return_value=proc),
                 patch.object(f,'resident_bytes',side_effect=RuntimeError('Cannot read process RAM')),
                 patch.object(f.time,'monotonic',return_value=1),patch.object(f,'stop'))
        return proc,stack

    def test_unreadable_rss_followed_by_confirmed_clean_exit_is_accepted(self):
        proc,stack = self.observe_failure()
        with stack[0],stack[1],stack[2],stack[3]:
            self.assertEqual(f.supervise(self.root,self.folder,'verify',600),0)
        proc.wait.assert_called_once_with(timeout=0.05)

    def test_unreadable_rss_on_live_process_fails_closed(self):
        proc,stack = self.observe_failure(subprocess.TimeoutExpired('worker',0.05))
        with stack[0],stack[1],stack[2],stack[3] as stop:
            with self.assertRaisesRegex(RuntimeError,'Cannot read process RAM'):
                f.supervise(self.root,self.folder,'verify',600)
            stop.assert_called_once_with(proc)

    def test_nonzero_exit_after_observation_failure_is_not_success(self):
        proc,stack = self.observe_failure(exit_code=9)
        with stack[0],stack[1],stack[2],stack[3]:
            with self.assertRaisesRegex(ValueError,'worker failed'):
                f.supervise(self.root,self.folder,'verify',600)


class SavedPayloadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.folder = self.root/f.FOLDER
        self.folder.mkdir(parents=True)
        self.attempt = 'attempt-'+'1'*32
        self.entries = [dict(id='case-'+str(i)) for i in range(11)]
        self.prepared = dict(image='python:test',files={'Candidate.py':'pass'},contract_sha256={'contract':'fixed'})
        self.images = {'python:test':'sha256:fixed'}
        self.checks = []
        self.responses = []
        for entry in self.entries:
            for variant in ('base','lora'):
                index = len(self.checks)
                folder = self.folder/(self.attempt+'.inputs')/str(index)
                folder.mkdir(parents=True)
                (folder/'Candidate.py').write_text('pass')
                self.responses.append(dict(id=entry['id'],variant=variant,response='pass',response_sha256=sha(b'pass')))
                self.checks.append(dict(id=entry['id'],variant=variant,response_sha256=sha(b'pass'),
                    verification=dict(status='passed',passed=True,exit_code=0,image_id='sha256:fixed',
                    contract_sha256={'contract':'fixed'},inputs_sha256={'Candidate.py':sha(b'pass')},
                    cleanup=dict(status='removed',container='josue-ap-'+self.attempt[8:]))))

    def verify(self):
        with patch.object(f,'candidate_bundle',return_value=self.prepared):
            return recovery.verify_checks(self.root,self.folder,self.checks,self.responses,self.entries,self.attempt,self.images)

    def test_complete_payloads_are_reconciled_without_execution(self):
        result = self.verify()
        self.assertEqual(result['base_passed'],11)
        self.assertFalse(result['adapter_promoted'])

    def test_payload_mutation_detected(self):
        (self.folder/(self.attempt+'.inputs')/'0/Candidate.py').write_text('changed')
        with self.assertRaisesRegex(ValueError,'payload file changed'):
            self.verify()

    def test_incomplete_verification_not_recovered(self):
        self.checks.pop()
        with self.assertRaises(ValueError):
            self.verify()

    def test_image_contract_exit_and_ownership_mismatch_detected(self):
        original = copy.deepcopy(self.checks)
        for key,value in (('image_id','wrong'),('contract_sha256',{}),('exit_code',1),
                          ('cleanup',dict(status='removed',container='other'))):
            self.checks = copy.deepcopy(original)
            self.checks[0]['verification'][key] = value
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.verify()

    def test_infrastructure_error_not_reconciled_as_model_failure(self):
        self.checks[0]['verification'].update(status='timeout',passed=False)
        with self.assertRaises(ValueError):
            self.verify()


if __name__ == '__main__':
    unittest.main()
