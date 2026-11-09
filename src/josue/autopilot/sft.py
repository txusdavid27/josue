"""Experimental MLX chat-format SFT export from a recorded, fully verified corpus.

Pure local data preparation. Never calls Docker, models, trainers, network or shell.
"""
import argparse
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from .controller import attempt_start_files, encoded
from .corpus import check as check_corpus, prepare_entry
from .development import normalize
from .policy import Policy
from .proposal import (ATTEMPT_ID, DIGEST, MAX_INPUT, PROPOSAL_ID, RUN_ID,
                       EvidenceReader, require, sha)
from .tasks import BENCHMARKS

SYSTEM = 'Eres un desarrollador backend senior. Respeta estrictamente el contrato y devuelve código correcto, sin explicaciones.'
ALGORITHM = 'sha256-hamilton-language-origin-v1'


def validate_seed(seed):
    require(type(seed) is int and 0 <= seed <= 2**32-1, 'Seed must be an integer 0..2**32-1')


def quotas(counts, slots):
    """Hamilton allocation using integers and lexical tie-breaking, no RNG state."""
    total = sum(counts.values())
    result = {key: slots*count//total for key, count in counts.items()}
    ranked = sorted(counts, key=lambda key: (-(slots*counts[key] % total), key))
    for key in ranked[:slots-sum(result.values())]:
        result[key] += 1
    return result


def split_entries(entries, seed=42):
    validate_seed(seed)
    require(len(entries) == 56, 'This export profile requires 56 verified references')
    ids, prompts, answers = set(), set(), set()
    strata = defaultdict(list)
    for entry in entries:
        row = entry['example']
        prompt, answer = normalize(row['prompt']), normalize(row['reference_solution'])
        require(entry['id'] not in ids, 'Duplicate SFT ID')
        require(prompt not in prompts, 'Duplicate normalized SFT prompt')
        require(answer not in answers, 'Duplicate normalized reference: review grouping before export')
        ids.add(entry['id']); prompts.add(prompt); answers.add(answer)
        strata[(row['language'], entry['origin']['kind'])].append(entry)
    language_counts = Counter(e['example']['language'] for e in entries)
    validation_total = (len(entries)+2)//5
    language_slots = quotas(language_counts, validation_total)
    train, valid = [], []
    for language in sorted(language_counts):
        require(0 < language_slots[language] < language_counts[language], 'Language missing from a split')
        origins = {origin: len(group) for (lang, origin), group in strata.items() if lang == language}
        origin_slots = quotas(origins, language_slots[language])
        for origin in sorted(origins):
            group = strata[(language, origin)]
            slots = origin_slots[origin]
            require(0 < slots < len(group), 'Origin/language stratum missing from a split')
            ranked = sorted(group, key=lambda e: sha(f'{seed}\0assignment\0{e["id"]}'.encode()))
            valid.extend(ranked[:slots]); train.extend(ranked[slots:])
    def ordered(group, name):
        return sorted(group, key=lambda e: sha(f'{seed}\0{name}\0{e["id"]}'.encode()))
    require(len(valid) == validation_total and len(train)+len(valid) == 56, 'Invalid split counts')
    return ordered(train, 'train'), ordered(valid, 'valid')


def verified_entries(root, corpus_id, run_id, reader):
    require(isinstance(run_id, str) and RUN_ID.fullmatch(run_id), 'Invalid corpus validation run ID')
    manifest = check_corpus(root, corpus_id, input_budget=MAX_INPUT//3)
    prefix = 'local_autopilot/'+run_id+'/'
    folder = reader.root/'local_autopilot'/run_id
    require(not folder.is_symlink(), 'Symlink validation folder forbidden')
    events = sorted(folder.glob('attempt-*.event.jsonl'))
    require(len(events) == 1, 'Select a corpus verification run with one completed attempt')
    event, event_sha = reader.json(prefix+events[0].name)
    attempt = event.get('attempt')
    require(isinstance(attempt, str) and ATTEMPT_ID.fullmatch(attempt), 'Invalid validation attempt')
    require(events[0].name == attempt+'.event.jsonl', 'Event filename mismatch')
    require({p.name for p in attempt_start_files(folder)} == {attempt+'.jsonl'}, 'Additional/unfinished attempt')
    config, config_sha = reader.json(prefix+'run.json')
    require(config.get('id') == run_id and config.get('task') == 'verify-corpus'
            and config.get('corpus') == corpus_id, 'Validation is not for the selected corpus')
    Policy(**config['policy'])
    implementation = config.get('implementation_sha256')
    require(isinstance(implementation, str) and DIGEST.fullmatch(implementation), 'Missing implementation hash')
    require(event.get('id') == run_id and event.get('task') == 'verify-corpus'
            and event.get('status') == 'ok', 'Corpus verification failed')
    result = event['result']
    require(sha(encoded(result)) == event.get('result_sha256'), 'Validation result hash mismatch')
    require(result.get('status') == 'ok' and result.get('errors') == []
            and not result.get('cleanup_failed') and result.get('corpus_id') == corpus_id,
            'Corpus validation has errors')
    expected = dict(total=56, passed=56, failed=0, unverified=0, complete=True)
    summary = result.get('corpus_summary')
    require(summary == expected and summary.get('complete') is True
            and all(type(summary[k]) is int for k in expected if k != 'complete'), 'Corpus is not 56/56 verified')
    require(result.get('corpus_manifest_sha256') == sha(encoded(manifest)), 'Corpus manifest changed')
    corpus_path = 'experiments/corpora/'+corpus_id+'/corpus.jsonl'
    raw = reader.read(corpus_path)
    entries = [json.loads(line) for line in raw.splitlines() if line.strip()]
    artifact = dict(path=corpus_path, bytes=len(raw), rows=len(entries), sha256=sha(raw))
    require(result.get('evidence_artifact') == artifact and artifact['sha256'] == manifest['corpus_sha256'],
            'Validated corpus bytes changed')
    checks = result.get('checks')
    require(len(entries) == 56 and isinstance(checks, list) and len(checks) == 56
            and result.get('expected_checks') == 56, 'Incomplete verification checks')
    progress_path = prefix+attempt+'.corpus-progress.jsonl'
    require(result.get('progress_artifact', {}).get('path') == progress_path, 'Unexpected progress path')
    progress = reader.read(progress_path)
    require(sha(progress) == result['progress_artifact']['sha256']
            and [json.loads(line) for line in progress.splitlines() if line.strip()] == checks,
            'Verification progress changed')
    container = 'josue-ap-'+attempt[8:]
    start, _ = reader.json(prefix+attempt+'.jsonl')
    intent, _ = reader.json(prefix+attempt+'.container-intent.json')
    receipt, receipt_sha = reader.json(prefix+attempt+'.cleanup.json')
    require(start.get('attempt') == attempt and start.get('state') == 'started', 'Missing start record')
    require(intent.get('attempt') == attempt and intent.get('container') == container, 'Container intent mismatch')
    require(receipt.get('attempt') == attempt and receipt.get('cleanup', {}).get('container') == container
            and receipt['cleanup'].get('status') in ('absent', 'removed'), 'Final cleanup not verified')
    preflight = result.get('preflight', {})
    require(preflight.get('endpoint') == 'unix:///var/run/docker.sock', 'Unexpected Docker endpoint')
    daemon = preflight.get('daemon', {})
    require(daemon.get('OSType') == 'linux' and all(daemon.get(k) is True for k in
            ('MemoryLimit', 'SwapLimit', 'PidsLimit', 'CpuCfsQuota')), 'Missing declared Docker limits')
    evidence = {}
    for index, (entry, observed) in enumerate(zip(entries, checks)):
        row = entry['example']
        require(observed.get('id') == entry['id'] and observed.get('variant') == 'reference', 'Control ID mismatch')
        require(observed.get('candidate_sha256') == sha(row['reference_solution'].encode()), 'Reference changed')
        check = observed['verification']
        require(check.get('status') == 'passed' and check.get('passed') is True
                and type(check.get('exit_code')) is int and check['exit_code'] == 0, 'Reference not verified')
        require(check.get('cleanup', {}).get('status') == 'removed'
                and check['cleanup'].get('container') == container, 'Per-reference cleanup missing')
        prepared = prepare_entry(entry)
        require(check.get('image_id') == preflight.get('image_ids', {}).get(prepared['image'])
                and isinstance(check.get('image_id'), str)
                and check['image_id'].startswith('sha256:') and DIGEST.fullmatch(check['image_id'][7:]),
                'Pinned image mismatch')
        require(check.get('contract_sha256') == prepared['contract_sha256'], 'Contracts changed since verification')
        inputs = {name: sha(text.encode()) for name, text in prepared['files'].items()}
        require(check.get('inputs_sha256') == inputs, 'Prepared inputs changed')
        for name, digest in inputs.items():
            require(sha(reader.read(prefix+attempt+'.inputs/'+str(index)+'/'+name)) == digest,
                    'Retained verification input changed')
        evidence[entry['id']] = dict(check_index=index, check_sha256=sha(encoded(observed)),
                                     image_id=check['image_id'], contract_sha256=prepared['contract_sha256'])
    exclusions = []
    source_ids = {e['id'] for e in entries}
    source_prompts = {normalize(e['example']['prompt']) for e in entries}
    for name in BENCHMARKS:
        path = 'experiments/distillation/'+name+'.jsonl'
        raw = reader.read(path)
        holdout = [json.loads(line) for line in raw.splitlines() if line.strip()]
        exclusions.append(dict(path=path, bytes=len(raw), rows=len(holdout), sha256=sha(raw)))
        require(not source_ids.intersection(r['id'] for r in holdout)
                and not source_prompts.intersection(normalize(r['prompt']) for r in holdout), 'Holdout leakage')
    require(exclusions == manifest['holdout_exclusions'], 'Reserved benchmarks changed')
    provenance = dict(run_id=run_id, attempt=attempt, event_sha256=event_sha, config_sha256=config_sha,
                      result_sha256=event['result_sha256'], cleanup_receipt_sha256=receipt_sha,
                      progress_sha256=sha(progress), recorded_implementation_sha256=implementation,
                      verified_at_utc=event['utc'])
    return entries, manifest, artifact, evidence, provenance, exclusions


def assemble(root, corpus_id, run_id, export_id, seed=42, _reader=None, _exporter_sha=None):
    validate_seed(seed)
    require(isinstance(export_id, str) and PROPOSAL_ID.fullmatch(export_id), 'Invalid export ID')
    reader = _reader if _reader is not None else EvidenceReader(root, MAX_INPUT*2//3)
    entries, corpus, artifact, evidence, validation, exclusions = verified_entries(root, corpus_id, run_id, reader)
    train, valid = split_entries(entries, seed)
    output, audit, split_stats = {}, [], {}
    for split, selected in (('train', train), ('valid', valid)):
        records = []
        for index, entry in enumerate(selected):
            row = entry['example']
            record = {'messages': [{'role': 'system', 'content': SYSTEM},
                                   {'role': 'user', 'content': row['prompt']},
                                   {'role': 'assistant', 'content': row['reference_solution']}]}
            records.append(encoded(record))
            audit.append({'id': entry['id'], 'split': split, 'row_index': index,
                          'language': row['language'], 'origin': entry['origin'],
                          'record_sha256': sha(encoded(record)), 'source_entry_sha256': sha(encoded(entry)),
                          'prompt_sha256': sha(row['prompt'].encode()),
                          'normalized_prompt_sha256': sha(normalize(row['prompt']).encode()),
                          'reference_sha256': sha(row['reference_solution'].encode()),
                          'validation_run_id': run_id, 'verification': evidence[entry['id']]})
        output[split+'.jsonl'] = b''.join(records)
        split_stats[split] = {'count': len(selected),
                              'languages': dict(sorted(Counter(e['example']['language'] for e in selected).items())),
                              'strata': {language+'/'+origin: sum(e['example']['language'] == language
                                  and e['origin']['kind'] == origin for e in selected)
                                  for language, origin in sorted({(e['example']['language'], e['origin']['kind']) for e in entries})}}
    output['audit.jsonl'] = b''.join(encoded(row) for row in audit)
    readme = ('# Exportación SFT experimental — sin entrenamiento\n\n'
              f'ID: {export_id}; corpus: {corpus_id}; validación: {run_id}.\n\n'
              '45 ejemplos train y 11 valid; semilla '+str(seed)+'. '
              'Reparto determinista por lenguaje y origen; referencias y prompts normalizados únicos.\n\n'
              'train.jsonl y valid.jsonl contienen solo messages con roles system/user/assistant, '
              'en el formato del preparador MLX existente. audit.jsonl vincula cada fila con su '
              'fuente, hash y control Docker aprobado. manifest.json fija versiones y hashes.\n\n'
              'Preparar datos no autoriza ni ejecuta entrenamiento. No se cargó un modelo '
              'ni se midieron tokens o pérdida. El conteo de ejemplos no es una mejora del modelo. '
              'valid es validación interna pequeña; ambos benchmarks reservados permanecen fuera.\n').encode()
    output['README.md'] = readme
    exporter_sha = sha(Path(__file__).read_bytes()) if _exporter_sha is None else _exporter_sha
    require(isinstance(exporter_sha, str) and DIGEST.fullmatch(exporter_sha), 'Invalid recorded exporter hash')
    manifest = {'schema_version': 1, 'export_id': export_id, 'status': 'prepared_not_trained',
                'training_authorized': False, 'training_performed': False, 'model_loaded': False,
                'format': 'mlx_chat_messages', 'token_counts': 'NO MEDIDO', 'seed': seed,
                'split_algorithm': ALGORITHM, 'validation_target_fraction': '1/5',
                'counts': split_stats, 'total': 56, 'corpus_id': corpus_id,
                'source_corpus': artifact, 'source_corpus_manifest_sha256': sha(encoded(corpus)),
                'validation': validation, 'holdout_exclusions': exclusions,
                'exporter_sha256': exporter_sha,
                'files': {name: {'sha256': sha(raw), 'bytes': len(raw)} for name, raw in output.items()},
                'limitations': ['Normalized exact leakage checks are not semantic independence proofs.',
                                'Validation is internal; no new model quality measurement.',
                                'Local hashes are integrity evidence, not signatures.']}
    output['manifest.json'] = encoded(manifest)
    return output


def destination(root, export_id):
    require(isinstance(export_id, str) and PROPOSAL_ID.fullmatch(export_id), 'Invalid export ID')
    root = Path(root).resolve(strict=True)
    folder = root/('local_sft_'+export_id)
    require(not folder.is_symlink(), 'Symlink export forbidden')
    return folder


def build(root, corpus_id, run_id, export_id, seed=42):
    folder = destination(root, export_id)
    require(not folder.exists(), 'SFT export exists; never overwrite, choose a new version')
    files = assemble(root, corpus_id, run_id, export_id, seed)
    folder.mkdir(mode=0o700)
    for name, raw in files.items():
        with (folder/name).open('xb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return folder


def check(root, export_id):
    folder = destination(root, export_id)
    reader = EvidenceReader(root, MAX_INPUT*2//3)
    prefix = folder.relative_to(reader.root).as_posix()+'/'
    manifest, _ = reader.json(prefix+'manifest.json')
    expected = assemble(root, manifest['corpus_id'], manifest['validation']['run_id'], export_id,
                        manifest['seed'], _reader=reader, _exporter_sha=manifest['exporter_sha256'])
    for name, raw in expected.items():
        require(reader.read(prefix+name) == raw, 'Export differs from verified deterministic split: '+name)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check'))
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--id', required=True)
    parser.add_argument('--corpus')
    parser.add_argument('--run')
    parser.add_argument('--seed', type=int, default=None)
    args = parser.parse_args(argv)
    try:
        if args.action == 'build':
            require(args.corpus is not None and args.run is not None, 'build requires --corpus and --run')
            seed = 42 if args.seed is None else args.seed
            folder = build(args.root, args.corpus, args.run, args.id, seed)
            print('Created experimental SFT:', folder.relative_to(args.root.resolve()))
        else:
            require(args.corpus is None and args.run is None and args.seed is None,
                    'check reads corpus/run/seed from the existing export')
            check(args.root, args.id)
            print('SFT integrity OK:', args.id)
        print('Train: 45 | valid: 11 | training authorized: false | training performed: false')
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print('BLOQUEADO:', exc)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
