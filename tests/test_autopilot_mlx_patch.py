"""Local correction transactions and supervision guards without MLX or training."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from josue.autopilot import mlx_patch as fix
from josue.autopilot.proposal import sha

SOURCE=b'''# synthetic library fixture

def default_loss(model, batch, lengths):
    steps = mx.arange(1, batch.shape[1])
    return steps <= lengths[:, 1:]

def iterate_batches(dataset, batch_size, max_seq_length):
    for _ in [0]:
        for rows in [dataset]:
            batch, offsets = zip(*rows)
            lengths = [len(x) for x in batch]
            yield batch, offsets
'''


class MLXLocalPatchTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.path=self.root/'.venv-training/lib/python-test/site-packages/mlx_lm/tuner/trainer.py'
        self.path.parent.mkdir(parents=True)
        self.path.write_bytes(SOURCE)
        self.pin=patch.object(fix,'BASE_SHA256',sha(SOURCE))
        self.pin.start(); self.addCleanup(self.pin.stop)

    def test_correction_and_inverse_preserve_every_other_byte(self):
        fixed=fix.corrected_source(SOURCE)
        self.assertIn(fix.NEW_MASK.encode(),fixed)
        self.assertIn(fix.GUARD.encode(),fixed)
        self.assertEqual(fix.validated_baseline(fixed),(SOURCE,'corrected'))
        self.assertEqual(fix.validated_baseline(SOURCE),(SOURCE,'original'))

    def test_apply_backs_up_atomically_and_checks_real_target(self):
        receipt=fix.apply(self.root)
        self.assertEqual(receipt['corrected_sha256'],sha(self.path.read_bytes()))
        folder=self.root/'local_patches'/fix.PATCH_ID
        self.assertEqual((folder/'trainer.original.py').read_bytes(),SOURCE)
        self.assertEqual(fix.check(self.root),receipt)
        before={p:p.read_bytes() for p in folder.iterdir()}
        self.assertEqual(fix.apply(self.root),receipt)
        self.assertEqual(before,{p:p.read_bytes() for p in folder.iterdir()})
        self.assertFalse(receipt['training_performed'])
        self.assertFalse(receipt['package_installed'])

    def test_guard_rejects_empty_supervision_before_yield(self):
        namespace={}
        exec(compile(fix.corrected_source(SOURCE),'<synthetic-library-fixture>','exec'),namespace)
        iterator=namespace['iterate_batches']
        for dataset,limit in (([([1,2,3],3)],64),([([1,2,3],2)],2),([([1],0)],64),
                              ([([1,2,3],0),([1,2,3],3)],64)):
            with self.subTest(dataset=dataset,limit=limit),self.assertRaisesRegex(ValueError,'no supervised targets'):
                next(iterator(dataset,len(dataset),limit))

    def test_guard_accepts_masked_and_unmasked_valid_examples(self):
        namespace={}
        exec(compile(fix.corrected_source(SOURCE),'<synthetic-library-fixture>','exec'),namespace)
        for offset in (0,1,2):
            value=next(namespace['iterate_batches']([([1,2,3],offset)],1,3))
            self.assertEqual(value[0][0],[1,2,3])

    def test_unknown_source_and_unapproved_extra_edits_rejected(self):
        with self.assertRaises(ValueError):
            fix.corrected_source(SOURCE+b'# drift')
        with self.assertRaises(ValueError):
            fix.validated_baseline(fix.corrected_source(SOURCE)+b'# drift')
        self.path.write_bytes(SOURCE+b'# external edit')
        with self.assertRaises(ValueError):
            fix.apply(self.root)
        self.assertFalse((self.root/'local_patches').exists())

    def test_partial_backup_transaction_is_not_overwritten(self):
        folder=self.root/'local_patches'/fix.PATCH_ID
        folder.mkdir(parents=True)
        (folder/'intent.json').write_text('preserve')
        with self.assertRaisesRegex(ValueError,'inspect'):
            fix.apply(self.root)
        self.assertEqual(self.path.read_bytes(),SOURCE)
        self.assertEqual((folder/'intent.json').read_text(),'preserve')

    def test_tampered_backup_or_receipt_fails_closed(self):
        fix.apply(self.root)
        folder=self.root/'local_patches'/fix.PATCH_ID
        (folder/'trainer.original.py').write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError,'backup'):
            fix.check(self.root)

    def test_symlink_training_environment_is_rejected(self):
        alternate=self.root/'alternative'
        alternate.mkdir()
        root=self.root/'other-root'
        root.mkdir()
        (root/'.venv-training').symlink_to(alternate)
        with self.assertRaisesRegex(ValueError,'symlink'):
            fix.apply(root)


if __name__=='__main__':
    unittest.main()
