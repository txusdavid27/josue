"""Reconcile complete saved functional evidence without rerunning any model/container.

The original failed summary is never replaced. A new audit receipt records what
can be established from pinned inputs, generated responses and container payloads.
"""
import argparse
import json
from pathlib import Path
import uuid
from datetime import datetime, timezone

from . import functional_compare as f
from .controller import exclusive
from .proposal import require, sha
from .smoke import file_hash, safe

ARCHIVE = 'experiments/proposals/functional-rss-exit-race-v1/functional_compare.original.py'
ORIGINAL_PIN = f.PROPOSAL+'execution-pin.json'


def verify_checks(root,folder,checks,responses,entries,attempt,images):
    ids = [e['id'] for e in entries]
    comparison = f.summarize(checks,ids)
    indexed = {(r['id'],r['variant']):r for r in responses}
    by_id = {e['id']:e for e in entries}
    for index,row in enumerate(checks):
        candidate = indexed[(row['id'],row['variant'])]
        require(row['response_sha256'] == candidate['response_sha256'], 'Candidate/check hash mismatch')
        outcome = row['verification']
        if outcome['status'] == 'syntax_or_extraction_error':
            try:
                f.candidate_bundle(by_id[row['id']],candidate['response'])
            except (ValueError,KeyError,SyntaxError):
                continue
            raise ValueError('Saved extraction failure cannot be reproduced')
        prepared = f.candidate_bundle(by_id[row['id']],candidate['response'])
        require(outcome['contract_sha256'] == prepared['contract_sha256'], 'Contract hashes changed')
        require(outcome['image_id'] == images[prepared['image']], 'Image ID mismatch')
        require(type(outcome['exit_code']) is int and (outcome['exit_code'] == 0) == outcome['passed'],
                'Container exit/status mismatch')
        require(outcome['cleanup']['container'] == 'josue-ap-'+attempt[8:], 'Candidate cleanup ownership mismatch')
        hashes = {name:sha(source.encode()) for name,source in prepared['files'].items()}
        require(outcome['inputs_sha256'] == hashes, 'Saved payload differs from generated code/contract')
        for name,digest in hashes.items():
            require(file_hash(safe(root,f.FOLDER+'/'+attempt+'.inputs/'+str(index)+'/'+name)) == digest,
                    'Container payload file changed')
    return comparison


def audit(root):
    root = Path(root).resolve(strict=True)
    # Validate the corrected source and all unchanged experiment inputs.
    f.preflight(root,resources=False)
    original_pin_raw = safe(root,ORIGINAL_PIN).read_bytes()
    original_pin = json.loads(original_pin_raw)
    folder = safe(root,f.FOLDER)
    start = json.loads(safe(root,f.FOLDER+'/start.json').read_bytes())
    require(start['preflight']['functional_pin_sha256'] == sha(original_pin_raw), 'Original run pin mismatch')
    for relative,digest in original_pin['files'].items():
        path = ARCHIVE if relative == 'src/josue/autopilot/functional_compare.py' else relative
        require(file_hash(safe(root,path)) == digest, 'Historical input/source changed: '+relative)
    summary_raw = safe(root,f.FOLDER+'/summary.json').read_bytes()
    summary = f.report(root)  # Checks every evidence hash in the original summary.
    require(summary['status'] == 'failed' and summary.get('error') == 'RuntimeError: Cannot read process RAM',
            'This recovery only covers the recorded RAM-observation failure')
    expected_evidence = {'base.jsonl','lora.jsonl','checks.jsonl','verification.json','cleanup.json'}
    require(set(summary['evidence_sha256']) == expected_evidence, 'Missing original evidence hashes')
    verification = json.loads((folder/'verification.json').read_bytes())
    checks = [json.loads(line) for line in (folder/'checks.jsonl').read_bytes().splitlines()]
    require(verification['status'] == 'ok' and verification['checks'] == checks, 'Verification incomplete/inconsistent')
    cleanup = json.loads((folder/'cleanup.json').read_bytes())
    require(cleanup['status'] in ('absent','removed'), 'Final cleanup not verified')
    require(cleanup['container'] == 'josue-ap-'+start['attempt'][8:], 'Cleanup ownership mismatch')
    base,_ = f.generated_rows(root,folder,'base'); lora,_ = f.generated_rows(root,folder,'lora')
    require(all(a['prompt_tokens_sha256'] == b['prompt_tokens_sha256'] for a,b in zip(base,lora)),
            'Prompt token mismatch')
    comparison = verify_checks(root,folder,checks,base+lora,f.validation_entries(root),start['attempt'],
                               verification['docker_preflight']['image_ids'])
    require(comparison == verification['comparison'], 'Saved comparison differs from recomputed checks')
    return dict(status='verified_saved_evidence',original_run_status='failed',
                original_error=summary['error'],original_summary_sha256=sha(summary_raw),
                original_execution_pin_sha256=sha(original_pin_raw),comparison=comparison,
                checks_verified=len(checks),final_cleanup=cleanup,
                capped_responses={v:sum(r.get('finish_reason') == 'length' for r in rows)
                                  for v,rows in (('base',base),('lora',lora))},
                evidence_sha256=summary['evidence_sha256'],training_performed=False,
                new_inference_performed=False,new_containers_executed=False,adapter_promoted=False,
                limitation='Retrospective file audit; the failed supervisor exit is preserved, not retroactively successful')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('reconcile','report'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        result = audit(args.root)
        if args.action == 'reconcile':
            result['audit_utc'] = datetime.now(timezone.utc).isoformat()
            relative = f.FOLDER+'/reconciled-'+uuid.uuid4().hex+'.json'
            exclusive(safe(args.root.resolve(),relative),result)
            result['new_receipt'] = relative
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('BLOQUEADO:',exc)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
