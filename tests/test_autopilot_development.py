"""Development-only guards and orchestration; references never run on the host."""
import ast
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from josue.autopilot import controller as c
from josue.autopilot.__main__ import main
from josue.autopilot.development import (DATASET, MUTANTS, PYTHON, SQL, SQL_DRIVER,
                                         load_cases, prepare_bundle, verify_development)
from josue.autopilot.policy import Policy
from josue.autopilot.sandbox import SandboxError
from josue.autopilot.tasks import BENCHMARKS, TEACHERS

ROOT = Path(__file__).resolve().parents[1]
ATTEMPT = 'attempt-' + 'a'*32


def write_rows(path, rows):
    path.write_text(''.join(json.dumps(r) + '\n' for r in rows))


class FakeSandbox:
    """Tests only orchestration. Simulated passes are never functional evidence."""
    mode = 'expected'

    def __init__(self, *args):
        self.calls = []

    def preflight(self, images):
        return {'mock': True}

    def run(self, prepared, index):
        self.calls.append(prepared)
        if self.mode == 'timeout':
            return {'status': 'timeout', 'passed': False}
        if self.mode == 'cleanup_failed':
            return {'status': 'cleanup_failed', 'passed': False}
        passed = index % 3 == 0
        if self.mode == 'all_pass':
            passed = True
        if self.mode == 'all_fail':
            passed = False
        return {'status': 'passed' if passed else 'failed', 'passed': passed,
                'cleanup': {'status': 'removed'}}


class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for path in [DATASET, *('experiments/distillation/' + n + '.jsonl'
                               for n in TEACHERS + BENCHMARKS)]:
            destination = self.root/path
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes((ROOT/path).read_bytes())
        self.context = dict(folder=str(self.root), attempt=ATTEMPT, ram_mb=256,
                            remaining=30, input_capacity=1024**2, consecutive_errors=2)

    def test_six_independent_development_only_cases(self):
        before = {p: p.read_bytes() for p in self.root.rglob('*.jsonl')}
        rows, manifest, exclusions = load_cases(self.root, 8*1024**2)
        self.assertEqual(len(rows), 6)
        self.assertEqual(len(exclusions), 6)
        self.assertEqual({r['id'] for r in rows}, set(MUTANTS))
        self.assertEqual([r['language'] for r in rows].count('python'), 3)
        self.assertEqual([r['language'] for r in rows].count('sql'), 3)
        self.assertTrue(all(r['training_eligible'] is False for r in rows))
        self.assertTrue(all(r['purpose'] == 'development_only' for r in rows))
        self.assertEqual(manifest['rows'], 6)
        self.assertEqual(before, {p: p.read_bytes() for p in before})

    def test_reference_and_mutant_python_syntax_without_execution(self):
        rows, _, _ = load_cases(self.root, 8*1024**2)
        for row in rows:
            if row['language'] == 'python':
                for source in [row['reference_solution'], *MUTANTS[row['id']].values()]:
                    tree = ast.parse(source)
                    self.assertTrue(any(isinstance(node, ast.FunctionDef)
                                        and node.name == row['function'] for node in tree.body))
                ast.parse(PYTHON[row['id']])
        ast.parse(SQL_DRIVER)

    def test_guard_rejects_holdout_and_teacher_prompt_overlap(self):
        rows = [json.loads(x) for x in (self.root/DATASET).read_text().splitlines()]
        for name in (TEACHERS[0], *BENCHMARKS):
            original = json.loads((self.root/'experiments/distillation'/(name+'.jsonl')).read_text().splitlines()[0])
            rows[0]['prompt'] = '  ' + original['prompt'].upper().replace(' ', '  ') + '  '
            write_rows(self.root/DATASET, rows)
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, 'exact overlap'):
                load_cases(self.root, 8*1024**2)

    def test_guard_rejects_promoted_duplicate_and_incomplete_cases(self):
        original = [json.loads(x) for x in (self.root/DATASET).read_text().splitlines()]
        for issue in ('eligible', 'duplicate_id', 'duplicate_prompt', 'missing'):
            rows = json.loads(json.dumps(original))
            if issue == 'eligible':
                rows[0]['training_eligible'] = True
            elif issue == 'duplicate_id':
                rows[1]['id'] = rows[0]['id']
            elif issue == 'duplicate_prompt':
                rows[1]['prompt'] = rows[0]['prompt']
            else:
                rows.pop()
            write_rows(self.root/DATASET, rows)
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                load_cases(self.root, 8*1024**2)

    def test_input_budget_and_symlink_rejected(self):
        with self.assertRaises(ValueError):
            load_cases(self.root, 1)
        path = self.root/DATASET
        path.unlink()
        path.symlink_to(ROOT/DATASET)
        with self.assertRaises(ValueError):
            load_cases(self.root, 8*1024**2)

    def test_bundle_uses_fixed_commands_and_multiple_sql_fixtures(self):
        rows, _, _ = load_cases(self.root, 8*1024**2)
        for row in rows:
            built = prepare_bundle(row, row['reference_solution'])
            self.assertEqual(built['image'], 'python:3.11-alpine')
            self.assertNotIn(row['reference_solution'], built['command'])
            if row['language'] == 'sql':
                payload = json.loads(built['files']['fixture.json'])
                self.assertEqual(payload['query'], row['reference_solution'])
                self.assertGreaterEqual(len(payload['fixtures']), 2)
                self.assertTrue(any(not f['expected'] or f['expected'] == [[0,0,0]]
                                    for f in payload['fixtures']))

    def test_building_candidate_never_executes_it(self):
        sentinel = self.root/'must-not-exist'
        source = f'from pathlib import Path\nPath({str(sentinel)!r}).write_text("executed")'
        built = prepare_bundle({'id': 'py-dev-null-01', 'language': 'python'}, source)
        self.assertIn(source, built['files']['Candidate.py'])
        self.assertFalse(sentinel.exists())

    def test_mocked_reference_and_mutation_gates(self):
        result = verify_development(self.root, 8*1024**2, self.context, FakeSandbox)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(len(result['checks']), 18)
        self.assertEqual(result['development_summary'], dict(
            reference_passed=6, reference_total=6, mutants_rejected=12, mutants_total=12, complete=True))
        self.assertFalse(result['training_eligible'])
        self.assertNotIn('comparisons', result)
        self.assertNotIn('regression', result)

    def test_surviving_mutant_or_broken_reference_fails_gate(self):
        for mode in ('all_pass', 'all_fail'):
            with self.subTest(mode=mode), patch.object(FakeSandbox, 'mode', mode):
                result = verify_development(self.root, 8*1024**2, self.context, FakeSandbox)
            self.assertEqual(result['status'], 'failed')
            self.assertTrue(result['errors'])
            self.assertTrue(result['development_summary']['complete'])

    def test_timeouts_do_not_count_as_rejected_mutants(self):
        with patch.object(FakeSandbox, 'mode', 'timeout'):
            result = verify_development(self.root, 8*1024**2, self.context, FakeSandbox)
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(len(result['checks']), 2)
        self.assertEqual(result['development_summary']['mutants_rejected'], 0)
        self.assertFalse(result['development_summary']['complete'])

    def test_cleanup_failure_stops_immediately(self):
        with patch.object(FakeSandbox, 'mode', 'cleanup_failed'):
            result = verify_development(self.root, 8*1024**2, self.context, FakeSandbox)
        self.assertTrue(result['cleanup_failed'])
        self.assertEqual(len(result['checks']), 1)
        self.assertEqual(result['status'], 'failed')

    def test_preflight_blocked_does_not_execute_references(self):
        with patch.object(FakeSandbox, 'preflight', side_effect=SandboxError('blocked', 'socket denied')), \
                patch.object(FakeSandbox, 'run') as run:
            result = verify_development(self.root, 8*1024**2, self.context, FakeSandbox)
        self.assertEqual(result['status'], 'blocked')
        self.assertFalse(result['checks'])
        run.assert_not_called()

    def test_dev_shares_existing_cleanup_guard(self):
        store = c.safe_store(self.root)
        folder = store/('ap-'+'a'*32)
        folder.mkdir()
        c.exclusive(folder/(ATTEMPT+'.container-intent.json'), {'attempt': ATTEMPT})
        with self.assertRaisesRegex(ValueError, 'resume original run'):
            c.run(self.root, 'verify-dev', Policy())

    def test_cli_journals_mocked_block_without_promoting_data(self):
        with patch.object(c, 'supervise', return_value=({'status':'blocked', 'errors':['mock local socket denied']}, 1024)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            status = main(['verify-dev', '--root', str(self.root), '--json'])
        self.assertEqual(status, 1)
        run = json.loads(out.getvalue())
        self.assertEqual(run['events'][0]['task'], 'verify-dev')
        self.assertEqual(run['events'][0]['status'], 'blocked')
        self.assertFalse((self.root/'local_teachers_v09.jsonl').exists())
        self.assertEqual(len(c.report(self.root, Policy())['runs']), 1)

    def test_dev_uses_same_supervised_docker_resource_partition(self):
        sandbox = Mock(memory=128*1024**2)
        proc = Mock(pid=123, returncode=None)
        proc.poll.return_value = None
        with patch('josue.autopilot.sandbox.DockerSandbox', return_value=sandbox), \
                patch.object(c.subprocess, 'Popen', return_value=proc) as start, \
                patch.object(c, 'resident_bytes', return_value=129*1024**2), \
                patch.object(c.os, 'killpg'):
            with self.assertRaises(MemoryError):
                c.supervise(self.root, 'verify-dev', Policy(), self.root/(ATTEMPT+'.output'), 2, 10000)
        sandbox.cleanup.assert_called_once()
        argv = start.call_args.args[0]
        self.assertIn('verify-dev', argv)
        context = json.loads(argv[-1])
        self.assertEqual(context['ram_mb'], 256)
        self.assertIsNone(context['evidence'])


if __name__ == '__main__':
    unittest.main()
