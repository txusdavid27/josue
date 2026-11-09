"""Paired metrics and external supervision without MLX or native inference."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from josue.autopilot import validation_compare as vc
from josue.autopilot.controller import encoded, exclusive
from josue.autopilot.proposal import sha


class ValidationComparisonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.expected = [('case-'+str(i), {'messages': [{'role': 'assistant', 'content': str(i)}]}) for i in range(11)]
        self.base = [dict(id=identifier, record_sha256=sha(encoded(record)), tokens_sha256='tokens'+identifier,
                          length=10+i, offset=5, supervised_tokens=5+i, loss=1.0)
                     for i, (identifier, record) in enumerate(self.expected)]
        self.lora = copy.deepcopy(self.base)

    def folder(self):
        folder = self.root/vc.FOLDER
        folder.mkdir(parents=True)
        return folder

    def test_identical_models_have_zero_delta_no_functional_claim(self):
        result = vc.compare(self.base, self.lora, self.expected)
        self.assertEqual(result['delta_lora_minus_base'], 0)
        self.assertEqual(result['within_tolerance'], 11)
        self.assertFalse(result['training_performed'])
        self.assertFalse(result['functional_improvement_demonstrated'])

    def test_token_weighting_and_both_directions(self):
        self.lora[0]['loss'] = 0.5
        self.lora[-1]['loss'] = 2
        result = vc.compare(self.base, self.lora, self.expected)
        self.assertEqual(result['lower_loss'], 1)
        self.assertEqual(result['higher_loss'], 1)
        expected = (-0.5*5+15)/sum(range(5,16))
        self.assertAlmostEqual(result['delta_lora_minus_base'], expected)

    def test_missing_or_reordered_cases_rejected(self):
        for rows in (self.lora[:-1], list(reversed(self.lora))):
            with self.assertRaises(ValueError):
                vc.compare(self.base, rows, self.expected)

    def test_nonfinite_loss_rejected(self):
        for loss in (float('nan'), float('inf'), -1):
            self.lora[0]['loss'] = loss
            with self.assertRaises(ValueError):
                vc.compare(self.base, self.lora, self.expected)

    def test_tokenization_mismatch_rejected(self):
        self.lora[0]['tokens_sha256'] = 'different'
        with self.assertRaisesRegex(ValueError, 'Unpaired'):
            vc.compare(self.base, self.lora, self.expected)

    def test_mask_mismatch_and_truncation_rejected(self):
        for key, value in (('offset', 6), ('supervised_tokens', 0), ('length', 513)):
            rows = copy.deepcopy(self.lora)
            rows[0][key] = value
            with self.assertRaises(ValueError):
                vc.compare(self.base, rows, self.expected)

    def test_tolerance_avoids_tiny_difference_claim(self):
        self.lora[0]['loss'] += vc.TOLERANCE/2
        self.assertEqual(vc.compare(self.base, self.lora, self.expected)['within_tolerance'], 11)

    def test_execute_preserves_failure_and_does_not_overwrite(self):
        with patch.object(vc, 'preflight', return_value={}), patch.object(vc, 'supervise', side_effect=RuntimeError('mock failure')):
            result = vc.execute(self.root)
            self.assertEqual(result['status'], 'failed')
            saved = (self.root/vc.FOLDER/'summary.json').read_bytes()
            with self.assertRaises(FileExistsError):
                vc.execute(self.root)
            self.assertEqual((self.root/vc.FOLDER/'summary.json').read_bytes(), saved)

    def test_interrupt_preserves_evidence(self):
        with patch.object(vc, 'preflight', return_value={}), patch.object(vc, 'supervise', side_effect=KeyboardInterrupt):
            self.assertEqual(vc.execute(self.root)['status'], 'interrupted')

    def test_mock_integration_pairs_two_sequential_workers(self):
        def run(root, folder, variant, deadline):
            return (self.base if variant == 'base' else self.lora), 100, 'hash'+variant
        with patch.object(vc, 'preflight', return_value={}), patch.object(vc, 'validation_rows', return_value=self.expected), patch.object(vc, 'supervise', side_effect=run) as supervise:
            result = vc.execute(self.root)
        self.assertEqual(result['status'], 'ok')
        self.assertEqual([call.args[2] for call in supervise.call_args_list], ['base', 'lora'])
        self.assertEqual(supervise.call_args_list[0].args[3], supervise.call_args_list[1].args[3])

    def test_supervisor_stops_for_rss_timeout_and_storage(self):
        folder = self.folder()
        for index, (variant, memory, now, size) in enumerate((('base', vc.RSS+1, 1, 0), ('lora', 1, 600, 0), ('base', 1, 1, vc.STORAGE))):
            attempt = folder/str(index)
            attempt.mkdir()
            proc = Mock(pid=123)
            proc.poll.return_value = None
            with patch.object(vc.subprocess, 'Popen', return_value=proc) as popen, patch.object(vc, 'resident_bytes', return_value=memory), patch.object(vc.time, 'monotonic', return_value=now), patch.object(vc, 'output_bytes', return_value=size), patch.object(vc, 'stop') as stop:
                with self.assertRaises(ValueError):
                    vc.supervise(self.root, attempt, variant, 600)
                stop.assert_called_once_with(proc)
                self.assertEqual(popen.call_args.kwargs['env']['HF_HUB_OFFLINE'], '1')
                self.assertNotIn('shell', popen.call_args.kwargs)

    def test_complete_mock_worker_is_validated(self):
        folder = self.folder()
        raw = b''.join(encoded(row) for row in self.base)
        (folder/'base.jsonl').write_bytes(raw)
        proc = Mock(returncode=0)
        proc.poll.return_value = 0
        with patch.object(vc.subprocess, 'Popen', return_value=proc), patch.object(vc, 'validation_rows', return_value=self.expected), patch.object(vc.time, 'monotonic', return_value=1):
            rows, peak, digest = vc.supervise(self.root, folder, 'base', 600)
        self.assertEqual(rows, self.base)
        self.assertEqual(digest, sha(raw))

    def test_report_detects_modified_evidence(self):
        folder = self.folder()
        result = vc.compare(self.base, self.lora, self.expected)
        result['evidence_sha256'] = dict(base='wrong', lora='wrong')
        exclusive(folder/'summary.json', result)
        (folder/'base.jsonl').write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError, 'evidence changed'):
            vc.report(self.root)

    def test_report_not_started_and_incomplete(self):
        self.assertEqual(vc.report(self.root)['status'], 'not_started')
        self.folder()
        self.assertEqual(vc.report(self.root)['status'], 'incomplete')

    def test_preflight_failure_never_starts_inference(self):
        with patch.object(vc, 'preflight', side_effect=ValueError('inputs changed')), patch.object(vc, 'supervise') as supervise:
            with self.assertRaises(ValueError):
                vc.execute(self.root)
            supervise.assert_not_called()


if __name__ == '__main__':
    unittest.main()
