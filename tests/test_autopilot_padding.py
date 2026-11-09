"""Oracle and pinned-code guards; no tensor engine or installed trainer required."""
import ast
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from josue.autopilot import padding_audit as audit
from josue.autopilot import controller as c
from josue.autopilot.__main__ import main
from josue.autopilot.policy import Policy
from josue.autopilot.proposal import sha

# Synthetic source fixture, not a claim of native MLX execution.
SOURCE = b'''def default_loss(model, batch, lengths):
    inputs = batch[:, :-1]
    targets = batch[:, 1:]
    logits = model(inputs)
    steps = mx.arange(1, targets.shape[1]+1)
    mask = mx.logical_and(steps >= lengths[:,0:1], steps <= lengths[:,1:])
    ce = nn.losses.cross_entropy(logits, targets) * mask
    ntoks = mask.sum()
    ce = ce.astype(mx.float32).sum() / ntoks
    return ce, ntoks

def iterate_batches(dataset, batch_size, max_seq_length, **kwargs):
    yield dataset, batch_size
'''


class PaddingAuditTests(unittest.TestCase):
    def test_real_target_index_oracle_excludes_padding(self):
        self.assertEqual(audit.reference_positions(0,5,33),[1,2,3,4])
        self.assertEqual(audit.reference_positions(3,5,33),[3,4])
        self.assertEqual(audit.reference_positions(3,5,5),[3,4])
        self.assertEqual(audit.reference_positions(8,6,6),[])

    def test_original_condition_selects_first_padding_token(self):
        offset,length,width=209,325,353
        current=[j for j in range(1,width) if offset<=j<=length]
        expected=audit.reference_positions(offset,length,width)
        self.assertEqual(len(current),117)
        self.assertEqual(len(expected),116)
        self.assertEqual(set(current)-set(expected),{325})

    def test_no_padding_has_no_extra_target(self):
        for offset in (0,1,3,4):
            current=[j for j in range(1,5) if offset<=j<=5]
            self.assertEqual(current,audit.reference_positions(offset,5,5))

    def test_one_assistant_target_is_not_empty(self):
        self.assertEqual(audit.reference_positions(4,5,33),[4])
        self.assertEqual(audit.reference_positions(5,5,33),[])

    def test_invalid_oracle_bounds_rejected(self):
        for args in ((-1,5,33),(0,34,33),(0,-1,33),(True,5,33)):
            with self.subTest(args=args),self.assertRaises(ValueError):
                audit.reference_positions(*args)

    def test_pinned_source_hash_is_required(self):
        with self.assertRaisesRegex(ValueError,'trainer changed'):
            audit.allowed_definitions(SOURCE)

    def test_candidate_only_changes_one_comparison_and_name(self):
        with patch.object(audit,'PINNED_TRAINER_SHA256',sha(SOURCE)):
            nodes,fixed=audit.allowed_definitions(SOURCE)
        self.assertEqual(fixed.name,'candidate_loss')
        before=[n for n in ast.walk(nodes['default_loss']) if isinstance(n,ast.Compare)]
        after=[n for n in ast.walk(fixed) if isinstance(n,ast.Compare)]
        self.assertIsInstance(before[0].ops[0],ast.GtE)
        self.assertIsInstance(after[0].ops[0],ast.GtE)
        self.assertIsInstance(before[1].ops[0],ast.LtE)
        self.assertIsInstance(after[1].ops[0],ast.Lt)
        compile(ast.fix_missing_locations(ast.Module(body=[fixed],type_ignores=[])),'<test>','exec')

    def test_missing_or_ambiguous_boundary_is_rejected(self):
        for source in (SOURCE.replace(b'steps <= lengths',b'steps < lengths'),
                       SOURCE.replace(b'def iterate_batches',b'def unknown_function')):
            with self.subTest(source=source[:20]),patch.object(audit,'PINNED_TRAINER_SHA256',sha(source)),self.assertRaises(ValueError):
                audit.allowed_definitions(source)

    def test_cli_records_fallback_without_claiming_native_success(self):
        result={'status':'ok','errors':[],'backend':'synthetic test', 'native_mlx_verified':False,
                'padding_summary':{'cases':9,'finding_confirmed':True,'candidate_matches_oracle_all':True}}
        with tempfile.TemporaryDirectory() as folder,patch.object(c,'supervise',return_value=(result,1024)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code=main(['audit-padding','--root',folder,'--json'])
        value=json.loads(out.getvalue())
        self.assertEqual(code,0)
        self.assertFalse(value['events'][0]['result']['native_mlx_verified'])
        self.assertEqual(value['events'][0]['task'],'audit-padding')

    def test_padding_task_cannot_take_an_export_or_model_identifier(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError,'only valid with audit-tokens'):
                c.run(Path(folder),'audit-padding',Policy(),export='anything')


if __name__=='__main__':
    unittest.main()
