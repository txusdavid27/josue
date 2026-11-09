"""Fixed smoke policy and supervisor tests: no MLX, weights or training required."""
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from josue.autopilot import smoke


class SmokeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def folder(self):
        path = self.root/smoke.ADAPTER
        path.mkdir(parents=True)
        return path

    def test_fixed_budget_does_not_enable_training_implicitly(self):
        self.assertFalse(smoke.PARAMETERS['train'])
        self.assertEqual(smoke.PARAMETERS['iters'], 2)
        self.assertEqual(smoke.LIMITS['external_spend'], 0)
        self.assertEqual(smoke.LIMITS['wall_seconds'], 600)

    def test_safe_rejects_symlink_and_escape(self):
        (self.root/'escape').symlink_to('/tmp')
        for name in ('escape/file', '../other'):
            with self.assertRaises(ValueError):
                smoke.safe(self.root, name)

    def test_available_memory_excludes_compressed_and_speculative(self):
        vm = 'page size of 16384 bytes\nPages free: 100.\nPages inactive: 200.\nPages speculative: 999999.\n'
        with patch.object(smoke.sys, 'platform', 'darwin'), patch.object(smoke.subprocess, 'check_output', return_value=vm):
            self.assertEqual(smoke.available_memory(), 300*16384)

    def test_unreadable_headroom_fails_closed(self):
        with patch.object(smoke.sys, 'platform', 'darwin'), patch.object(smoke.subprocess, 'check_output', return_value='unknown'):
            with self.assertRaises(ValueError):
                smoke.available_memory()

    def test_nonfinite_metrics_rejected(self):
        for value in (float('nan'), float('inf'), -float('inf')):
            with self.assertRaisesRegex(ValueError, 'Non-finite'):
                smoke.finite_metrics({'loss': value})
        smoke.finite_metrics({'loss': 1.25, 'iteration': 2})

    def test_storage_symlink_fails_closed(self):
        folder = self.folder()
        (folder/'bad').symlink_to('/tmp')
        with self.assertRaises(ValueError):
            smoke.output_bytes(folder)

    def test_run_preserves_failure_and_refuses_overwrite(self):
        with patch.object(smoke, 'preflight', return_value={'status': 'ready'}), patch.object(smoke, 'supervise', side_effect=RuntimeError('worker crashed')):
            result = smoke.execute(self.root)
            self.assertEqual(result['status'], 'failed')
            folder = self.root/smoke.ADAPTER
            before = (folder/'summary.json').read_bytes()
            with self.assertRaises(FileExistsError):
                smoke.execute(self.root)
            self.assertEqual((folder/'summary.json').read_bytes(), before)
            self.assertIn('worker crashed', before.decode())
            self.assertEqual(len((folder/'events.jsonl').read_text().splitlines()), 2)

    def test_interrupt_is_recorded(self):
        with patch.object(smoke, 'preflight', return_value={}), patch.object(smoke, 'supervise', side_effect=KeyboardInterrupt):
            self.assertEqual(smoke.execute(self.root)['status'], 'interrupted')

    def test_preflight_failure_never_starts_worker(self):
        with patch.object(smoke, 'preflight', side_effect=ValueError('source changed')), patch.object(smoke, 'supervise') as run:
            with self.assertRaises(ValueError):
                smoke.execute(self.root)
            run.assert_not_called()
            self.assertFalse((self.root/smoke.ADAPTER).exists())

    def supervise_failure(self, *, memory=1, size=0, elapsed=0):
        folder = self.folder()
        proc = Mock(pid=123, returncode=None)
        proc.poll.return_value = None
        with patch.object(smoke.subprocess, 'Popen', return_value=proc) as popen, patch.object(smoke, 'resident_bytes', return_value=memory), patch.object(smoke, 'output_bytes', return_value=size), patch.object(smoke.time, 'monotonic', side_effect=[0, elapsed]), patch.object(smoke, 'stop') as stop:
            with self.assertRaises(ValueError):
                smoke.supervise(self.root, folder)
            stop.assert_called_once_with(proc)
            argv = popen.call_args.args[0]
            self.assertNotIn('shell', popen.call_args.kwargs)
            self.assertEqual(argv[2:5], ['-m', 'josue.autopilot.smoke', '_worker'])
            self.assertEqual(popen.call_args.kwargs['env']['HF_HUB_OFFLINE'], '1')

    def test_parent_stops_on_memory_overrun(self):
        self.supervise_failure(memory=smoke.RSS+1)

    def test_parent_stops_on_storage_overrun(self):
        self.supervise_failure(size=smoke.STORAGE)

    def test_parent_stops_on_timeout(self):
        self.supervise_failure(elapsed=smoke.WALL)

    def test_stop_group_denied_still_kills_child(self):
        proc = Mock(pid=123)
        proc.poll.return_value = None
        with patch.object(smoke.os, 'killpg', side_effect=PermissionError):
            smoke.stop(proc)
        proc.kill.assert_called_once()
        proc.wait.assert_called_once_with(timeout=10)

    def test_worker_cannot_reenter_existing_attempt(self):
        folder = self.folder()
        (folder/'start.json').write_text('{}')
        (folder/'worker-start.json').write_text('{}')
        with patch.object(smoke.resource, 'setrlimit'):
            with self.assertRaises(FileExistsError):
                smoke.worker(self.root)

    def test_supervisor_accepts_verified_completion_from_mock_worker(self):
        folder = self.folder()
        artifact = folder/'adapters.safetensors'
        artifact.write_bytes(b'mocked adapter; not real model weights')
        smoke.exclusive(folder/'worker-result.json', dict(status='ok', iterations=2,
                        adapter_sha256=smoke.file_hash(artifact)))
        proc = Mock(returncode=0)
        proc.poll.return_value = 0
        with patch.object(smoke.subprocess, 'Popen', return_value=proc):
            result = smoke.supervise(self.root, folder)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(result['result']['iterations'], 2)

    def test_supervisor_rejects_mismatched_adapter_from_mock_worker(self):
        folder = self.folder()
        (folder/'adapters.safetensors').write_bytes(b'changed')
        smoke.exclusive(folder/'worker-result.json', dict(status='ok', iterations=2, adapter_sha256='wrong'))
        proc = Mock(returncode=0)
        proc.poll.return_value = 0
        with patch.object(smoke.subprocess, 'Popen', return_value=proc):
            with self.assertRaisesRegex(ValueError, 'hash mismatch'):
                smoke.supervise(self.root, folder)

    def test_preflight_rejects_modified_proposal_before_loading_model(self):
        folder = self.root/Path(smoke.PROFILE).parent
        folder.mkdir(parents=True)
        (self.root/smoke.PROFILE).write_text('{}')
        smoke.exclusive(self.root/smoke.PIN, dict(proposal_sha256='wrong'))
        with self.assertRaisesRegex(ValueError, 'Proposal changed'):
            smoke.preflight(self.root, resources=False)

    def test_preflight_rejects_budget_change_even_with_matching_proposal_hash(self):
        folder = self.root/Path(smoke.PROFILE).parent
        folder.mkdir(parents=True)
        profile = dict(candidate_parameters=smoke.PARAMETERS, proposed_limits=dict(smoke.LIMITS, iterations=3))
        smoke.exclusive(self.root/smoke.PROFILE, profile)
        smoke.exclusive(self.root/smoke.PIN, dict(proposal_sha256=smoke.file_hash(self.root/smoke.PROFILE)))
        with self.assertRaisesRegex(ValueError, 'approved fixed smoke'):
            smoke.preflight(self.root, resources=False)

    def test_report_does_not_load_model_or_train(self):
        with patch.object(smoke, 'worker') as worker, patch.object(smoke, 'execute') as execute:
            self.assertEqual(smoke.main(['report', '--root', str(self.root)]), 0)
            worker.assert_not_called()
            execute.assert_not_called()


if __name__ == '__main__':
    unittest.main()
