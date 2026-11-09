"""Read-only conformance audit of the installed, approved local MLX correction."""
import ast
import copy
import importlib.metadata
import math

from .mlx_patch import validated_baseline
from .padding_audit import CASES, allowed_definitions, array_backend, reference_positions
from .proposal import require, sha


def audit_corrected_source(source):
    baseline,state=validated_baseline(source)
    require(state=='corrected','Local correction must be installed')
    base_nodes,_=allowed_definitions(baseline)
    previous=copy.deepcopy(base_nodes['default_loss']); previous.name='baseline_loss'
    nodes={n.name:n for n in ast.parse(source).body if isinstance(n,ast.FunctionDef)
           and n.name in ('default_loss','iterate_batches')}
    require(set(nodes)=={'default_loss','iterate_batches'},'Corrected definitions missing')
    mx,nn,np,backend,native_error=array_backend()
    warnings=[]
    class NonCachedDataset:
        pass
    def numeric_import(name,*args,**kwargs):
        require(name.split('.')[0] in ('numpy','warnings','builtins'),'Unexpected numerical import: '+name)
        return __import__(name,*args,**kwargs)
    namespace={'mx':mx,'nn':nn,'np':np,'CacheDataset':NonCachedDataset,
               'rprint':lambda *args,**kwargs:warnings.append(' '.join(map(str,args))),
               '__builtins__':{'len':len,'range':range,'sorted':sorted,'max':max,'min':min,'zip':zip,
                               'list':list,'ValueError':ValueError,'isinstance':isinstance,
                               'enumerate':enumerate,'any':any,'__import__':numeric_import}}
    module=ast.fix_missing_locations(ast.Module(body=[nodes['default_loss'],nodes['iterate_batches'],previous],type_ignores=[]))
    exec(compile(module,'<approved-local-mlx-correction>','exec'),namespace)
    class Dataset:
        def __init__(self,lengths,offsets):
            self.rows=[([1+j%7 for j in range(n)],offset) for n,offset in zip(lengths,offsets)]
        def __len__(self): return len(self.rows)
        def __getitem__(self,index): return self.rows[index]
    def constant_logits(inputs):
        return mx.broadcast_to(mx.array([2.0]+[0.0]*7,dtype=mx.float32),(*inputs.shape,8))
    rows=[]
    for name,lengths,offsets,limit in CASES:
        should_reject=any(min(n,limit)<=max(1,offset) for n,offset in zip(lengths,offsets))
        try:
            batch,bounds=next(namespace['iterate_batches'](Dataset(lengths,offsets),len(lengths),limit,seed=0))
        except ValueError as exc:
            require(should_reject and 'no supervised targets' in str(exc),'Unexpected batch rejection')
            rows.append({'case':name,'guard_rejected':True,'expected_supervised_targets':0,
                         'installed_supervised_targets':0,'candidate_supervised_targets':0,
                         'baseline_supervised_targets':None,'installed_loss':None,
                         'candidate_matches_oracle':True,'error':str(exc)})
            continue
        require(not should_reject,'An empty-supervision example was accepted')
        mx.eval(batch,bounds)
        intervals=bounds.tolist(); width=batch.shape[1]
        expected=sum(len(reference_positions(offset,n,width)) for offset,n in intervals)
        fixed_loss,fixed_count=namespace['default_loss'](constant_logits,batch,bounds)
        old_loss,old_count=namespace['baseline_loss'](constant_logits,batch,bounds)
        mx.eval(fixed_loss,fixed_count,old_loss,old_count)
        count=int(fixed_count.item()); old_count=int(old_count.item())
        loss=float(fixed_loss.item()); reference=math.log(math.exp(2)+7)
        require(count==expected and count>0,'Installed corrected mask does not match target oracle')
        require(abs(loss-reference)<1e-5,'Installed corrected loss differs from scalar oracle')
        rows.append({'case':name,'offsets_and_lengths':intervals,'batch_width':width,'max_seq_length':limit,
                     'guard_rejected':False,'expected_supervised_targets':expected,
                     'installed_supervised_targets':count,'candidate_supervised_targets':count,
                     'baseline_supervised_targets':old_count,'installed_loss':loss,
                     'baseline_loss':float(old_loss.item()),'oracle_loss':reference,
                     'candidate_matches_oracle':True})
    require(any(r['guard_rejected'] for r in rows),'Empty-supervision guard was not exercised')
    baseline_differences=sum(r.get('baseline_supervised_targets') is not None
                            and r['baseline_supervised_targets']>r['installed_supervised_targets'] for r in rows)
    require(baseline_differences>0,'Baseline regression controls failed')
    return {'status':'ok','errors':[],'backend':backend,'native_mlx_verified':native_error is None,
            'native_mlx_error':native_error,'local_fix_installed':True,'installed_fix_verified_on_backend':True,
            'trainer_sha256':sha(source),'original_trainer_sha256':sha(baseline),
            'mlx_lm_version':'0.32.0','mlx_version':importlib.metadata.version('mlx'),
            'cases':rows,'warnings':warnings,'model_loaded':False,'weights_loaded':False,
            'training_performed':False,'gradients_computed':False,'dependency_modified_by_audit':False,
            'padding_summary':{'cases':len(rows),'finding_confirmed':True,
                'cases_with_extra_padding_target':0,'baseline_cases_with_extra_padding_target':baseline_differences,
                'candidate_matches_oracle_all':True,'installed_matches_oracle_all':True,
                'empty_supervision_rejected':True},
            'limitations':['The local fix is installed; NumPy fallback does not establish native MLX conformance.',
                           'No training, memory fit, model improvement or causality of past regressions is measured.']}
