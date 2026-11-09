"""Re-verify saved candidates in local Docker; never generate or train a model."""
import hashlib
import re
from pathlib import Path

from .contracts import bundle
from .sandbox import DockerSandbox, SandboxError
from .tasks import BENCHMARKS, read_artifact

EVIDENCE = re.compile(r'^local_mlx_compare[a-zA-Z0-9_-]*\.jsonl$')


def candidates(root, budget, evidence):
    if not isinstance(evidence, str) or not EVIDENCE.fullmatch(evidence):
        raise ValueError('Evidence must be a local_mlx_compare*.jsonl basename')
    benchmarks = []
    for name in BENCHMARKS:
        cases, manifest = read_artifact(root, 'experiments/distillation/' + name + '.jsonl', budget)
        budget -= manifest['bytes']
        ids = [c.get('id') for c in cases]
        if (any(not isinstance(i, str) or not i for i in ids)
                or len(set(ids)) != len(ids)):
            raise ValueError('Invalid benchmark IDs')
        benchmarks.append(({c['id']: c for c in cases}, manifest))
    rows, manifest = read_artifact(root, evidence, budget)
    indexed = {'base': {}, 'lora': {}}
    for row in rows:
        variant, case = row.get('variant'), row.get('id')
        answer = row.get('response')
        if (not isinstance(variant, str) or variant not in indexed
                or not isinstance(case, str) or not case or case in indexed[variant]
                or not isinstance(answer, str) or not answer.strip()
                or len(answer.encode()) > 65536):
            raise ValueError('Duplicate, malformed or missing saved candidate response')
        indexed[variant][case] = row
    if not indexed['base'] or indexed['base'].keys() != indexed['lora'].keys():
        raise ValueError('Saved candidates must be paired by variant')
    for cases, benchmark in benchmarks:
        if cases.keys() == indexed['base'].keys():
            ordered = [(cases[name], indexed[v][name]) for name in sorted(cases)
                       for v in ('base', 'lora')]
            return ordered, manifest, benchmark
    raise ValueError('Saved candidate IDs must exactly match a reserved benchmark')


def verify(root, budget, evidence, context, sandbox_factory=DockerSandbox):
    root = Path(root).resolve()
    pairs, manifest, benchmark = candidates(root, budget, evidence)
    sandbox = sandbox_factory(context['folder'], context['attempt'], context['ram_mb'],
                              context['remaining'], context['input_capacity'])
    prepared = []
    for case, row in pairs:
        try:
            prepared.append((case, row, bundle(case, row['response']), None))
        except (ValueError, KeyError) as exc:
            prepared.append((case, row, None, {'status': 'syntax_or_extraction_error',
                                              'passed': False, 'error': str(exc)[:500]}))
    images = [b['image'] for _, _, b, _ in prepared if b is not None]
    try:
        preflight = sandbox.preflight(images)
    except (SandboxError, ValueError, OSError) as exc:
        return {'status': 'blocked', 'errors': [str(exc)], 'evidence_artifact': manifest,
                'benchmark_artifact': benchmark, 'checks': [],
                'reason': getattr(exc, 'status', 'blocked'),
                'scope': 'No saved candidate executed; Docker preflight did not pass'}
    checks = []
    infrastructure_errors = 0
    errors = []
    for index, (case, row, prepared_bundle, error) in enumerate(prepared):
        check = error if error is not None else sandbox.run(prepared_bundle, index)
        checks.append({'id': case['id'], 'variant': row['variant'],
                       'candidate_sha256': hashlib.sha256(row['response'].encode()).hexdigest(),
                       'verification': check})
        if check['status'] not in ('passed', 'failed', 'syntax_or_extraction_error'):
            infrastructure_errors += 1
        else:
            infrastructure_errors = 0
        if (check['status'] == 'cleanup_failed'
                or infrastructure_errors >= context['consecutive_errors']):
            errors.append('Stopped after infrastructure failure; remaining candidates not executed')
            break
    executed = all(r['verification']['status'] in ('passed', 'failed') for r in checks)
    complete = executed and len(checks) == len(pairs)
    result = {'status': 'ok' if complete else 'failed', 'errors': errors,
              'evidence_artifact': manifest, 'benchmark_artifact': benchmark,
              'preflight': preflight, 'checks': checks, 'expected_checks': len(pairs),
              'scope': 'New container verification of saved responses; no inference or training'}
    result['cleanup_failed'] = any(r['verification']['status'] == 'cleanup_failed' for r in checks)
    if complete:
        grouped = {v: {r['id']: r['verification']['passed'] for r in checks if r['variant'] == v}
                   for v in ('base', 'lora')}
        base, lora = grouped['base'], grouped['lora']
        wins = sorted(k for k in base if not base[k] and lora[k])
        losses = sorted(k for k in base if base[k] and not lora[k])
        result['comparisons'] = [{'artifact': manifest, 'benchmark_artifact': benchmark,
                                  'base_passed': sum(base.values()), 'lora_passed': sum(lora.values()),
                                  'total': len(base), 'improvements': wins, 'regressions': losses,
                                  'net_gain': sum(lora.values()) - sum(base.values())}]
        result['regression'] = bool(losses)
        result['no_improvement'] = sum(lora.values()) <= sum(base.values())
    return result
