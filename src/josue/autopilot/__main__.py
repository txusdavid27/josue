import argparse
import json
import signal
from pathlib import Path

from .controller import report, run
from .policy import Policy


def main(argv=None):
    parser = argparse.ArgumentParser(description='JOSUÉ Autopilot v0.9 — local, offline, source read-only')
    parser.add_argument('command', choices=('audit', 'evaluate', 'verify', 'verify-dev', 'verify-corpus', 'audit-tokens', 'audit-padding', 'report', 'run'), nargs='?', default='audit')
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--policy', type=Path)
    parser.add_argument('--task', choices=('audit', 'evaluate', 'verify', 'verify-dev', 'verify-corpus', 'audit-tokens', 'audit-padding'), default='audit', help='Task for run')
    parser.add_argument('--evidence', help='Saved local_mlx_compare*.jsonl basename for verify')
    parser.add_argument('--corpus', help='Reviewed candidate corpus ID for verify-corpus')
    parser.add_argument('--export', help='Existing SFT export ID for audit-tokens')
    parser.add_argument('--resume', help='Existing run ID; original budgets remain in force')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    try:
        policy = Policy.load(args.policy)
        root = args.root.resolve(strict=True)
        if args.command == 'report':
            if args.resume or args.evidence or args.corpus or args.export:
                raise ValueError('report does not accept resume/evidence')
            value = report(root, policy)
        else:
            task = args.task if args.command == 'run' else args.command
            def terminate(signum, frame):
                raise KeyboardInterrupt
            previous_handler = signal.signal(signal.SIGTERM, terminate)
            try:
                extra = {'corpus': args.corpus} if args.corpus is not None else {}
                if args.export is not None:
                    extra['export'] = args.export
                value = run(root, task, policy, args.resume, single=args.command != 'run', evidence=args.evidence, **extra)
            finally:
                signal.signal(signal.SIGTERM, previous_handler)
        if args.json:
            print(json.dumps(value, ensure_ascii=False, sort_keys=True))
        else:
            print('JOSUÉ Autopilot v0.9 | offline | fuentes de solo lectura')
            for item in value.get('runs', [value]):
                print('ID:', item.get('id', '-'), '| parada:', item.get('stop_reason'))
                for event in item.get('events', []):
                    result = event['result']
                    print(f"  {event['task']}: {event['status']} ({event['duration_s']:.3f}s)")
                    if 'teacher_count' in result:
                        print('  Teacher:', result['teacher_count'])
                    for row in result.get('comparisons', []):
                        print(f"  {row['artifact']['path']}: base {row['base_passed']}/{row['total']}, "
                              f"LoRA {row['lora_passed']}/{row['total']}; "
                              f"mejoras {len(row['improvements'])}, regresiones {len(row['regressions'])}")
                    if 'development_summary' in result:
                        dev = result['development_summary']
                        print(f"  Desarrollo: referencias {dev['reference_passed']}/{dev['reference_total']}; "
                              f"mutantes rechazados {dev['mutants_rejected']}/{dev['mutants_total']}")
                        print('  Casos de desarrollo; no es una evaluación del modelo ni material Teacher.')
                    if 'corpus_summary' in result:
                        corpus = result['corpus_summary']
                        print(f"  Corpus: {corpus['passed']}/{corpus['total']}; fallos {corpus['failed']}; sin verificar {corpus['unverified']}")
                    if 'token_summary' in result:
                        stats = result['token_summary']['distributions']['all']
                        print(f"  Tokenización: {stats['count']} ejemplos; máximo {stats['max']}; p95 {stats['p95_nearest_rank']}")
                        for limit in result['token_summary']['limits']:
                            print(f"  Límite {limit['limit']}: exceden {limit['exceeded']}; respuesta cortada/ausente {limit['partial_or_missing_assistant']}")
                    if 'padding_summary' in result:
                        summary = result['padding_summary']
                        print('  Backend:',result['backend'],'; MLX nativo verificado:',result['native_mlx_verified'])
                        if result.get('local_fix_installed'):
                            print('  Corrección instalada: True; casos:',summary['cases'],
                                  '; máscara coincide:',summary['installed_matches_oracle_all'],
                                  '; supervisión vacía rechazada:',summary['empty_supervision_rejected'])
                        else:
                            print('  Padding:',summary['cases'],'casos; defecto confirmado:',summary['finding_confirmed'],
                                  '; candidato coincide con oráculo:',summary['candidate_matches_oracle_all'])
                    for check in result.get('checks', []):
                        print('  Contrato:', check['id'], check['variant'], check['verification']['status'])
                    for error in result.get('errors', []):
                        print('  ERROR:', error)
                for error in item.get('errors', []):
                    print('  ERROR:', error)
                for attempt in item.get('pending_cleanup', []):
                    print('  LIMPIEZA PENDIENTE:', attempt)
                for attempt in item.get('unfinished_attempts', []):
                    print('  INCOMPLETO:', attempt)
            print('No se ejecutó entrenamiento ni inferencia nueva. Evidencias: local_autopilot/')
        events = value.get('events', [])
        return 1 if value.get('status') == 'failed' or any(e['status'] != 'ok' for e in events) else 0
    except (OSError, ValueError, TypeError, KeyError, RuntimeError) as exc:
        print(f'BLOQUEADO: {exc}')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
