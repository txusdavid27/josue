"""Deterministic data readers: never import or execute repository/model content."""
import hashlib
import json
from pathlib import Path

TEACHERS = ('teacher_refactor_3', 'teacher_diverse_v1', 'teacher_failure_v1',
            'teacher_expansion_v1')
BENCHMARKS = ('benchmark_holdout_v1', 'benchmark_holdout_v2')


def read_artifact(root, relative, budget):
    root = root.resolve()
    if budget < 0:
        raise ValueError('Cumulative input budget exceeded')
    path = root / relative
    if path.is_symlink() or not path.resolve().is_relative_to(root):
        raise ValueError('Symlink or path escape: ' + relative)
    with path.open('rb') as stream:
        raw = stream.read(budget + 1)
    if len(raw) > budget:
        raise ValueError('Input budget exceeded: ' + relative)
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    if not rows or any(not isinstance(row, dict) for row in rows):
        raise ValueError('Empty or malformed JSONL: ' + relative)
    return rows, {'path': relative, 'sha256': hashlib.sha256(raw).hexdigest(),
                  'bytes': len(raw), 'rows': len(rows)}


def audit(root, budget):
    manifests, errors, groups = [], [], {}
    for name in TEACHERS + BENCHMARKS:
        relative = 'experiments/distillation/' + name + '.jsonl'
        try:
            rows, manifest = read_artifact(root, relative, budget)
            budget -= manifest['bytes']
            manifests.append(manifest)
            ids = [r.get('id') for r in rows]
            if any(not isinstance(i, str) or not i for i in ids) or len(set(ids)) != len(ids):
                raise ValueError('Missing or duplicate IDs: ' + name)
            for row in rows:
                if (not isinstance(row.get('prompt'), str) or not row['prompt'].strip()
                        or row.get('language') not in ('python', 'java', 'sql')):
                    raise ValueError('Missing prompt or unsupported language: ' + name)
                if name in TEACHERS and (not isinstance(row.get('reference_solution'), str)
                                         or not row['reference_solution'].strip()):
                    raise ValueError('Missing Teacher reference solution: ' + name)
            groups[name] = rows
        except (OSError, ValueError) as exc:
            errors.append(str(exc))
    teachers = [r for name in TEACHERS for r in groups.get(name, [])]
    teacher_ids = [r['id'] for r in teachers]
    if len(set(teacher_ids)) != len(teacher_ids):
        errors.append('Duplicate IDs across Teacher datasets')
    teacher_prompts = {r.get('prompt') for r in teachers}
    for name in BENCHMARKS:
        for row in groups.get(name, []):
            if row['id'] in teacher_ids or row.get('prompt') in teacher_prompts:
                errors.append('Teacher/holdout overlap: ' + row['id'])
    return {'status': 'failed' if errors else 'ok', 'artifacts': manifests,
            'teacher_count': len(teachers), 'errors': errors,
            'scope': 'Schema, IDs, hashes and exact prompt leakage; no functional re-verification',
            'recommendations': ['Keep holdouts reserved; inspect failing contracts before proposing training.']}


def evaluate(root, budget):
    """Re-analyze saved paired verification evidence, without running candidates."""
    results, errors = [], []
    benchmarks = {}
    for name in BENCHMARKS:
        cases, manifest = read_artifact(root, 'experiments/distillation/' + name + '.jsonl', budget)
        budget -= manifest['bytes']
        ids = [c.get('id') for c in cases]
        if any(not isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
            raise ValueError('Invalid benchmark IDs')
        benchmarks[name] = (set(ids), manifest)
    paths = sorted(root.glob('local_mlx_compare*.jsonl'))
    if len(paths) > 100:
        raise ValueError('Too many evidence files')
    for path in paths:
        try:
            rows, manifest = read_artifact(root, path.name, budget)
            budget -= manifest['bytes']
            indexed = {'base': {}, 'lora': {}}
            for row in rows:
                variant, case = row.get('variant'), row.get('id')
                check = row.get('verification')
                if (variant not in indexed or not isinstance(case, str) or not case
                        or not isinstance(check, dict) or type(check.get('passed')) is not bool
                        or check.get('status') not in ('passed', 'failed')
                        or check['passed'] != (check['status'] == 'passed')
                        or case in indexed[variant]):
                    raise ValueError('Invalid, duplicate or unexecuted verification')
                indexed[variant][case] = check['passed']
            base, lora = indexed['base'], indexed['lora']
            if not base or base.keys() != lora.keys():
                raise ValueError('Unpaired evidence')
            expected = None
            for name in BENCHMARKS:
                ids, benchmark_manifest = benchmarks[name]
                if base.keys() == ids:
                    expected = name
                    break
            if expected is None:
                raise ValueError('Evidence does not match a complete reserved benchmark')
            wins = sorted(k for k in base if not base[k] and lora[k])
            regressions = sorted(k for k in base if base[k] and not lora[k])
            results.append({'artifact': manifest, 'benchmark': expected, 'benchmark_artifact': benchmarks[expected][1],
                            'base_passed': sum(base.values()), 'lora_passed': sum(lora.values()),
                            'total': len(base), 'improvements': wins, 'regressions': regressions,
                            'net_gain': sum(lora.values()) - sum(base.values()),
                            'provenance': 'Saved local evidence; model/config provenance not independently verified'})
        except (ValueError, OSError) as exc:
            errors.append({'artifact': path.name, 'error': str(exc)})
    return {'status': 'failed' if errors else ('ok' if results else 'blocked'),
            'comparisons': results, 'errors': errors,
            'no_improvement': bool(results) and all(r['net_gain'] <= 0 for r in results),
            'regression': any(r['regressions'] for r in results),
            'recommendations': ['Investigate regressions; no evidence here justifies promoting an adapter.'],
            'pending': ['New MLX inference remains disabled; use explicit verify for saved responses in local Docker.']}


def execute(root, task, budget):
    root = Path(root).resolve()
    if task == 'audit':
        return audit(root, budget)
    if task == 'evaluate':
        return evaluate(root, budget)
    raise ValueError('Task is not allowlisted')
