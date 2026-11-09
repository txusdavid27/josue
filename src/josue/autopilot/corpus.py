"""Versioned, review-only 50+6 corpus snapshots; never exports train/valid."""
import argparse
import importlib.util
import json
import os
from functools import lru_cache
from pathlib import Path

from .contracts import COMMANDS, CONTRACT_ROOT, IMAGES
from .controller import encoded
from .development import prepare_bundle as development_bundle
from .development import normalize
from .proposal import MAX_INPUT, PROPOSAL_ID, EvidenceReader, check as check_proposal, require, sha
from .sandbox import DockerSandbox, SandboxError
from .tasks import BENCHMARKS, TEACHERS, read_artifact

REVIEWS = {
    'py-candidate-null-01': 'Explicit None guards; preserves order, duplicates and falsy values without mutating batches.',
    'py-candidate-null-02': 'Keeps every group; None list counts zero and every element of a present list counts.',
    'py-candidate-null-03': 'Membership is checked before value; missing, None and present falsy values remain distinct.',
    'sql-candidate-null-04': 'COUNT(*) and COUNT(nullable) distinguish all/known/pending, including an empty table.',
    'sql-candidate-null-05': 'SQLite IS supplies NULL-safe equality without sentinel collisions under default BINARY collation.',
    'sql-candidate-null-06': 'Checks IS NULL before zero; only the contracted 0/1/NULL domain is claimed.',
}


def assemble(root, proposal_id, corpus_id, input_budget=MAX_INPUT):
    require(isinstance(corpus_id, str) and PROPOSAL_ID.fullmatch(corpus_id), 'Invalid corpus ID')
    root = Path(root).resolve(strict=True)
    require(type(input_budget) is int and 8 <= input_budget <= MAX_INPUT, 'Invalid corpus input budget')
    proposal = check_proposal(root, proposal_id, input_budget=input_budget // 2)
    reader = EvidenceReader(root, input_budget // 2)
    proposal_prefix = 'experiments/proposals/' + proposal_id + '/'
    candidates_raw = reader.read(proposal_prefix + 'candidates.jsonl')
    proposal_raw = reader.read(proposal_prefix + 'manifest.json')
    candidates = [json.loads(line) for line in candidates_raw.splitlines() if line.strip()]
    require({r['id'] for r in candidates} == set(REVIEWS) and len(candidates) == 6,
            'This admission profile requires the six reviewed nullability candidates')
    entries, sources, reviews = [], [], []
    for name in TEACHERS:
        rows, artifact = read_artifact(root, 'experiments/distillation/' + name + '.jsonl', reader.remaining)
        reader.remaining -= artifact['bytes']
        sources.append(artifact)
        for row in rows:
            entries.append({'id': row['id'], 'example': row,
                            'training_eligible': False, 'admission': 'pending_full_corpus_verification',
                            'origin': {'kind': 'original_teacher', 'artifact': artifact}})
    require(len(entries) == 50, 'Expected the original 50 Teacher references')
    for candidate in sorted(candidates, key=lambda r:r['id']):
        source_case = candidate['provenance']['source_case_id']
        example = {'id': candidate['id'], 'language': candidate['language'], **candidate['candidate']}
        entries.append({'id': candidate['id'], 'example': example, 'training_eligible': False,
                        'admission': 'pending_full_corpus_verification',
                        'origin': {'kind': 'reviewed_proposal', 'proposal_id': proposal_id,
                                   'source_case_id': source_case, 'source_candidate_sha256':
                                   candidate['provenance']['verification']['candidate_sha256']}})
        reviews.append({'id': candidate['id'], 'reference_sha256': sha(example['reference_solution'].encode()),
                        'prompt_sha256': sha(example['prompt'].encode()), 'rationale': REVIEWS[candidate['id']],
                        'decision': 'admit_to_candidate_snapshot_only', 'review_type': 'technical',
                        'training_authorized': False})
    ids, prompts = set(), set()
    for entry in entries:
        row = entry['example']
        require(entry['id'] not in ids, 'Duplicate corpus ID')
        require(isinstance(row.get('prompt'), str) and row['prompt'].strip()
                and isinstance(row.get('reference_solution'), str) and row['reference_solution'].strip(),
                'Invalid corpus prompt/reference')
        prompt = normalize(row['prompt'])
        require(prompt not in prompts, 'Duplicate normalized corpus prompt')
        require(row.get('language') in IMAGES and len(row['reference_solution'].encode()) <= 65536,
                'Unsupported corpus language or oversized reference')
        ids.add(entry['id']); prompts.add(prompt)
    exclusions = []
    for name in BENCHMARKS:
        rows, artifact = read_artifact(root, 'experiments/distillation/' + name + '.jsonl', reader.remaining)
        reader.remaining -= artifact['bytes']; exclusions.append(artifact)
        require(not ids.intersection(r['id'] for r in rows)
                and not prompts.intersection(normalize(r['prompt']) for r in rows), 'Corpus/holdout overlap')
    raw = b''.join(encoded(e) for e in entries)
    review_raw = encoded({'review_scope': 'six new references, contracted inputs only',
                          'reviewed_by': 'assistant technical review', 'decisions': reviews,
                          'original_teacher_review': 'preserved; requires fresh full-corpus verification',
                          'human_training_approval': False})
    manifest = {'schema_version': 1, 'corpus_id': corpus_id, 'proposal_id': proposal_id,
                'status': 'candidate_pending_full_verification', 'training_eligible': False,
                'training_performed': False, 'sft_exported': False, 'original_count': 50, 'new_count': 6,
                'total': 56, 'languages': {k:sum(e['example']['language']==k for e in entries) for k in IMAGES},
                'corpus_sha256': sha(raw), 'review_sha256': sha(review_raw),
                'proposal_sha256': sha(proposal_raw), 'proposal_candidates_sha256': sha(candidates_raw),
                'source_artifacts': sources, 'holdout_exclusions': exclusions,
                'source_validation': proposal['validation']}
    return raw, review_raw, encoded(manifest)


def destination(root, corpus_id):
    require(isinstance(corpus_id,str) and PROPOSAL_ID.fullmatch(corpus_id), 'Invalid corpus ID')
    root = Path(root).resolve(strict=True)
    parent = root/'experiments/corpora'
    require(not parent.is_symlink() and parent.resolve().is_relative_to(root), 'Unsafe corpus parent')
    folder = parent/corpus_id
    require(not folder.is_symlink(), 'Symlink corpus forbidden')
    return folder


def build(root, proposal_id, corpus_id):
    folder = destination(root,corpus_id)
    require(not folder.exists(), 'Corpus already exists; never overwrite')
    raw, reviews, manifest = assemble(root,proposal_id,corpus_id)
    folder.parent.mkdir(parents=True,exist_ok=True)
    folder.mkdir(mode=0o700)
    for name, value in (('corpus.jsonl',raw),('review.json',reviews),('manifest.json',manifest)):
        with (folder/name).open('xb') as stream:
            stream.write(value); stream.flush(); os.fsync(stream.fileno())
    return folder


def check(root, corpus_id, input_budget=MAX_INPUT):
    folder = destination(root,corpus_id)
    require(type(input_budget) is int and 16 <= input_budget <= MAX_INPUT, 'Invalid corpus input budget')
    reader = EvidenceReader(root, input_budget // 4)
    prefix = folder.relative_to(reader.root).as_posix()+'/'
    manifest,_ = reader.json(prefix+'manifest.json')
    expected = assemble(root,manifest['proposal_id'],corpus_id,input_budget=input_budget*3//4)
    for name,value in zip(('corpus.jsonl','review.json','manifest.json'),expected):
        require(reader.read(prefix+name)==value, 'Corpus differs from reviewed sources: '+name)
    return manifest


@lru_cache(maxsize=1)
def teacher_modules():
    result = {}
    for name in ('verify_refactors','expansion_contracts','failure_contracts','diverse_contracts'):
        path = CONTRACT_ROOT/(name+'.py')
        require(not path.is_symlink(), 'Symlink contract module forbidden')
        spec = importlib.util.spec_from_file_location('corpus_'+name,path)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        result[name] = module
    return result


def prepare_entry(entry):
    row = entry['example']; source = row['reference_solution']; case = entry['id']
    language = row['language']
    if entry['origin']['kind']=='reviewed_proposal':
        return development_bundle({'id':entry['origin']['source_case_id'],'language':language},source)
    modules = teacher_modules(); ref = modules['verify_refactors']
    files = {}
    if case in ref.JAVA:
        method = 'price' if case=='java-refactor-01' else 'decide'
        files['Candidate.java'] = ref.JAVA[case].replace('METHOD',ref.extract_method(source,method))
    elif case=='python-refactor-02':
        files['Candidate.py'] = ref.unfence(source)+'\n'+ref.PY_TESTS
    elif case in modules['expansion_contracts'].CONTRACTS:
        files['Candidate.py'] = ref.unfence(source)+'\n'+modules['expansion_contracts'].CONTRACTS[case]
    elif case in modules['failure_contracts'].CONTRACTS:
        files['Candidate.py'] = ref.unfence(source)+'\n'+modules['failure_contracts'].CONTRACTS[case]
    elif case.startswith(('java-div-','python-div-','sql-div-')):
        if language=='python':
            files['Candidate.py'] = source+'\n'+row['contract']+'\n'
        else:
            name,content = modules['diverse_contracts'].build_source(row,source)
            files[name] = content
            if language=='sql':
                files['fixture.json'] = json.dumps({'setup':row['setup'],'expected':row['expected'],
                                                   'reference_solution':source})
    else:
        raise ValueError('Unsupported Teacher contract')
    return {'language':language,'image':IMAGES[language],'command':COMMANDS[language],'files':files,
            'contract_sha256':{name+'.py':sha((CONTRACT_ROOT/(name+'.py')).read_bytes()) for name in modules}}


def verify_corpus(root,budget,corpus_id,context,sandbox_factory=DockerSandbox):
    root = Path(root).resolve(strict=True)
    budget = min(budget, MAX_INPUT)
    manifest = check(root,corpus_id,input_budget=budget*3//4)
    path = 'experiments/corpora/'+corpus_id+'/corpus.jsonl'
    entries,artifact = read_artifact(Path(root).resolve(),path,budget//4)
    sandbox = sandbox_factory(context['folder'],context['attempt'],context['ram_mb'],
                              context['remaining'],context['input_capacity'])
    result = {'status':'blocked','errors':[],'checks':[],'evidence_artifact':artifact,
              'corpus_id':corpus_id,'expected_checks':56,'training_eligible':False,
              'scope':'Fresh verification of all 56 candidate references; no model evaluation',
              'corpus_manifest_sha256':sha(encoded(manifest))}
    try:
        result['preflight'] = sandbox.preflight([IMAGES[e['example']['language']] for e in entries])
    except (SandboxError,ValueError,OSError) as exc:
        result.update(reason=getattr(exc,'status','blocked'),errors=[str(exc)])
        return result
    journal = Path(context['folder']).resolve(strict=True)
    require(journal.is_relative_to(root/'local_autopilot'), 'Progress must stay inside the local journal')
    progress_path = journal/(context['attempt']+'.corpus-progress.jsonl')
    infrastructure_errors = 0
    with progress_path.open('xb') as progress:
        for index,entry in enumerate(entries):
            try:
                prepared = prepare_entry(entry)
                outcome = sandbox.run(prepared,index)
            except (ValueError,KeyError) as exc:
                outcome = {'status':'preparation_error','passed':False,'error':str(exc)[:500]}
            row = {'id':entry['id'],'variant':'reference',
                   'candidate_sha256':sha(entry['example']['reference_solution'].encode()),
                   'verification':outcome}
            progress.write(encoded(row)); progress.flush(); os.fsync(progress.fileno())
            result['checks'].append(row)
            functional = outcome.get('status') in ('passed','failed')
            if functional:
                infrastructure_errors = 0
            else:
                infrastructure_errors += 1
            if outcome.get('status')!='passed' or outcome.get('passed') is not True:
                result['errors'].append(entry['id']+': '+outcome.get('status','unknown'))
            if outcome.get('status')=='cleanup_failed':
                result['cleanup_failed'] = True
            if result.get('cleanup_failed') or infrastructure_errors>=context['consecutive_errors']:
                break
    checks = result['checks']
    passed = sum(r['verification'].get('status')=='passed' and r['verification'].get('passed') is True for r in checks)
    failed = sum(r['verification'].get('status')=='failed' for r in checks)
    complete = len(checks)==56
    result['corpus_summary'] = {'total':56,'passed':passed,'failed':failed,
                                'unverified':56-passed-failed,'complete':complete}
    result['status'] = 'ok' if complete and passed==56 and not result['errors'] else 'failed'
    result['progress_artifact'] = {'path':str(progress_path.relative_to(Path(root).resolve())),
                                  'sha256':sha(progress_path.read_bytes())}
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('build','check'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    parser.add_argument('--id',required=True)
    parser.add_argument('--proposal')
    args = parser.parse_args(argv)
    try:
        if args.action=='build':
            require(args.proposal is not None,'build requires --proposal')
            folder = build(args.root,args.proposal,args.id)
            print('Created separate candidate corpus:',folder.relative_to(args.root.resolve()))
        else:
            require(args.proposal is None,'check reads the proposal from the manifest')
            manifest = check(args.root,args.id)
            print('Corpus integrity OK:',manifest['total'],'references')
        print('Training eligible: false | original Teacher: unchanged | training performed: false')
        return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('BLOQUEADO:',exc); return 2


if __name__=='__main__':
    raise SystemExit(main())
