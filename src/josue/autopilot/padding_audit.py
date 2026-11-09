"""Pinned installed MLX loss/batching checked with tiny CPU arrays, without models.

Only the two known library definitions are compiled after a whole-file SHA check.
No code from datasets, models, logs or CLI arguments is compiled or executed.
"""
import ast
import copy
import importlib.metadata
import math
import types
from pathlib import Path

from .proposal import require, sha

PINNED_TRAINER_SHA256 = '0b6027fdb11803e951ceee52c83a81f82daa922ea8c6b7ca6888953461064e8e'
# A candidate expression only; the installed dependency and training path are untouched.
CASES = (
    ('no_padding_unmasked', [5], [0], 5),
    ('padding_unmasked', [5], [0], 64),
    ('no_padding_masked', [5], [3], 5),
    ('padding_masked', [5], [3], 64),
    ('mixed_batch', [5,3], [2,1], 64),
    ('truncated_without_padding', [10], [3], 6),
    ('prompt_cut_off', [10], [8], 6),
    ('one_assistant_target', [5], [4], 64),
    ('audited_maximum_shape', [325], [209], 512),
)


def reference_positions(offset, length, width):
    require(type(offset) is int and type(length) is int and type(width) is int
            and offset >= 0 and 0 <= length <= width, 'Invalid oracle bounds')
    # Target index j refers to original token j, since targets = batch[:, 1:].
    return [j for j in range(1,width) if offset <= j < length]


def allowed_definitions(source):
    require(sha(source) == PINNED_TRAINER_SHA256, 'Installed trainer changed; review/pin a new version')
    tree = ast.parse(source)
    nodes = {n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)
             and n.name in ('default_loss','iterate_batches')}
    require(set(nodes)=={'default_loss','iterate_batches'}, 'Expected installed definitions missing')
    current = nodes['default_loss']
    fixed = copy.deepcopy(current)
    changed = 0
    for node in ast.walk(fixed):
        if (isinstance(node,ast.Compare) and isinstance(node.left,ast.Name) and node.left.id=='steps'
                and len(node.ops)==1 and isinstance(node.ops[0],ast.LtE)):
            require(isinstance(node.comparators[0],ast.Subscript)
                    and isinstance(node.comparators[0].value,ast.Name)
                    and node.comparators[0].value.id=='lengths', 'Unexpected loss comparison')
            node.ops = [ast.Lt()]
            changed += 1
    require(changed==1,'Expected exactly one boundary change')
    fixed.name = 'candidate_loss'
    return nodes, fixed



def array_backend():
    import numpy as np
    native_error = None
    try:
        import mlx.core as mx
        mx.set_default_device(mx.cpu)
        import mlx.nn as nn
        backend = 'MLX CPU'
    except ImportError as exc:
        # The fallback is explicitly labelled; it never claims native execution.
        native_error = f'{type(exc).__name__}: {exc}'
        def cross_entropy(logits,targets):
            shifted = logits-np.max(logits,axis=-1,keepdims=True)
            return np.log(np.exp(shifted).sum(axis=-1))-np.take_along_axis(shifted,targets[...,None],axis=-1)[...,0]
        mx = types.SimpleNamespace(array=np.array,arange=np.arange,logical_and=np.logical_and,
                                   float32=np.float32,broadcast_to=np.broadcast_to,eval=lambda *args:None)
        nn = types.SimpleNamespace(losses=types.SimpleNamespace(cross_entropy=cross_entropy))
        backend = 'NumPy CPU shim of pinned installed definitions'
    return mx, nn, np, backend, native_error

def audit_padding(root, budget):
    require(importlib.metadata.version('mlx-lm')=='0.32.0', 'This audit is pinned to installed mlx-lm 0.32.0')
    distribution = importlib.metadata.distribution('mlx-lm')
    path = Path(distribution.locate_file('mlx_lm/tuner/trainer.py'))
    require(not path.is_symlink() and path.is_file() and path.stat().st_size <= min(budget,512*1024),
            'Unsafe or oversized installed trainer source')
    source = path.read_bytes()
    if sha(source) != PINNED_TRAINER_SHA256:
        from .training_fix_audit import audit_corrected_source
        return audit_corrected_source(source)
    nodes, fixed = allowed_definitions(source)
    mx, nn, np, backend, native_error = array_backend()
    warnings = []
    class NonCachedDataset:
        pass
    def numeric_import(name, *args, **kwargs):
        require(name.split('.')[0] in ('numpy','warnings','builtins'), 'Unexpected import from pinned numerical function: '+name)
        return __import__(name,*args,**kwargs)
    namespace = {'mx':mx,'nn':nn,'np':np,'CacheDataset':NonCachedDataset,
                 'rprint':lambda *args,**kwargs:warnings.append(' '.join(map(str,args))),
                 '__builtins__':{'len':len,'range':range,'sorted':sorted,'max':max,'min':min,
                                 'zip':zip,'list':list,'ValueError':ValueError,'isinstance':isinstance,'enumerate':enumerate,'__import__':numeric_import}}
    # The source hash above is a code allowlist, never an authorization taken from a log.
    module = ast.fix_missing_locations(ast.Module(body=[nodes['default_loss'],nodes['iterate_batches'],fixed],type_ignores=[]))
    exec(compile(module,'<pinned-installed-mlx-functions>','exec'),namespace)
    class Dataset:
        def __init__(self, lengths, offsets):
            self.rows = [([1+j%7 for j in range(n)],offset) for n,offset in zip(lengths,offsets)]
        def __len__(self):
            return len(self.rows)
        def __getitem__(self,index):
            return self.rows[index]
    def constant_logits(inputs):
        return mx.broadcast_to(mx.array([2.0]+[0.0]*7,dtype=mx.float32),(*inputs.shape,8))
    rows = []
    for name,lengths,offsets,limit in CASES:
        dataset = Dataset(lengths,offsets)
        batch, bounds = next(namespace['iterate_batches'](dataset,len(lengths),limit,seed=0))
        mx.eval(batch,bounds)
        values, intervals = batch.tolist(), bounds.tolist()
        width = batch.shape[1]
        oracle, actual, candidate = [], [], []
        for offset,length in intervals:
            oracle.append(reference_positions(offset,length,width))
            actual.append([j for j in range(1,width) if j>=offset and j<=length])
            candidate.append([j for j in range(1,width) if j>=offset and j<length])
        require(candidate==oracle, 'Candidate mask differs from independent target-index oracle')
        expected_count = sum(map(len,oracle))
        current_loss,current_count = namespace['default_loss'](constant_logits,batch,bounds)
        candidate_loss,candidate_count = namespace['candidate_loss'](constant_logits,batch,bounds)
        mx.eval(current_loss,current_count,candidate_loss,candidate_count)
        current_count, candidate_count = int(current_count.item()),int(candidate_count.item())
        require(current_count==sum(map(len,actual)), 'Observed installed mask differs from inspected source')
        require(candidate_count==expected_count, 'Candidate supervision count mismatch')
        # All real toy token IDs are nonzero. Padding has ID zero and a higher logit.
        oracle_loss = math.log(math.exp(2)+7) if expected_count else None
        observed_loss = float(current_loss.item()) if current_count else None
        corrected_loss = float(candidate_loss.item()) if candidate_count else None
        if expected_count:
            require(abs(corrected_loss-oracle_loss)<1e-5,'Candidate loss differs from independent scalar oracle')
        extra = [[j for j in selected if j>=bounds_row[1]] for selected,bounds_row in zip(actual,intervals)]
        rows.append({'case':name,'offsets_and_lengths':intervals,'batch_width':width,'max_seq_length':limit,
                     'expected_supervised_targets':expected_count,'installed_supervised_targets':current_count,
                     'candidate_supervised_targets':candidate_count,'padding_target_indices_selected':extra,
                     'installed_loss':observed_loss,'candidate_loss':corrected_loss,'oracle_loss':oracle_loss,
                     'empty_supervision':expected_count==0,'candidate_matches_oracle':True})
    finding = any(r['installed_supervised_targets']!=r['expected_supervised_targets'] for r in rows)
    require(finding,'Expected pinned boundary behavior was not reproduced')
    return {'status':'ok','errors':[],'backend':backend,'native_mlx_verified':native_error is None,'native_mlx_error':native_error,'model_loaded':False,'weights_loaded':False,
            'training_performed':False,'gradients_computed':False,'dependency_modified':False,
            'trainer_sha256':sha(source),'mlx_lm_version':'0.32.0','mlx_version':importlib.metadata.version('mlx'),
            'cases':rows,'warnings':warnings,'padding_summary':{'cases':len(rows),'finding_confirmed':finding,
                'cases_with_extra_padding_target':sum(r['installed_supervised_targets']>r['expected_supervised_targets'] for r in rows),
                'candidate_matches_oracle_all':all(r['candidate_matches_oracle'] for r in rows)},
            'candidate_change':'steps <= lengths[:, 1:] -> steps < lengths[:, 1:]',
            'candidate_applied_to_dependency':False,
            'limitations':['Only synthetic CPU logits and fixed cases, not a training run or model quality measurement.',
                           'NumPy fallback verifies array/index arithmetic; native MLX is verified only when native_mlx_verified=true.',
                           'Causality of earlier regressions is not established.',
                           'Empty supervision must be rejected or handled separately before training.']}
