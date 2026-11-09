"""User-requested, reversible local source fix for one pinned MLX installation.

No package installation, network, model loading or training. Unknown source fails closed.
"""
import argparse
import ast
import json
import os
import stat
import tempfile
from pathlib import Path

from .controller import encoded
from .proposal import require, sha

BASE_SHA256 = '0b6027fdb11803e951ceee52c83a81f82daa922ea8c6b7ca6888953461064e8e'
OLD_MASK = 'steps <= lengths[:, 1:]'
NEW_MASK = 'steps < lengths[:, 1:]'
ANCHOR = '            lengths = [len(x) for x in batch]\n'
GUARD = '''            # JOSUE local fix: every example must retain a causal target.
            if any(
                min(length, max_seq_length) <= max(1, offset)
                for offset, length in zip(offsets, lengths)
            ):
                raise ValueError(
                    "JOSUE: example has no supervised targets after truncation"
                )
'''
PATCH_ID = 'mlx-padding-guard-v1'


def corrected_source(raw):
    require(sha(raw)==BASE_SHA256,'Unsupported trainer preimage; refusing source mutation')
    text=raw.decode('utf-8')
    require(text.count(OLD_MASK)==1 and text.count(ANCHOR)==1,'Ambiguous source anchors')
    fixed=text.replace(OLD_MASK,NEW_MASK).replace(ANCHOR,ANCHOR+GUARD)
    ast.parse(fixed)
    return fixed.encode('utf-8')


def validated_baseline(raw):
    """Only the exact base, or the exact two approved edits, are acceptable code."""
    if sha(raw)==BASE_SHA256:
        return raw,'original'
    text=raw.decode('utf-8')
    require(text.count(NEW_MASK)==1 and text.count(GUARD)==1,'Unknown local MLX source')
    baseline=text.replace(NEW_MASK,OLD_MASK).replace(GUARD,'').encode('utf-8')
    require(sha(baseline)==BASE_SHA256 and corrected_source(baseline)==raw,
            'Trainer differs from approved local correction')
    return baseline,'corrected'


def trainer_path(root):
    root=Path(root).resolve(strict=True)
    env=root/'.venv-training'
    require(not env.is_symlink(),'Training environment symlink forbidden')
    paths=list(env.glob('lib/python*/site-packages/mlx_lm/tuner/trainer.py'))
    require(len(paths)==1,'Expected exactly one existing local MLX trainer')
    path=paths[0]
    require(not path.is_symlink() and path.resolve().is_relative_to(root)
            and stat.S_ISREG(path.stat().st_mode),'Unsafe trainer path')
    require(path.stat().st_size<=512*1024,'Oversized trainer source')
    return root,path


def apply(root):
    root,path=trainer_path(root)
    original=path.read_bytes()
    baseline,state=validated_baseline(original)
    folder=root/'local_patches'/PATCH_ID
    require(not folder.parent.is_symlink() and folder.parent.resolve().is_relative_to(root)
            and not folder.is_symlink(),'Unsafe backup directory')
    if state=='corrected':
        return check(root)
    require(not folder.exists(),'Backup transaction already exists; inspect it before retrying')
    fixed=corrected_source(baseline)
    folder.parent.mkdir(exist_ok=True,mode=0o700)
    folder.mkdir(mode=0o700)
    metadata={'schema_version':1,'patch_id':PATCH_ID,'target':path.relative_to(root).as_posix(),
              'original_sha256':sha(original),'corrected_sha256':sha(fixed),
              'changes':['strict upper mask bound','reject empty supervision before tensor/loss'],
              'training_performed':False,'package_installed':False}
    # Backup and intent are durable before the single atomic source replacement.
    for name,raw in (('trainer.original.py',original),('intent.json',encoded(metadata))):
        with (folder/name).open('xb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    require(path.read_bytes()==original,'Trainer changed concurrently; refusing mutation')
    with tempfile.NamedTemporaryFile(prefix='.josue-trainer-',dir=path.parent,delete=False) as stream:
        pending=Path(stream.name)
        stream.write(fixed); stream.flush(); os.fsync(stream.fileno())
    os.chmod(pending,stat.S_IMODE(path.stat().st_mode))
    os.replace(pending,path)
    require(path.read_bytes()==fixed,'Source replacement verification failed')
    with (folder/'receipt.json').open('xb') as stream:
        stream.write(encoded(metadata)); stream.flush(); os.fsync(stream.fileno())
    return metadata


def check(root):
    root,path=trainer_path(root)
    baseline,state=validated_baseline(path.read_bytes())
    require(state=='corrected','Local correction is not installed')
    folder=root/'local_patches'/PATCH_ID
    require(not folder.is_symlink() and not folder.parent.is_symlink(),'Unsafe backup directory')
    for name in ('intent.json','receipt.json','trainer.original.py'):
        require(not (folder/name).is_symlink(),'Symlink patch record forbidden')
    require((folder/'trainer.original.py').read_bytes()==baseline,'Original backup differs from pinned source')
    receipt=json.loads((folder/'receipt.json').read_text())
    require(receipt==json.loads((folder/'intent.json').read_text())
            and receipt['original_sha256']==BASE_SHA256
            and receipt['corrected_sha256']==sha(path.read_bytes())
            and receipt['target']==path.relative_to(root).as_posix(),'Patch receipt mismatch')
    return receipt


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('apply','check'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    args=parser.parse_args(argv)
    try:
        result=apply(args.root) if args.action=='apply' else check(args.root)
        print('Local MLX fix verified:',result['corrected_sha256'])
        print('Training performed: false | packages installed: false')
        return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('BLOQUEADO:',exc); return 2


if __name__=='__main__':
    raise SystemExit(main())
