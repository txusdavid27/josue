"""Docker lifecycle and verification tests; no Docker daemon or MLX required."""
import json
import signal
import sys
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock, patch

from josue.autopilot import controller as controller
from josue.autopilot.contracts import COMMANDS, bundle
from josue.autopilot.policy import Policy
from josue.autopilot.sandbox import (DockerSandbox, ENDPOINT, OWNER_KEY,
                                     SandboxError, command)
from josue.autopilot.verification import candidates, verify

ROOT = Path(__file__).resolve().parents[1]
ATTEMPT = 'attempt-' + 'a' * 32
IMAGE = 'sha256:' + 'b' * 64
INFO = {'OSType': 'linux', 'MemoryLimit': True, 'SwapLimit': True,
        'PidsLimit': True, 'CpuCfsQuota': True}


def prepared():
    return bundle({'id': 'py-v2-01', 'language': 'python'},
                  'def delta_counts(*args): return {}')


class FakeDocker:
    """Stateful local daemon mock: exercises create/start/inspect/remove ordering."""
    def __init__(self, *, code=0, oom=False):
        self.calls = []
        self.item = None
        self.code = code
        self.oom = oom
        self.create_hook = None
        self.start_error = None
        self.remove_error = False

    def __call__(self, argv, seconds, limit=65536, env=None):
        self.calls.append(argv)
        assert seconds > 0
        assert argv[3:5] == ['--host', ENDPOINT]
        assert 'DOCKER_HOST' not in env
        args = argv[5:]
        if args[0] == 'info':
            return 0, json.dumps(INFO)
        if args[:2] == ['image', 'inspect']:
            return 0, IMAGE + '\n'
        if args[:2] == ['container', 'create']:
            def value(flag):
                return args[args.index(flag) + 1]
            self.item = {'Config': {'Labels': {OWNER_KEY: ATTEMPT}, 'User': value('--user')},
                         'HostConfig': {'Memory': int(value('--memory')),
                                        'MemorySwap': int(value('--memory-swap')),
                                        'NanoCpus': 10**9, 'PidsLimit': 64,
                                        'NetworkMode': value('--network'), 'ReadonlyRootfs': True,
                                        'Privileged': False, 'CapDrop': ['ALL'],
                                        'SecurityOpt': ['no-new-privileges'],
                                        'LogConfig': {'Type': 'none'}, 'ShmSize': 65536},
                         'State': {'Running': False, 'ExitCode': self.code, 'OOMKilled': self.oom}}
            if self.create_hook:
                self.create_hook(self.item)
            return 0, 'container-id'
        if args[:2] == ['container', 'inspect']:
            return (1, 'Error: No such container') if self.item is None else (0, json.dumps([self.item]))
        if args[:2] == ['container', 'start']:
            if self.start_error:
                raise self.start_error
            return self.code, 'assertion output'
        if args[:2] == ['container', 'rm']:
            if self.remove_error:
                return 1, 'mock remove denied'
            self.item = None
            return 0, 'container-id'
        raise AssertionError(args)


class SandboxTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.daemon = FakeDocker()
        self.sandbox = DockerSandbox(self.folder, ATTEMPT, 256, 30, 65536, runner=self.daemon)
        self.sandbox.binary = '/usr/local/bin/docker'

    def ready(self):
        return self.sandbox.preflight(['python:3.11-alpine'])

    def test_hardened_flags_cached_digest_and_cleanup(self):
        evidence = self.ready()
        self.assertEqual(evidence['endpoint'], ENDPOINT)
        result = self.sandbox.run(prepared(), 0)
        self.assertTrue(result['passed'])
        self.assertEqual(result['cleanup']['status'], 'removed')
        self.assertIsNone(self.daemon.item)
        argv = next(a[5:] for a in self.daemon.calls if a[5:7] == ['container', 'create'])
        for key, value in (('--pull', 'never'), ('--network', 'none'), ('--memory', str(128*1024**2)),
                           ('--memory-swap', str(128*1024**2)), ('--cpus', '1'), ('--pids-limit', '64'),
                           ('--user', '65534:65534'), ('--shm-size', '65536'), ('--log-driver', 'none')):
            self.assertEqual(argv[argv.index(key)+1], value)
        self.assertIn('--read-only', argv)
        self.assertIn(IMAGE, argv)
        self.assertNotIn('python:3.11-alpine', argv)
        self.assertEqual(argv[-1], COMMANDS['python'])
        self.assertTrue(argv[argv.index('--mount')+1].endswith('dst=/input,readonly'))
        self.assertEqual(len(result['inputs_sha256']), 1)

    def test_failed_contract_is_not_infrastructure_success(self):
        self.daemon.code = 1
        self.ready()
        result = self.sandbox.run(prepared(), 0)
        self.assertEqual(result['status'], 'failed')
        self.assertFalse(result['passed'])
        self.assertIsNone(self.daemon.item)

    def test_oom_output_limit_and_timeout_clean_up(self):
        for error in (SandboxError('timeout', 'timeout'), SandboxError('output_limit', 'flood')):
            with self.subTest(error=error.status):
                self.daemon.start_error = error
                self.ready()
                result = self.sandbox.run(prepared(), len(self.daemon.calls))
                self.assertEqual(result['status'], error.status)
                self.assertFalse(result['passed'])
                self.assertIsNone(self.daemon.item)
        self.daemon.start_error = None
        self.daemon.oom = True
        self.daemon.code = 137
        result = self.sandbox.run(prepared(), 100)
        self.assertEqual(result['status'], 'memory_limit')

    def test_cleanup_failure_overrides_pass(self):
        self.daemon.remove_error = True
        self.ready()
        result = self.sandbox.run(prepared(), 0)
        self.assertEqual(result['status'], 'cleanup_failed')
        self.assertEqual(result['original_status'], 'passed')
        self.assertFalse(result['passed'])

    def test_foreign_container_never_removed_or_started(self):
        self.daemon.create_hook = lambda item: item['Config']['Labels'].update({OWNER_KEY: 'foreign'})
        self.ready()
        result = self.sandbox.run(prepared(), 0)
        self.assertEqual(result['status'], 'cleanup_failed')
        commands = [a[5:7] for a in self.daemon.calls]
        self.assertNotIn(['container', 'rm'], commands)
        self.assertNotIn(['container', 'start'], commands)

    def test_resource_settings_checked_before_start(self):
        self.daemon.create_hook = lambda item: item['HostConfig'].update({'Memory': 0})
        self.ready()
        result = self.sandbox.run(prepared(), 0)
        self.assertEqual(result['status'], 'blocked')
        self.assertNotIn(['container', 'start'], [a[5:7] for a in self.daemon.calls])
        self.assertIsNone(self.daemon.item)

    def test_preflight_requires_cgroups_and_cached_images(self):
        def unsupported(argv, seconds, **kwargs):
            return 0, json.dumps({**INFO, 'MemoryLimit': False})
        self.sandbox.runner = unsupported
        with self.assertRaises(SandboxError) as error:
            self.ready()
        self.assertEqual(error.exception.status, 'blocked')
        self.sandbox.runner = lambda argv, seconds, **kwargs: (0, json.dumps(INFO)) if argv[5] == 'info' else (1, 'missing')
        with self.assertRaises(SandboxError):
            self.ready()
        self.assertFalse(self.sandbox.images)

    def test_remote_environment_ignored_and_arbitrary_command_rejected(self):
        self.ready()
        self.assertEqual(set(self.sandbox.env), {'PATH', 'HOME', 'LC_ALL'})
        bad = prepared()
        bad['command'] = 'curl https://example.invalid'
        with self.assertRaises(ValueError):
            self.sandbox.run(bad, 0)
        with self.assertRaises(ValueError):
            self.sandbox.preflight(['foreign:latest'])

    def test_input_storage_limit_before_create(self):
        self.ready()
        self.sandbox.input_capacity = 1
        with self.assertRaises(SandboxError) as error:
            self.sandbox.run(prepared(), 0)
        self.assertEqual(error.exception.status, 'storage_limit')
        self.assertNotIn(['container', 'create'], [a[5:7] for a in self.daemon.calls])

    def test_keyboard_interrupt_still_removes_container(self):
        self.ready()
        self.daemon.start_error = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.sandbox.run(prepared(), 0)
        self.assertIsNone(self.daemon.item)

    def test_invalid_ownership_and_mount_paths(self):
        with self.assertRaises(ValueError):
            DockerSandbox(self.folder, '../unsafe', 256, 10, 100)
        with self.assertRaises(ValueError):
            DockerSandbox(self.folder / 'bad,path', ATTEMPT, 256, 10, 100)


class PipeTests(unittest.TestCase):
    def test_bounded_subprocess_output_and_timeout(self):
        with self.assertRaises(SandboxError) as limit:
            command([sys.executable, '-c', 'print("x" * 1000000)'], 2, limit=100)
        self.assertEqual(limit.exception.status, 'output_limit')
        with self.assertRaises(SandboxError) as timeout:
            command([sys.executable, '-c', 'import time; time.sleep(5)'], 0.05)
        self.assertEqual(timeout.exception.status, 'timeout')
        code, output = command([sys.executable, '-c', 'print("ok")'], 2)
        self.assertEqual((code, output.strip()), (0, 'ok'))


class ContractTests(unittest.TestCase):
    def test_all_reserved_contracts_build_without_running_candidates(self):
        sources = {'python': 'def demo(): return None', 'sql': 'SELECT 1',
                   'java': 'String normalizeCode(String x) { return x; }'}
        for dataset in ('benchmark_holdout_v1.jsonl', 'benchmark_holdout_v2.jsonl'):
            rows = [json.loads(x) for x in (ROOT / 'experiments/distillation' / dataset).read_text().splitlines()]
            for case in rows:
                source = sources[case['language']]
                if case['language'] == 'java':
                    return_type = 'BigDecimal' if case['function'] in ('shippingFee', 'invoiceTotal') else 'String'
                    source = f"{return_type} {case['function']}(Object x) {{ return null; }}"
                result = bundle(case, source)
                self.assertEqual(result['language'], case['language'])
                self.assertEqual(result['command'], COMMANDS[case['language']])
                self.assertTrue(result['contract_sha256'])

    def test_candidate_is_never_executed_on_host(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / 'must-not-exist'
            source = f'from pathlib import Path\nPath({str(sentinel)!r}).write_text("executed")'
            result = bundle({'id': 'py-v2-01', 'language': 'python'}, source)
            self.assertIn(source, result['files']['Candidate.py'])
            self.assertFalse(sentinel.exists())


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        target = self.root / 'experiments/distillation'
        target.mkdir(parents=True)
        for name in ('benchmark_holdout_v1.jsonl', 'benchmark_holdout_v2.jsonl'):
            (target/name).write_bytes((ROOT/'experiments/distillation'/name).read_bytes())
        cases = [json.loads(x) for x in (target/'benchmark_holdout_v2.jsonl').read_text().splitlines()]
        rows = []
        for case in cases:
            source = 'def demo(): return None'
            if case['language'] == 'java':
                kind = 'BigDecimal' if case['function'] == 'invoiceTotal' else 'String'
                source = f"{kind} {case['function']}(Object x) {{ return null; }}"
            elif case['language'] == 'sql':
                source = 'SELECT 1'
            for variant in ('base', 'lora'):
                rows.append({'id': case['id'], 'variant': variant, 'response': source})
        path = self.root / 'local_mlx_compare_test.jsonl'
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows))

    def context(self, folder):
        return dict(folder=folder, attempt=ATTEMPT, ram_mb=256, remaining=30,
                    input_capacity=1024**2, consecutive_errors=2)

    def test_paired_candidate_set_and_input_validation(self):
        pairs, manifest, benchmark = candidates(self.root, 8*1024**2, 'local_mlx_compare_test.jsonl')
        self.assertEqual(len(pairs), 12)
        self.assertIn('sha256', manifest)
        self.assertEqual(benchmark['rows'], 6)
        for name in ('../private.jsonl', '/tmp/file', 'anything.jsonl'):
            with self.assertRaises(ValueError):
                candidates(self.root, 1024, name)

    def test_mocked_offline_reverification_metrics_and_blocked_preflight(self):
        class FakeSandbox:
            def __init__(self, *args):
                pass
            def preflight(self, images):
                return {'mock': True}
            def run(self, prepared, index):
                return {'status': 'passed', 'passed': True, 'cleanup': {'status': 'removed'}}
        with tempfile.TemporaryDirectory() as d:
            result = verify(self.root, 8*1024**2, 'local_mlx_compare_test.jsonl', self.context(d), FakeSandbox)
            self.assertEqual(result['status'], 'ok')
            self.assertEqual(len(result['checks']), 12)
            self.assertTrue(result['no_improvement'])
            self.assertEqual(result['comparisons'][0]['base_passed'], 6)
            self.assertFalse(result['regression'])
            with patch.object(FakeSandbox, 'preflight', side_effect=SandboxError('blocked', 'no local daemon')):
                result = verify(self.root, 8*1024**2, 'local_mlx_compare_test.jsonl', self.context(d), FakeSandbox)
            self.assertEqual(result['status'], 'blocked')
            self.assertFalse(result['checks'])

    def test_cleanup_intent_blocks_new_runs_until_owned_recovery(self):
        store = controller.safe_store(self.root)
        folder = store / ('ap-' + 'c' * 32)
        folder.mkdir()
        evidence = 'local_mlx_compare_test.jsonl'
        controller.exclusive(folder/'run.json', {'task': 'verify', 'policy': asdict(Policy()),
                                               'evidence': evidence})
        controller.exclusive(folder/(ATTEMPT+'.jsonl'), {'state': 'started'})
        controller.exclusive(folder/(ATTEMPT+'.container-intent.json'), {'attempt': ATTEMPT})
        controller.exclusive(folder/(ATTEMPT+'.event.jsonl'), {
            'attempt': ATTEMPT, 'status': 'failed', 'task': 'verify',
            'duration_s': 1, 'fingerprint': 'failure', 'utc': '2026-10-25',
            'result': {'status': 'failed', 'cleanup_failed': True}, 'stop_reason': 'cleanup_failed'})
        with self.assertRaisesRegex(ValueError, 'resume original run'):
            controller.run(self.root, 'verify', Policy(), evidence=evidence)
        report = controller.report(self.root, Policy())
        self.assertEqual(report['runs'][0]['pending_cleanup'], [ATTEMPT])
        sandbox = Mock()
        sandbox.cleanup.return_value = {'status': 'removed', 'container': 'owned'}
        with patch('josue.autopilot.sandbox.DockerSandbox', return_value=sandbox), \
                patch.object(controller, 'supervise') as launch:
            resumed = controller.run(self.root, 'verify', Policy(), resume=folder.name, evidence=evidence)
            launch.assert_not_called()
        self.assertEqual(resumed['stop_reason'], 'cleanup_failed')
        self.assertFalse(controller.pending_cleanups(folder))
        self.assertTrue(json.loads((folder/(ATTEMPT+'.cleanup.json')).read_text())['recovery'])

    def test_resuming_other_run_cannot_bypass_cleanup_guard(self):
        store = controller.safe_store(self.root)
        original = store / ('ap-' + 'c' * 32)
        original.mkdir()
        controller.exclusive(original/(ATTEMPT+'.container-intent.json'), {'attempt': ATTEMPT})
        other = store / ('ap-' + 'd' * 32)
        other.mkdir()
        controller.exclusive(other/'run.json', {'task': 'verify', 'policy': asdict(Policy()),
                                              'evidence': 'local_mlx_compare_test.jsonl'})
        with self.assertRaisesRegex(ValueError, original.name):
            controller.run(self.root, 'verify', Policy(), resume=other.name,
                           evidence='local_mlx_compare_test.jsonl')

    def test_missing_response_never_reaches_docker(self):
        path = self.root/'local_mlx_compare_test.jsonl'
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        rows[0].pop('response')
        path.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        factory = Mock()
        with self.assertRaises(ValueError):
            verify(self.root, 8*1024**2, path.name, self.context(self.root), factory)
        factory.assert_not_called()

    def test_infrastructure_errors_stop_without_complete_metrics(self):
        class BrokenSandbox:
            def __init__(self, *args):
                pass
            def preflight(self, images):
                return {'mock': True}
            def run(self, prepared, index):
                return {'status': 'timeout', 'passed': False}
        result = verify(self.root, 8*1024**2, 'local_mlx_compare_test.jsonl',
                        self.context(self.root), BrokenSandbox)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(result['checks']), 2)
        self.assertNotIn('comparisons', result)
        self.assertTrue(result['errors'])

    def test_parent_cleanup_when_worker_is_forcibly_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Mock(pid=123, returncode=None)
            proc.poll.return_value = None
            sandbox = Mock(memory=128*1024**2)
            with patch('josue.autopilot.sandbox.DockerSandbox', return_value=sandbox), \
                    patch.object(controller.subprocess, 'Popen', return_value=proc), \
                    patch.object(controller, 'resident_bytes', return_value=1024**3), \
                    patch.object(controller.os, 'killpg') as kill:
                with self.assertRaises(MemoryError):
                    controller.supervise(ROOT, 'verify', Policy(), Path(folder)/(ATTEMPT+'.output'),
                                         2, 10000, evidence='local_mlx_compare_test.jsonl')
                kill.assert_called_once_with(123, signal.SIGKILL)
                sandbox.cleanup.assert_called_once()

    def test_group_signal_denial_still_kills_child_and_cleans_container(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Mock(pid=123, returncode=None)
            proc.poll.return_value = None
            sandbox = Mock(memory=128*1024**2)
            with patch('josue.autopilot.sandbox.DockerSandbox', return_value=sandbox), \
                    patch.object(controller.subprocess, 'Popen', return_value=proc), \
                    patch.object(controller, 'resident_bytes', return_value=1024**3), \
                    patch.object(controller.os, 'killpg', side_effect=PermissionError('denied')):
                with self.assertRaises(MemoryError):
                    controller.supervise(ROOT, 'verify', Policy(), Path(folder)/(ATTEMPT+'.output'),
                                         2, 10000, evidence='local_mlx_compare_test.jsonl')
                proc.kill.assert_called_once()
                sandbox.cleanup.assert_called_once()

    def test_parent_records_failed_cleanup_without_claiming_safe_completion(self):
        with tempfile.TemporaryDirectory() as folder:
            proc = Mock(pid=123, returncode=None)
            proc.poll.return_value = None
            sandbox = Mock(memory=128*1024**2)
            sandbox.cleanup.side_effect = SandboxError('cleanup_failed', 'permission denied')
            with patch('josue.autopilot.sandbox.DockerSandbox', return_value=sandbox), \
                    patch.object(controller.subprocess, 'Popen', return_value=proc), \
                    patch.object(controller, 'resident_bytes', return_value=1024**3), \
                    patch.object(controller.os, 'killpg'):
                with self.assertRaisesRegex(RuntimeError, 'cleanup unverified'):
                    controller.supervise(ROOT, 'verify', Policy(), Path(folder)/(ATTEMPT+'.output'),
                                         2, 10000, evidence='local_mlx_compare_test.jsonl')


if __name__ == '__main__':
    unittest.main()
