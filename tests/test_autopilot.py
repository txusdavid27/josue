"""Offline integration plus failure-injection tests. No Docker/MLX needed."""
import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch, Mock

from josue.autopilot import controller as c
from josue.autopilot.__main__ import main
from josue.autopilot.policy import Policy
from josue.autopilot.tasks import TEACHERS, BENCHMARKS, audit, evaluate, execute


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))


def fixture(root):
    for name in TEACHERS + BENCHMARKS:
        write_jsonl(root / ('experiments/distillation/' + name + '.jsonl'),
                    [{'id': name, 'prompt': name, 'language': 'python',
                      'reference_solution': 'def solution(): return 1'}])
    write_jsonl(root / 'local_mlx_compare_test.jsonl', [
        {'id': BENCHMARKS[0], 'variant': v,
         'verification': {'passed': True, 'status': 'passed'}} for v in ('base', 'lora')])


class PolicyTests(unittest.TestCase):
    def test_invalid_types_and_limits(self):
        for fields in ({'seconds': True}, {'cycles': 0}, {'ram_mb': 2000},
                       {'external_spend': 1}, {'external_spend': False}, {'seconds': 1.0}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                Policy(**fields)

    def test_unknown_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'policy.json'
            path.write_text('{"command": "curl anything"}')
            with self.assertRaises(ValueError):
                Policy.load(path)


class TaskTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)

    def test_audit_reproducible_and_immutable(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*.jsonl')}
        first = audit(self.root, 100000)
        self.assertEqual(first, audit(self.root, 100000))
        self.assertEqual(first['status'], 'ok')
        self.assertEqual(first['teacher_count'], 4)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_prompt_overlap_detected(self):
        write_jsonl(self.root / ('experiments/distillation/' + TEACHERS[0] + '.jsonl'),
                    [{'id': 'teacher', 'prompt': BENCHMARKS[0], 'language': 'python', 'reference_solution': 'pass'}])
        self.assertEqual(audit(self.root, 100000)['status'], 'failed')

    def test_symlink_input_rejected(self):
        path = self.root / 'experiments/distillation' / (TEACHERS[0] + '.jsonl')
        path.unlink()
        path.symlink_to(self.root / 'local_mlx_compare_test.jsonl')
        self.assertTrue(audit(self.root, 100000)['errors'])

    def test_input_limit_and_malformed_data(self):
        self.assertEqual(audit(self.root, 1)['status'], 'failed')
        path = self.root / 'experiments/distillation' / (TEACHERS[0] + '.jsonl')
        path.write_text('invalid json')
        self.assertEqual(audit(self.root, 100000)['status'], 'failed')

    def test_pair_metrics_no_improvement(self):
        result = evaluate(self.root, 100000)
        self.assertTrue(result['no_improvement'])
        self.assertEqual(result['comparisons'][0]['net_gain'], 0)
        self.assertFalse(result['regression'])
        self.assertIn('sha256', result['comparisons'][0]['benchmark_artifact'])

    def test_regression(self):
        path = self.root / 'local_mlx_compare_test.jsonl'
        rows = [json.loads(x) for x in path.read_text().splitlines()]
        rows[1]['verification'] = {'passed': False, 'status': 'failed'}
        write_jsonl(path, rows)
        self.assertTrue(evaluate(self.root, 100000)['regression'])

    def test_incomplete_duplicate_and_unexecuted_evidence(self):
        for rows in ([{'id': 'x', 'variant': 'base', 'verification': {'passed': True, 'status': 'passed'}}],
                     [{'id': 'x', 'variant': 'base', 'verification': {'passed': False, 'status': 'not_run_no_docker'}}],
                     [{'id': 'x', 'variant': 'base', 'verification': {'passed': True, 'status': 'passed'}}] * 2):
            write_jsonl(self.root / 'local_mlx_compare_test.jsonl', rows)
            result = evaluate(self.root, 100000)
            self.assertEqual(result['status'], 'failed')
            self.assertTrue(result['errors'])

    def test_no_arbitrary_tool(self):
        with self.assertRaises(ValueError):
            execute(self.root, 'train', 100000)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        fixture(self.root)
        self.policy = Policy()

    def test_real_worker_cli_and_report(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(['audit', '--root', str(self.root), '--json']), 0)
        value = json.loads(out.getvalue())
        self.assertEqual(value['events'][0]['status'], 'ok')
        self.assertGreater(value['events'][0]['peak_sampled_rss_bytes'], 0)
        report = c.report(self.root, self.policy)
        self.assertEqual(len(report['runs']), 1)
        self.assertFalse(report['runs'][0]['unfinished_attempts'])

    @patch.object(c, 'supervise', return_value=({'status': 'ok', 'errors': []}, 1024))
    def test_repeat_stops_and_resume_does_not_overwrite(self, _supervise):
        # This checks journal/repetition semantics; OS permissions belong to the real-worker tests.
        first = c.run(self.root, 'audit', self.policy, single=True)
        files = {p: p.read_bytes() for p in (self.root / 'local_autopilot').rglob('*') if p.is_file()}
        resumed = c.run(self.root, 'audit', self.policy, resume=first['id'])
        self.assertEqual(resumed['stop_reason'], 'repeated_result')
        self.assertEqual(len(resumed['events']), 2)
        for p, raw in files.items():
            self.assertEqual(p.read_bytes(), raw)
        again = c.run(self.root, 'audit', self.policy, resume=first['id'])
        self.assertEqual(len(again['events']), 2)

    @patch.object(c, 'supervise', return_value=({'status': 'ok', 'errors': []}, 1024))
    def test_progress_sidecar_is_not_an_unfinished_attempt_or_cycle(self, _supervise):
        value = c.run(self.root, 'audit', self.policy, single=True)
        folder = self.root / value['log_directory']
        attempt = value['events'][0]['attempt']
        c.exclusive(folder / (attempt + '.corpus-progress.jsonl'), {'status': 'passed'})
        self.assertEqual(len(c.attempt_start_files(folder)), 1)
        self.assertFalse(c.report(self.root, self.policy)['runs'][0]['unfinished_attempts'])
        resumed = c.run(self.root, 'audit', self.policy, resume=value['id'])
        self.assertEqual(len(resumed['events']), 2)
        self.assertEqual(resumed['stop_reason'], 'repeated_result')

    def test_real_unfinished_attempt_remains_visible_with_progress(self):
        value = c.run(self.root, 'audit', self.policy, single=True)
        folder = self.root / value['log_directory']
        c.exclusive(folder / 'attempt-crashed.jsonl', {'state': 'started'})
        c.exclusive(folder / 'attempt-crashed.corpus-progress.jsonl', {'status': 'passed'})
        report = c.report(self.root, self.policy)
        self.assertEqual(report['runs'][0]['unfinished_attempts'], ['attempt-crashed'])
        self.assertEqual(len(c.attempt_start_files(folder)), 2)

    def test_policy_change_and_traversal_rejected(self):
        value = c.run(self.root, 'audit', self.policy, single=True)
        with self.assertRaises(ValueError):
            c.run(self.root, 'audit', Policy(seconds=61), resume=value['id'])
        with self.assertRaises(ValueError):
            c.run(self.root, 'audit', self.policy, resume='../escape')

    def test_failure_records_and_stops(self):
        with patch.object(c, 'supervise', side_effect=RuntimeError('mock Docker/MLX unavailable')):
            value = c.run(self.root, 'audit', self.policy)
        self.assertEqual(value['stop_reason'], 'consecutive_errors')
        self.assertEqual(len(value['events']), 2)
        self.assertIn('unavailable', value['events'][0]['result']['errors'][0])

    def test_no_improvement_stops(self):
        value = c.run(self.root, 'evaluate', self.policy)
        self.assertEqual(value['stop_reason'], 'no_improvement')
        self.assertEqual(len(value['events']), 1)

    def test_interruption_and_resume(self):
        with patch.object(c, 'supervise', side_effect=KeyboardInterrupt):
            value = c.run(self.root, 'audit', self.policy)
        self.assertEqual(value['events'][0]['status'], 'interrupted')
        resumed = c.run(self.root, 'audit', self.policy, resume=value['id'])
        self.assertEqual(resumed['events'][-1]['status'], 'ok')
        self.assertEqual(len(resumed['events']), 2)

    def test_unfinished_crash_fails_closed(self):
        value = c.run(self.root, 'audit', self.policy, single=True)
        folder = self.root / value['log_directory']
        c.exclusive(folder / 'attempt-crashed.jsonl', {'state': 'started'})
        report = c.report(self.root, self.policy)
        self.assertEqual(report['runs'][0]['unfinished_attempts'], ['attempt-crashed'])
        resumed = c.run(self.root, 'audit', self.policy, resume=value['id'])
        self.assertEqual(len(resumed['events']), 1)
        self.assertIn(resumed['stop_reason'], ('cycle_limit', 'time_limit_or_unfinished_attempt'))

    def test_symlink_output_rejected(self):
        (self.root / 'local_autopilot').symlink_to(self.root / 'experiments')
        with self.assertRaises(ValueError):
            c.run(self.root, 'audit', self.policy)

    def test_storage_limit(self):
        store = c.safe_store(self.root)
        (store / 'full').write_bytes(b'x' * 1024**2)
        with self.assertRaises(ValueError):
            c.run(self.root, 'audit', Policy(storage_mb=1))

    def test_timeout_ram_and_monitor_fail_closed_kill_worker(self):
        for failure in ('time', 'ram', 'monitor'):
            proc = Mock(pid=123, returncode=None)
            proc.poll.return_value = None
            clock = [0, 2] if failure == 'time' else [0, 0]
            monitor = {'side_effect': RuntimeError('RSS unavailable')} if failure == 'monitor' else {'return_value': 2 * 1024**3}
            with self.subTest(failure=failure), patch.object(c.subprocess, 'Popen', return_value=proc), \
                    patch.object(c, 'resident_bytes', **monitor), \
                    patch.object(c.time, 'monotonic', side_effect=clock), \
                    patch.object(c.os, 'killpg') as kill:
                with self.assertRaises((TimeoutError, MemoryError, RuntimeError)):
                    c.supervise(self.root, 'audit', self.policy, self.root / (failure + '.out'), 1, 4096)
                kill.assert_called_once()
                proc.wait.assert_called_once()

    def test_corrupt_journal_visible_and_not_repaired(self):
        value = c.run(self.root, 'audit', self.policy, single=True)
        folder = self.root / value['log_directory']
        bad = folder / 'attempt-corrupt.event.jsonl'
        bad.write_text('{broken')
        report = c.report(self.root, self.policy)
        self.assertEqual(report['status'], 'failed')
        self.assertTrue(report['runs'][0]['errors'])
        self.assertEqual(bad.read_text(), '{broken')
        with self.assertRaises(ValueError):
            c.run(self.root, 'audit', self.policy, resume=value['id'])

    def test_audited_root_cannot_shadow_worker_package(self):
        # A malicious package in the audited root must never be imported.
        package = self.root / 'josue'
        package.mkdir()
        (package / '__init__.py').write_text('raise RuntimeError("UNTRUSTED IMPORT")')
        result = c.run(self.root, 'audit', self.policy, single=True)
        self.assertEqual(result['events'][0]['status'], 'ok')

    def test_fixed_worker_argv_and_offline_env(self):
        proc = Mock(pid=123, returncode=0)
        proc.poll.return_value = 0
        path = self.root / 'worker.output'
        def start(argv, **kwargs):
            self.assertIn('josue.autopilot.worker', argv)
            self.assertNotIn('shell', kwargs)
            self.assertEqual(kwargs['env']['HF_HUB_OFFLINE'], '1')
            kwargs['stdout'].write(b'{"status":"ok"}')
            kwargs['stdout'].flush()
            return proc
        with patch.object(c.subprocess, 'Popen', side_effect=start):
            result, _ = c.supervise(self.root, 'audit', self.policy, path, 1, 4096)
        self.assertEqual(result['status'], 'ok')


if __name__ == '__main__':
    unittest.main()
