"""Build/check a review-only Teacher proposal from recorded development evidence.

No Docker calls, model execution, training, merging or dependency installation.
Candidates are nested deliberately: legacy Teacher/SFT readers reject this format.
"""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path

from .controller import encoded
from .development import MUTANTS, load_cases, prepare_bundle
from .policy import Policy

RUN_ID = re.compile(r'^ap-[a-f0-9]{32}$')
ATTEMPT_ID = re.compile(r'^attempt-[a-f0-9]{32}$')
PROPOSAL_ID = re.compile(r'^[a-z0-9][a-z0-9_-]{2,79}$')
DIGEST = re.compile(r'^[a-f0-9]{64}$')
MAX_INPUT = 8 * 1024**2


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class EvidenceReader:
    def __init__(self, root, limit=MAX_INPUT // 2):
        self.root = Path(root).resolve(strict=True)
        # The other half is reserved for development/exclusion loading below.
        require(type(limit) is int and 0 < limit <= MAX_INPUT, 'Invalid evidence input limit')
        self.remaining = limit

    def read(self, relative):
        path = self.root / relative
        if (Path(relative).is_absolute() or '..' in Path(relative).parts
                or path.is_symlink() or not path.resolve().is_relative_to(self.root)
                or not stat.S_ISREG(path.stat().st_mode)):
            raise ValueError('Unsafe evidence path')
        with path.open('rb') as stream:
            raw = stream.read(self.remaining + 1)
        if len(raw) > self.remaining:
            raise ValueError('Evidence input budget exceeded')
        self.remaining -= len(raw)
        return raw

    def json(self, relative):
        raw = self.read(relative)
        value = json.loads(raw)
        if not isinstance(value, dict):
            raise ValueError('Evidence must be a JSON object')
        return value, sha(raw)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def assemble(root, run_id, proposal_id, _reader=None, _source_budget=MAX_INPUT // 2):
    require(isinstance(run_id, str) and RUN_ID.fullmatch(run_id), 'Invalid validation run ID')
    require(isinstance(proposal_id, str) and PROPOSAL_ID.fullmatch(proposal_id), 'Invalid proposal ID')
    reader = _reader if _reader is not None else EvidenceReader(root)
    rows, dataset, exclusions = load_cases(reader.root, _source_budget)
    folder = reader.root / 'local_autopilot' / run_id
    require(not folder.is_symlink(), 'Symlink validation folder forbidden')
    prefix = 'local_autopilot/' + run_id + '/'
    events = sorted(folder.glob('attempt-*.event.jsonl'))
    require(len(events) == 1, 'Select a validation run with exactly one completed attempt')
    event, event_sha = reader.json(prefix + events[0].name)
    attempt = event.get('attempt')
    require(isinstance(attempt, str) and ATTEMPT_ID.fullmatch(attempt), 'Invalid attempt ID')
    require(events[0].name == attempt + '.event.jsonl', 'Journal/attempt name mismatch')
    config, config_sha = reader.json(prefix + 'run.json')
    require(config.get('id') == run_id and config.get('task') == 'verify-dev', 'Not a development run')
    Policy(**config['policy'])
    implementation = config.get('implementation_sha256')
    require(isinstance(implementation, str) and DIGEST.fullmatch(implementation), 'Missing implementation hash')
    require(event.get('id') == run_id and event.get('task') == 'verify-dev'
            and event.get('status') == 'ok', 'Development verification did not complete successfully')
    result = event['result']
    require(sha(encoded(result)) == event.get('result_sha256'), 'Result hash mismatch')
    require(result.get('status') == 'ok' and result.get('errors') == []
            and result.get('training_eligible') is False and not result.get('cleanup_failed'),
            'Development result has errors or unexpected eligibility')
    require(result.get('evidence_artifact') == dataset, 'Development dataset changed since validation')
    require(result.get('exclusion_artifacts') == exclusions, 'Exclusion artifacts changed since validation')
    summary = result.get('development_summary')
    expected_summary = dict(reference_passed=6, reference_total=6, mutants_rejected=12,
                            mutants_total=12, complete=True)
    require(summary == expected_summary, 'Incomplete reference/mutation validation')
    require(summary.get('complete') is True and all(type(summary[k]) is int for k in expected_summary if k != 'complete'),
            'Invalid development counters')
    checks = result.get('checks')
    require(isinstance(checks, list) and len(checks) == 18 and result.get('expected_checks') == 18,
            'Expected all 18 development controls')
    starts = list(folder.glob('attempt-*.jsonl'))
    require({p.name for p in starts} == {attempt + '.jsonl', attempt + '.event.jsonl'},
            'Additional or unfinished attempts present')
    start, _ = reader.json(prefix + attempt + '.jsonl')
    require(start.get('attempt') == attempt and start.get('state') == 'started', 'Missing start record')
    intent, _ = reader.json(prefix + attempt + '.container-intent.json')
    container = 'josue-ap-' + attempt[8:]
    require(intent.get('attempt') == attempt and intent.get('container') == container, 'Container intent mismatch')
    receipt, receipt_sha = reader.json(prefix + attempt + '.cleanup.json')
    require(receipt.get('attempt') == attempt and receipt.get('cleanup', {}).get('container') == container
            and receipt['cleanup'].get('status') in ('absent', 'removed'), 'Final cleanup not confirmed')
    by_id = {row['id']: row for row in rows}
    expected_keys = {(row['id'], variant) for row in rows for variant in ('reference', *MUTANTS[row['id']])}
    seen, references = set(), {}
    for index, check in enumerate(checks):
        key = (check.get('id'), check.get('variant'))
        require(key in expected_keys and key not in seen, 'Duplicate or unexpected control')
        seen.add(key)
        row = by_id[key[0]]
        expected = key[1] == 'reference'
        source = row['reference_solution'] if expected else MUTANTS[key[0]][key[1]]
        require(check.get('candidate_sha256') == sha(source.encode()), 'Reference/mutant source changed')
        verification = check['verification']
        require(check.get('expected_passed') is expected and check.get('expectation_met') is True
                and verification.get('passed') is expected
                and verification.get('status') == ('passed' if expected else 'failed'),
                'Reference failed or mutation survived')
        code = verification.get('exit_code')
        require(type(code) is int and (code == 0) == expected, 'Missing or inconsistent container exit code')
        cleanup = verification.get('cleanup', {})
        require(cleanup.get('status') == 'removed' and cleanup.get('container') == container,
                'Per-control cleanup not confirmed')
        require(isinstance(verification.get('image_id'), str)
                and re.fullmatch(r'sha256:[a-f0-9]{64}', verification['image_id']), 'Missing pinned image')
        prepared = prepare_bundle(row, source)
        require(verification['image_id'] == result.get('preflight', {}).get('image_ids', {}).get(prepared['image']),
                'Verified image differs from pinned preflight image')
        require(prepared['contract_sha256'] == verification.get('contract_sha256'), 'Development contracts changed')
        expected_inputs = {name: sha(text.encode()) for name, text in prepared['files'].items()}
        require(verification.get('inputs_sha256') == expected_inputs, 'Prepared input hash mismatch')
        for name, digest in expected_inputs.items():
            raw = reader.read(prefix + attempt + '.inputs/' + str(index) + '/' + name)
            require(sha(raw) == digest, 'Retained input changed or missing')
        if expected:
            references[row['id']] = dict(image_id=verification['image_id'],
                                         candidate_sha256=check['candidate_sha256'],
                                         inputs_sha256=expected_inputs,
                                         contract_sha256=prepared['contract_sha256'])
    require(seen == expected_keys, 'Missing reference or mutation control')
    preflight = result.get('preflight', {})
    require(preflight.get('endpoint') == 'unix:///var/run/docker.sock', 'Unexpected verification endpoint')
    daemon = preflight.get('daemon', {})
    require(daemon.get('OSType') == 'linux' and all(daemon.get(k) is True for k in
            ('MemoryLimit', 'SwapLimit', 'PidsLimit', 'CpuCfsQuota')), 'Missing declared daemon resource support')
    require(all(ref['image_id'] in preflight.get('image_ids', {}).values() for ref in references.values()),
            'Verified image differs from preflight')
    candidates = []
    for row in rows:
        candidate_id = row['id'].replace('-dev-', '-candidate-')
        # This nested schema is intentionally not a legacy Teacher record.
        candidates.append({'id': candidate_id, 'language': row['language'],
                           'purpose': 'teacher_candidate_proposal', 'training_eligible': False,
                           'promotion_status': 'pending_review',
                           'candidate': {'prompt': row['prompt'], 'reference_solution': row['reference_solution']},
                           'provenance': {'source_case_id': row['id'], 'source_dataset': dataset,
                                          'validation_run_id': run_id, 'validation_attempt': attempt,
                                          'verification': references[row['id']]}})
    # Check proposed IDs as well as the source IDs already checked by load_cases.
    proposed_ids = {row['id'] for row in candidates}
    for artifact in exclusions:
        existing = [json.loads(line) for line in reader.read(artifact['path']).splitlines() if line.strip()]
        require(not proposed_ids.intersection(r['id'] for r in existing), 'Proposed ID overlaps existing corpus')
    candidate_raw = b''.join(encoded(row) for row in candidates)
    review = ('# Propuesta Teacher — nulabilidad v1\n\n'
              f'ID: {proposal_id}\n\nSeis candidatos: tres Python y tres SQLite. '
              'Solo referencias correctas; no contiene mutantes.\n\n'
              f'Validación de origen: {run_id}; referencias 6/6 y mutantes rechazados 12/12.\n\n'
              'Estado: propuesta para revisión, training_eligible=false. '
              'No combina ni sustituye los 50 Teacher, no crea train/valid y no entrena.\n\n'
              'Las referencias están anidadas bajo candidate; los lectores Teacher/SFT '
              'actuales rechazan este formato. La promoción requiere una transformación '
              'y validación separadas, sin usar los benchmarks como material Teacher.\n\n'
              'Los hashes verifican integridad respecto al journal local, no autenticidad '
              'frente a un atacante que pueda reescribir todos los artefactos. '
              'No se afirma mejora del modelo ni independencia semántica universal.\n').encode()
    manifest = {'schema_version': 1, 'proposal_id': proposal_id, 'status': 'proposal_only',
                'candidate_count': 6, 'languages': {'python': 3, 'sql': 3},
                'training_eligible': False, 'training_performed': False, 'merged_into_teacher': False,
                'candidates_sha256': sha(candidate_raw), 'review_sha256': sha(review),
                'source_dataset': dataset, 'exclusion_artifacts': exclusions,
                'validation': {'run_id': run_id, 'attempt': attempt, 'event_sha256': event_sha,
                               'config_sha256': config_sha, 'cleanup_receipt_sha256': receipt_sha,
                               'result_sha256': event['result_sha256'],
                               'recorded_implementation_sha256': implementation,
                               'summary': summary, 'verified_at_utc': event['utc']}}
    return candidate_raw, encoded(manifest), review


def destination(root, proposal_id):
    require(isinstance(proposal_id, str) and PROPOSAL_ID.fullmatch(proposal_id), 'Invalid proposal ID')
    root = Path(root).resolve(strict=True)
    parent = root / 'experiments' / 'proposals'
    require(not parent.is_symlink() and parent.resolve().is_relative_to(root), 'Unsafe proposal parent')
    return parent / proposal_id


def build(root, run_id, proposal_id):
    folder = destination(root, proposal_id)
    require(not folder.exists() and not folder.is_symlink(), 'Proposal exists; choose a new version, never overwrite')
    candidates, manifest, review = assemble(root, run_id, proposal_id)
    folder.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir(mode=0o700)
    # Manifest last: an interrupted export is incomplete and cannot pass check.
    for name, raw in (('candidates.jsonl', candidates), ('REVIEW.md', review), ('manifest.json', manifest)):
        with (folder/name).open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
    return folder


def check(root, proposal_id, input_budget=MAX_INPUT):
    folder = destination(root, proposal_id)
    require(not folder.is_symlink(), 'Symlink proposal folder forbidden')
    require(type(input_budget) is int and 2 <= input_budget <= MAX_INPUT, 'Invalid proposal input budget')
    reader = EvidenceReader(root, input_budget // 2)
    prefix = folder.relative_to(reader.root).as_posix() + '/'
    manifest, _ = reader.json(prefix + 'manifest.json')
    expected = assemble(root, manifest['validation']['run_id'], proposal_id, _reader=reader, _source_budget=input_budget // 2)
    for name, raw in zip(('candidates.jsonl', 'manifest.json', 'REVIEW.md'), expected):
        actual = reader.read(prefix + name)
        require(actual == raw, 'Proposal differs from verified source: ' + name)
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('build', 'check'))
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--id', required=True)
    parser.add_argument('--run', help='Completed verify-dev run ID, required for build')
    args = parser.parse_args(argv)
    try:
        if args.action == 'build':
            if args.run is None:
                raise ValueError('build requires --run')
            folder = build(args.root, args.run, args.id)
            print('Created review-only proposal:', folder.relative_to(args.root.resolve()))
        else:
            if args.run is not None:
                raise ValueError('check obtains --run from the proposal manifest')
            value = check(args.root, args.id)
            print('Proposal OK:', value['proposal_id'], '| candidates:', value['candidate_count'])
        print('Training eligible: false | merged: false | training performed: false')
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print('BLOQUEADO:', exc)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
