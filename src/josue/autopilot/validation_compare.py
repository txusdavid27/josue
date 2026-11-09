"""Paired, full-validation reference loss: 11 fixed examples, no training.

Explicit `run` uses at most the prior smoke ceilings (600 s, RSS 4 GiB),
with a smaller 16 MiB output budget. Separate workers prevent model overlap.
"""
import argparse
import json
import math
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

from .controller import encoded, exclusive, resident_bytes
from .mlx_patch import check as check_patch
from .proposal import require, sha
from .sft import check as check_sft
from .smoke import (ADAPTER, PARAMETERS, PIN as TRAIN_PIN, MIB, available_memory,
                    file_hash, safe, output_bytes, stop)

FOLDER = 'local_autopilot/validation-nullability-smoke-v1'
PIN = 'experiments/proposals/nullability-validation-v1/execution-pin.json'
WALL = 600
RSS = 4096*MIB
STORAGE = 16*MIB
TOLERANCE = 1e-6


def validation_rows(root):
    raw = safe(root, PARAMETERS['data']+'/valid.jsonl').read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    audit = [json.loads(line) for line in safe(root, PARAMETERS['data']+'/audit.jsonl').read_bytes().splitlines()]
    ids = sorted((item for item in audit if item['split'] == 'valid'), key=lambda x: x['row_index'])
    require(len(rows) == len(ids) == 11, 'Expected all 11 validation examples')
    require([i['row_index'] for i in ids] == list(range(11)), 'Invalid validation row indices')
    require(len({i['id'] for i in ids}) == 11, 'Duplicate validation IDs')
    return [(meta['id'], row) for meta, row in zip(ids, rows)]


def preflight(root, resources=True):
    root = Path(root).resolve(strict=True)
    pin = json.loads(safe(root, PIN).read_bytes())
    # Historical training snapshot is immutable; new comparison code is pinned separately.
    old = json.loads(safe(root, TRAIN_PIN).read_bytes())
    require(file_hash(root/TRAIN_PIN) == pin['training_pin_sha256'], 'Training snapshot changed')
    for relative, digest in {**old['files'], **pin['files']}.items():
        require(file_hash(safe(root, relative)) == digest, 'Input/source changed: '+relative)
    check_patch(root)
    check_sft(root, 'nullability_v1')
    summary = json.loads(safe(root, ADAPTER+'/summary.json').read_bytes())
    require(summary['status'] == 'ok' and summary['result']['iterations'] == 2, 'Smoke training not complete')
    require(file_hash(safe(root, ADAPTER+'/adapters.safetensors')) == summary['result']['adapter_sha256'],
            'Adapter does not match completed training')
    rows = validation_rows(root)
    require(not (root/'.venv-training').is_symlink()
            and (root/'.venv-training/bin/python').is_file(), 'Existing interpreter missing')
    info = dict(status='ready', examples=len(rows), ids=[i for i, _ in rows],
                training_performed=False, model_loaded=False, mask_prompt=True,
                max_seq_length=512, batch_size=1, output_storage_mib=16,
                wall_seconds=WALL, rss_watchdog_mib=4096, mlx_guidance_mib=3072,
                external_spend=0, evaluation_pin_sha256=file_hash(root/PIN))
    if resources:
        free = available_memory()
        require(free >= 2*1024**3, 'Need 2 GiB free + inactive RAM; close applications and recheck')
        require(shutil.disk_usage(root).free >= 1024**3, 'Need 1 GiB free disk')
        require(resident_bytes(os.getpid()) > 0, 'RSS watchdog unavailable')
        info['available_memory_bytes'] = free
    return info


def validate_item(item, identifier, record):
    require(item['id'] == identifier and item['record_sha256'] == sha(encoded(record)),
                'Evaluation IDs/order/input hashes differ')
    require(type(item['supervised_tokens']) is int and item['supervised_tokens'] > 0,
                'Empty supervision')
    require(type(item['length']) is int and 1 < item['length'] <= 512, 'Truncated/invalid input')
    require(type(item['offset']) is int and 0 <= item['offset'] < item['length'], 'Invalid mask offset')
    require(item['supervised_tokens'] == item['length']-max(1, item['offset']), 'Incorrect target count')
    require(isinstance(item['loss'], (float, int)) and math.isfinite(item['loss']) and item['loss'] >= 0,
                'Non-finite or negative loss')


def validate_rows(rows, expected):
    require(len(rows) == len(expected) == 11, 'Incomplete evaluation: expected 11 results')
    for item, (identifier, record) in zip(rows, expected):
        validate_item(item, identifier, record)
    return rows


def compare(base, lora, expected):
    validate_rows(base, expected); validate_rows(lora, expected)
    paired = []
    for left, right in zip(base, lora):
        for key in ('id', 'record_sha256', 'tokens_sha256', 'length', 'offset', 'supervised_tokens'):
            require(left[key] == right[key], 'Unpaired evaluation: '+key)
        delta = right['loss']-left['loss']
        paired.append(dict(id=left['id'], base_loss=left['loss'], lora_loss=right['loss'],
                           delta_lora_minus_base=delta, supervised_tokens=left['supervised_tokens'],
                           status='lower_loss' if delta < -TOLERANCE else
                                  'higher_loss' if delta > TOLERANCE else 'within_tolerance'))
    count = sum(r['supervised_tokens'] for r in base)
    weighted = lambda rows: sum(r['loss']*r['supervised_tokens'] for r in rows)/count
    return dict(status='ok', examples=11, supervised_tokens=count,
                base_token_weighted_loss=weighted(base), lora_token_weighted_loss=weighted(lora),
                delta_lora_minus_base=weighted(lora)-weighted(base),
                lower_loss=sum(p['status'] == 'lower_loss' for p in paired),
                higher_loss=sum(p['status'] == 'higher_loss' for p in paired),
                within_tolerance=sum(p['status'] == 'within_tolerance' for p in paired),
                absolute_tolerance=TOLERANCE, per_example=paired, training_performed=False,
                functional_improvement_demonstrated=False,
                scope='Teacher-forced reference loss only; no generation or functional contracts')


def supervise(root, folder, variant, deadline):
    require(variant in ('base', 'lora'), 'Variant not allowlisted')
    env = dict(PATH='/usr/bin:/bin', PYTHONPATH=str(Path(__file__).resolve().parents[2]),
               PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
               HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1', TOKENIZERS_PARALLELISM='false',
               RAYON_NUM_THREADS='1', OMP_NUM_THREADS='1', LC_ALL='C', TERM='dumb')
    argv = [str(root/'.venv-training/bin/python'), '-B', '-m',
            'josue.autopilot.validation_compare', '_worker', '--root', str(root), '--variant', variant]
    proc = None
    peak = 0
    try:
        with (folder/(variant+'.log')).open('xb') as log:
            proc = subprocess.Popen(argv, cwd=root, env=env, stdout=log, stderr=log, start_new_session=True)
            while proc.poll() is None:
                require(time.monotonic() < deadline, 'Comparison wall-clock budget exhausted')
                try:
                    current = resident_bytes(proc.pid)
                except (OSError, RuntimeError):
                    if proc.poll() is not None:
                        break
                    raise
                peak = max(peak, current)
                require(current <= RSS, 'Comparison RSS watchdog exceeded')
                require(output_bytes(folder) <= STORAGE-65536, 'Comparison output budget exceeded')
                time.sleep(0.02)
        require(proc.returncode == 0, variant+' worker failed; see '+variant+'.log')
        require(time.monotonic() <= deadline, 'Comparison wall-clock budget exhausted')
        require(output_bytes(folder) <= STORAGE-65536, 'Comparison output budget exceeded')
        raw = safe(root, FOLDER+'/'+variant+'.jsonl').read_bytes()
        rows = validate_rows([json.loads(line) for line in raw.splitlines()], validation_rows(root))
        return rows, peak, sha(raw)
    finally:
        if proc is not None:
            stop(proc)


def execute(root):
    root = Path(root).resolve(strict=True)
    info = preflight(root)
    parent = safe(root, 'local_autopilot')
    parent.mkdir(exist_ok=True, mode=0o700)
    folder = safe(root, FOLDER)
    folder.mkdir(mode=0o700)
    exclusive(folder/'start.json', dict(utc=datetime.now(timezone.utc).isoformat(), preflight=info))
    start = time.monotonic()
    try:
        base, peak_base, base_hash = supervise(root, folder, 'base', start+WALL)
        lora, peak_lora, lora_hash = supervise(root, folder, 'lora', start+WALL)
        result = compare(base, lora, validation_rows(root))
        result.update(sampled_peak_rss_bytes=max(peak_base, peak_lora),
                      evidence_sha256=dict(base=base_hash, lora=lora_hash))
    except KeyboardInterrupt:
        result = dict(status='interrupted', error='User interruption; partial evidence preserved')
    except Exception as exc:
        result = dict(status='failed', error=f'{type(exc).__name__}: {exc}')
    result.update(duration_seconds=time.monotonic()-start, training_performed=False,
                  functional_improvement_demonstrated=False, utc=datetime.now(timezone.utc).isoformat())
    exclusive(folder/'summary.json', result)
    return result


def worker(root, variant):
    require(variant in ('base', 'lora'), 'Variant not allowlisted')
    resource.setrlimit(resource.RLIMIT_CPU, (WALL, WALL))
    resource.setrlimit(resource.RLIMIT_FSIZE, (STORAGE-65536, STORAGE-65536))
    root = Path(root).resolve(strict=True)
    folder = safe(root, FOLDER)
    require((folder/'start.json').is_file(), 'Missing supervisor start')
    exclusive(folder/(variant+'-start.json'), dict(pid=os.getpid()))
    def offline(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind'):
            raise PermissionError('Network disabled for comparison')
    sys.addaudithook(offline)
    import mlx.core as mx
    require(mx.metal.is_available(), 'Metal required; no CPU fallback')
    mx.set_memory_limit(3072*MIB)
    mx.set_cache_limit(64*MIB)
    from mlx_lm.utils import load
    from mlx_lm.tuner.datasets import ChatDataset
    from mlx_lm.tuner.trainer import default_loss, iterate_batches
    mx.random.seed(42)
    model, tokenizer = load(str(root/PARAMETERS['model']),
                            adapter_path=str(root/ADAPTER) if variant == 'lora' else None,
                            tokenizer_config={'trust_remote_code': False}, trust_remote_code=False)
    model.freeze(); model.eval()
    expected = validation_rows(root)
    dataset = ChatDataset([row for _, row in expected], tokenizer, mask_prompt=True)
    with (folder/(variant+'.jsonl')).open('xb') as stream:
        for index, (identifier, record) in enumerate(expected):
            started = time.monotonic()
            tokens, offset = dataset.process(record)
            require(len(tokens) <= 512, 'Refusing truncation during paired validation')
            require(len(tokens) > max(1, offset), 'Empty supervision')
            # One item per call: preserve export order and avoid random subsets.
            batch, lengths = next(iterate_batches([(tokens, offset)], 1, 512))
            loss, ntoks = default_loss(model, batch, lengths)
            mx.eval(loss, ntoks)
            item = dict(id=identifier, variant=variant, row_index=index,
                        record_sha256=sha(encoded(record)), tokens_sha256=sha(encoded(tokens)),
                        length=len(tokens), offset=offset, supervised_tokens=int(ntoks.item()),
                        loss=float(loss.item()), duration_seconds=time.monotonic()-started,
                        mlx_peak_bytes=mx.get_peak_memory())
            validate_item(item, identifier, record)
            stream.write(encoded(item)); stream.flush(); os.fsync(stream.fileno())
            del loss, ntoks, batch, lengths
            mx.clear_cache()


def report(root):
    folder = safe(Path(root).resolve(), FOLDER)
    if not folder.exists():
        return dict(status='not_started', training_performed=False)
    if not (folder/'summary.json').exists():
        return dict(status='incomplete', training_performed=False, error='Preserve partial files; no automatic retry')
    summary = json.loads((folder/'summary.json').read_bytes())
    if summary['status'] == 'ok':
        rows = []
        for variant in ('base', 'lora'):
            raw = safe(Path(root).resolve(), FOLDER+'/'+variant+'.jsonl').read_bytes()
            require(sha(raw) == summary['evidence_sha256'][variant], 'Saved evaluation evidence changed')
            rows.append([json.loads(line) for line in raw.splitlines()])
        computed = compare(*rows, validation_rows(Path(root).resolve()))
        require(all(summary.get(k) == v for k, v in computed.items()), 'Summary differs from paired evidence')
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'run', 'report', '_worker'))
    parser.add_argument('--root', type=Path, default=Path.cwd())
    parser.add_argument('--variant', choices=('base', 'lora'))
    args = parser.parse_args(argv)
    try:
        require((args.action == '_worker') == (args.variant is not None), 'Variant is private to worker')
        if args.action == '_worker':
            worker(args.root, args.variant)
            return 0
        result = preflight(args.root) if args.action == 'check' else execute(args.root) if args.action == 'run' else report(args.root)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] in ('ready', 'ok', 'not_started') else 2
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print('BLOQUEADO:', exc)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
