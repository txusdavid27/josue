"""One approved, offline, externally supervised two-iteration MLX smoke test.

`check` never imports MLX. `run` is explicit consent to use the fixed budget.
No retries, resume, model-provided commands or configurable budgets are accepted.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import resource
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone

from .controller import encoded, exclusive, resident_bytes
from .mlx_patch import check as check_patch
from .proposal import require, sha
from .sft import check as check_sft

MIB = 1024**2
WALL = 600
RSS = 4096*MIB
STORAGE = 256*MIB
ADAPTER = 'local_adapters/josue-nullability-smoke-v1'
PROFILE = 'experiments/proposals/nullability-smoke-v1/proposal.json'
PIN = 'experiments/proposals/nullability-smoke-v1/execution-pin.json'
PARAMETERS = dict(model='local_models/qwen2.5-coder-3b-4bit',
                  data='local_sft_nullability_v1', adapter_path=ADAPTER,
                  train=False, test=False, iters=2, batch_size=1, max_seq_length=512,
                  num_layers=4, fine_tune_type='lora',
                  lora_parameters=dict(rank=8, dropout=0.0, scale=20.0),
                  learning_rate=1e-5, mask_prompt=True, grad_checkpoint=True, seed=42,
                  val_batches=2, steps_per_eval=2, steps_per_report=1, save_every=3,
                  resume_adapter_file=None, report_to=None, trust_remote_code=False)
LIMITS = dict(wall_seconds=WALL, iterations=2, process_rss_watchdog_mib=4096,
              mlx_memory_guidance_mib=3072, max_output_storage_mib=256, external_spend=0)


def safe(root, relative):
    path = root/relative
    for part in (path, *path.parents):
        if part == root:
            break
        require(not part.is_symlink(), 'Symlink forbidden: '+relative)
    require(path.resolve().is_relative_to(root), 'Path escaped repository')
    return path


def file_hash(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(MIB), b''):
            digest.update(block)
    return digest.hexdigest()


def available_memory():
    """Conservative free + inactive bytes; exclude speculative/compressed memory."""
    if sys.platform == 'darwin':
        raw = subprocess.check_output(['/usr/bin/vm_stat'], text=True, timeout=5)
        page = re.search(r'page size of (\d+) bytes', raw)
        require(page is not None, 'Cannot determine VM page size')
        counts = [re.search(r'^'+name+r':\s+(\d+)\.', raw, re.M)
                  for name in ('Pages free', 'Pages inactive')]
        require(all(counts), 'Cannot determine memory headroom')
        return int(page[1])*sum(int(item[1]) for item in counts)
    values = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())
    return int(values['MemAvailable'].split()[0])*1024


def preflight(root, resources=True):
    root = Path(root).resolve(strict=True)
    profile_raw = safe(root, PROFILE).read_bytes()
    profile = json.loads(profile_raw)
    pin = json.loads(safe(root, PIN).read_bytes())
    require(sha(profile_raw) == pin['proposal_sha256'], 'Proposal changed since review')
    require(profile['candidate_parameters'] == PARAMETERS and profile['proposed_limits'] == LIMITS,
            'Only the approved fixed smoke profile is supported')
    require(check_patch(root)['corrected_sha256'] == profile['source_native_audit']['trainer_sha256'],
            'Corrected trainer changed')
    run = profile['source_native_audit']['run_id']
    events = list(safe(root, 'local_autopilot/'+run).glob('*.event.jsonl'))
    require(len(events) == 1, 'Expected one native evidence event')
    require(not events[0].is_symlink(), 'Symlink evidence forbidden')
    raw = events[0].read_bytes()
    event = json.loads(raw)
    require(sha(raw) == profile['source_native_audit']['event_sha256'] and event['status'] == 'ok',
            'Native evidence changed or failed')
    result = event['result']
    require(sha(encoded(result)) == event['result_sha256'] == profile['source_native_audit']['result_sha256'],
            'Native result hash mismatch')
    require(result['native_mlx_verified'] and result['installed_fix_verified_on_backend'],
            'Missing native correction verification')
    check_sft(root, 'nullability_v1')
    require(sha(safe(root, PARAMETERS['data']+'/manifest.json').read_bytes()) == profile['sft_manifest_sha256'],
            'SFT manifest changed')
    for relative, digest in pin['files'].items():
        require(file_hash(safe(root, relative)) == digest, 'Pinned input/source changed: '+relative)
    require(not safe(root, ADAPTER).exists(), 'Adapter already exists; no overwrite or automatic retry')
    # venv interpreters normally symlink to the system Python; the venv itself
    # must remain local, while its existing interpreter is intentionally allowed.
    require(not (root/'.venv-training').is_symlink()
            and (root/'.venv-training/bin/python').is_file(), 'Existing training interpreter missing')
    info = dict(status='ready', training_performed=False, model_loaded=False, limits=LIMITS,
                proposal_sha256=sha(profile_raw), files_verified=len(pin['files']))
    if resources:
        free = available_memory()
        disk = shutil.disk_usage(root).free
        require(free >= 2*1024**3, 'Insufficient free + inactive RAM: need 2 GiB; close applications and recheck')
        require(disk >= 1024**3, 'Insufficient free storage: need 1 GiB')
        # Prove watchdog availability before starting a training process.
        require(resident_bytes(os.getpid()) > 0, 'RSS watchdog unavailable')
        info.update(available_memory_bytes=free, free_disk_bytes=disk)
    return info


def append(path, value):
    with path.open('ab') as stream:
        stream.write(encoded(value)); stream.flush(); os.fsync(stream.fileno())


def output_bytes(folder):
    total = 0
    for path in folder.rglob('*'):
        require(not path.is_symlink(), 'Symlink in training output')
        if path.is_file():
            total += path.stat().st_size
    return total


def stop(proc):
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            proc.kill()
        proc.wait(timeout=10)


def supervise(root, folder):
    env = dict(PATH='/usr/bin:/bin', PYTHONPATH=str(Path(__file__).resolve().parents[2]),
               PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
               HF_DATASETS_OFFLINE='1', HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1',
               WANDB_MODE='disabled', TOKENIZERS_PARALLELISM='false', RAYON_NUM_THREADS='1',
               OMP_NUM_THREADS='1', LC_ALL='C', TERM='dumb')
    argv = [str(root/'.venv-training/bin/python'), '-B', '-m', 'josue.autopilot.smoke',
            '_worker', '--root', str(root)]
    started = time.monotonic()
    peak = 0
    proc = None
    try:
        with (folder/'training.log').open('xb') as log:
            proc = subprocess.Popen(argv, cwd=root, env=env, stdout=log, stderr=log, start_new_session=True)
            while proc.poll() is None:
                require(time.monotonic()-started < WALL, 'Wall-clock budget exhausted')
                try:
                    current = resident_bytes(proc.pid)
                except (OSError, RuntimeError):
                    if proc.poll() is not None:
                        break
                    raise
                peak = max(peak, current)
                require(current <= RSS, 'RSS watchdog exceeded')
                require(output_bytes(folder) <= STORAGE-65536, 'Output storage watchdog exceeded')
                time.sleep(0.02)
        require(proc.returncode == 0, 'Training worker failed; exit '+str(proc.returncode))
        require(output_bytes(folder) <= STORAGE-65536, 'Output storage watchdog exceeded')
        result = json.loads((folder/'worker-result.json').read_bytes())
        require(result['status'] == 'ok' and result['iterations'] == 2, 'Invalid worker completion')
        artifact = folder/'adapters.safetensors'
        require(artifact.is_file() and artifact.stat().st_size > 0, 'Adapter missing or empty')
        require(file_hash(artifact) == result['adapter_sha256'], 'Adapter hash mismatch')
        return dict(status='ok', result=result, sampled_peak_rss_bytes=peak,
                    duration_seconds=time.monotonic()-started)
    finally:
        if proc is not None:
            stop(proc)


def execute(root):
    root = Path(root).resolve(strict=True)
    check = preflight(root)
    parent = safe(root, 'local_adapters')
    parent.mkdir(exist_ok=True, mode=0o700)
    folder = safe(root, ADAPTER)
    folder.mkdir(mode=0o700)  # Exclusive creation is the cross-process lock.
    started = dict(event='start', utc=datetime.now(timezone.utc).isoformat(),
                   consent='Explicit CLI run of fixed, user-approved budget', preflight=check)
    exclusive(folder/'start.json', started)
    append(folder/'events.jsonl', started)
    try:
        result = supervise(root, folder)
    except KeyboardInterrupt:
        result = dict(status='interrupted', error='User interruption; partial files preserved')
    except Exception as exc:
        result = dict(status='failed', error=f'{type(exc).__name__}: {exc}')
    result.update(utc=datetime.now(timezone.utc).isoformat(), improvement_demonstrated=False)
    exclusive(folder/'summary.json', result)
    append(folder/'events.jsonl', dict(event='finish', **result))
    return result


def finite_metrics(info):
    for value in info.values():
        if isinstance(value, (int, float)):
            require(math.isfinite(value), 'Non-finite training/validation metric')


def worker(root):
    """Trusted fixed worker; limits precede any MLX/model imports."""
    resource.setrlimit(resource.RLIMIT_CPU, (WALL, WALL))
    resource.setrlimit(resource.RLIMIT_FSIZE, (STORAGE-65536, STORAGE-65536))
    root = Path(root).resolve(strict=True)
    folder = safe(root, ADAPTER)
    require((folder/'start.json').is_file(), 'Supervisor start record missing')
    exclusive(folder/'worker-start.json', dict(pid=os.getpid(), status='started'))
    # Deny Python socket operations as defense in depth; not an OS network sandbox.
    def offline(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.bind'):
            raise PermissionError('Network disabled for JOSUE smoke test')
    sys.addaudithook(offline)
    import mlx.core as mx
    require(mx.metal.is_available(), 'Metal unavailable; no CPU training fallback')
    mx.set_memory_limit(3072*MIB)  # MLX documents this as guidance, not a hard quota.
    mx.set_cache_limit(64*MIB)
    import numpy as np
    from types import SimpleNamespace
    from mlx_lm import lora
    from mlx_lm.tuner.callbacks import TrainingCallback
    from mlx_lm.tuner.datasets import load_dataset
    from mlx_lm.utils import load

    class Metrics(TrainingCallback):
        def __init__(self):
            self.training = []
            self.validation = []

        def on_train_loss_report(self, info):
            finite_metrics(info)
            require(info['iteration'] in (1, 2), 'Unexpected training iteration')
            self.training.append(info)
            append(folder/'metrics.jsonl', dict(kind='train', **info))

        def on_val_loss_report(self, info):
            finite_metrics(info)
            self.validation.append(info)
            append(folder/'metrics.jsonl', dict(kind='validation', **info))

    args = dict(lora.CONFIG_DEFAULTS)
    args.update(PARAMETERS)
    args.update(train=True, model=str(root/PARAMETERS['model']),
                data=str(root/PARAMETERS['data']), adapter_path=str(folder))
    args = SimpleNamespace(**args)
    np.random.seed(42)
    mx.random.seed(42)
    # Local paths + offline environment + trust_remote_code=False; no remote reporter.
    model, tokenizer = load(args.model, tokenizer_config={'trust_remote_code': False}, trust_remote_code=False)
    train, valid, _ = load_dataset(args, tokenizer)
    callback = Metrics()
    # Bypass lora.run, which replaces caller-supplied callbacks with reporting callbacks.
    lora.train_model(args, model, train, valid, training_callback=callback)
    require([item['iteration'] for item in callback.training] == [1, 2], 'Missing iteration metrics')
    require(bool(callback.validation), 'Missing finite validation metrics')
    exclusive(folder/'worker-result.json', dict(status='ok', iterations=2,
              adapter_sha256=file_hash(folder/'adapters.safetensors'),
              train_metrics=callback.training, validation_metrics=callback.validation))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('check', 'run', 'report', '_worker'))
    parser.add_argument('--root', type=Path, default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        if args.action == '_worker':
            worker(args.root)
            return 0
        if args.action == 'check':
            result = preflight(args.root)
        elif args.action == 'run':
            result = execute(args.root)
        else:
            folder = safe(args.root.resolve(), ADAPTER)
            if (folder/'summary.json').exists():
                result = json.loads((folder/'summary.json').read_bytes())
            else:
                result = dict(status='incomplete' if folder.exists() else 'not_started',
                              improvement_demonstrated=False)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result['status'] in ('ready', 'ok', 'not_started') else 2
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print('BLOQUEADO:', exc)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
