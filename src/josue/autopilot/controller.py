"""External supervision and append-only local run storage (POSIX)."""
import ctypes
import fcntl
import struct
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import time
import traceback
import uuid
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .policy import Policy

ID = re.compile(r'^[a-z0-9][a-z0-9_-]{2,79}$')
RESERVE = 65536
DOCKER_TASKS = ('verify', 'verify-dev', 'verify-corpus')


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True) + '\n').encode()


def exclusive(path, value):
    with path.open('xb') as stream:
        stream.write(encoded(value))
        stream.flush()
        os.fsync(stream.fileno())


def safe_store(root):
    store = root / 'local_autopilot'
    if store.is_symlink():
        raise ValueError('Symlink output directory forbidden')
    store.mkdir(exist_ok=True, mode=0o700)
    # A private local directory is required; external filesystem races are outside scope.
    for path in store.rglob('*'):
        if path.is_symlink():
            raise ValueError('Symlink in output store forbidden')
    return store


def storage_bytes(store):
    return sum(p.stat().st_size for p in store.rglob('*') if p.is_file())


def resident_bytes(pid):
    """OS RSS observation without shell commands or optional dependencies."""
    if sys.platform == 'darwin':
        library = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
        buffer = ctypes.create_string_buffer(96)
        count = library.proc_pidinfo(pid, 4, ctypes.c_uint64(0), buffer, len(buffer))
        if count != len(buffer):
            raise RuntimeError('Cannot read process RAM')
        return struct.unpack_from('Q', buffer.raw, 8)[0]
    if sys.platform.startswith('linux'):
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmRSS:'):
                return int(line.split()[1]) * 1024
    raise RuntimeError('No supported RSS watchdog; execution blocked')


def supervise(root, task, policy, output, remaining, capacity, evidence=None, corpus=None, export=None):
    """Fixed argv only. RSS watchdog plus CPU/file hard limits in worker.

    RSS is sampled, not a hard address-space quota. No untrusted code runs here.
    Candidate execution is restricted to the explicit local Docker backend.
    """
    env = {'PATH': '/usr/bin:/bin', 'PYTHONPATH': str(Path(__file__).resolve().parents[2]),
           'PYTHONDONTWRITEBYTECODE': '1', 'HF_HUB_OFFLINE': '1',
           'TRANSFORMERS_OFFLINE': '1', 'LC_ALL': 'C'}
    argv = [sys.executable, '-B', '-S', '-m', 'josue.autopilot.worker', str(root), task,
            str(policy.input_mb * 1024**2), str(capacity), str(policy.seconds)]
    if task in ('audit-tokens','audit-padding'):
        interpreter = Path(__file__).resolve().parents[3]/'.venv-training/bin/python'
        if not interpreter.is_file():
            raise ValueError('Existing tokenizer environment is unavailable; no installation is performed')
        argv = [str(interpreter), '-B', '-m', 'josue.autopilot.worker', str(root), task,
                str(policy.input_mb * 1024**2), str(capacity), str(policy.seconds),
                json.dumps({'export':export,'diagnostics':str(output.with_suffix('.diagnostics.txt'))})]
        env.update(TOKENIZERS_PARALLELISM='false', RAYON_NUM_THREADS='1', OMP_NUM_THREADS='1',
                   HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1')
    sandbox = None
    ram_limit = policy.ram_mb * 1024**2
    if task in DOCKER_TASKS:
        from .sandbox import DockerSandbox
        attempt = output.stem
        sandbox = DockerSandbox(output.parent, attempt, policy.ram_mb, remaining, capacity)
        ram_limit -= sandbox.memory
        context = {'folder': str(output.parent), 'attempt': attempt, 'ram_mb': policy.ram_mb,
                   'remaining': remaining, 'input_capacity': capacity,
                   'consecutive_errors': policy.consecutive_errors, 'evidence': evidence, 'corpus': corpus}
        argv.append(json.dumps(context))
    start = time.monotonic()
    peak = 0
    proc = None
    try:
        with output.open('xb') as stream:
            proc = subprocess.Popen(argv, stdout=stream, stderr=stream, cwd=env['PYTHONPATH'],
                                    env=env, start_new_session=True)
            while proc.poll() is None:
                if time.monotonic() - start >= remaining:
                    raise TimeoutError('Wall-clock budget exhausted')
                try:
                    current = resident_bytes(proc.pid)
                except (OSError, RuntimeError):
                    if proc.poll() is not None:
                        break
                    raise
                peak = max(peak, current)
                if current > ram_limit:
                    raise MemoryError('RAM watchdog exceeded')
                if output.stat().st_size > capacity:
                    raise RuntimeError('Output storage budget exceeded')
                time.sleep(0.02)
        if proc.returncode != 0:
            raise RuntimeError(f'Worker exit code {proc.returncode}')
        if output.stat().st_size > capacity:
            raise RuntimeError('Output storage budget exceeded')
        result = json.loads(output.read_bytes())
        if not isinstance(result, dict) or result.get('status') not in ('ok', 'failed', 'blocked'):
            raise ValueError('Invalid worker result')
        return result, peak
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            except PermissionError:
                # Some managed environments deny group signals. Still terminate the
                # direct child; Docker lifecycle cleanup remains independent below.
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
            proc.wait()
        # A killed Docker client does not imply a stopped container. Inspect ownership,
        # remove only our attempt's container, then independently confirm absence.
        intent = output.parent / (output.stem + '.container-intent.json')
        if sandbox is not None and (sys.exc_info()[0] is not None or intent.exists()):
            try:
                cleanup = sandbox.cleanup()
                receipt = output.parent / (output.stem + '.cleanup.json')
                if intent.exists():
                    exclusive(receipt, {'attempt': output.stem, 'cleanup': cleanup,
                                        'utc': datetime.now(timezone.utc).isoformat()})
            except Exception as exc:
                from .sandbox import SandboxError
                raise SandboxError('cleanup_failed',
                                   f'Worker stopped; owned-container cleanup unverified: {exc}') from exc


def pending_cleanups(folder):
    return sorted(p.name[:-len('.container-intent.json')]
                  for p in folder.glob('attempt-*.container-intent.json')
                  if not (folder / (p.name[:-len('.container-intent.json')] + '.cleanup.json')).exists())


def attempt_start_files(folder):
    """Start records have no dotted suffix; progress and event files are sidecars."""
    return sorted(p for p in folder.glob('attempt-*.jsonl') if '.' not in p.stem)


def run(root, task, policy, resume=None, single=False, evidence=None, corpus=None, export=None):
    root = Path(root).resolve()
    if task not in ('audit', 'evaluate', 'audit-tokens', 'audit-padding', *DOCKER_TASKS):
        raise ValueError('Task not allowlisted')
    if task == 'verify':
        from .verification import EVIDENCE
        if not isinstance(evidence, str) or not EVIDENCE.fullmatch(evidence):
            raise ValueError('verify requires --evidence local_mlx_compare*.jsonl basename')
    elif evidence is not None:
        raise ValueError('--evidence is only valid with verify')
    if task == 'verify-corpus':
        from .proposal import PROPOSAL_ID
        if not isinstance(corpus, str) or not PROPOSAL_ID.fullmatch(corpus):
            raise ValueError('verify-corpus requires a valid --corpus ID')
    elif corpus is not None:
        raise ValueError('--corpus is only valid with verify-corpus')
    if task == 'audit-tokens':
        from .proposal import PROPOSAL_ID
        if not isinstance(export,str) or not PROPOSAL_ID.fullmatch(export):
            raise ValueError('audit-tokens requires a valid --export ID')
    elif export is not None:
        raise ValueError('--export is only valid with audit-tokens')
    if task in DOCKER_TASKS and (policy.ram_mb < 64 or policy.storage_mb < 3):
        raise ValueError('Docker tasks require at least 64 MiB RAM and 3 MiB storage within original budgets')
    store = safe_store(root)
    with (store / '.lock').open('a+b') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError('Another Autopilot controller is active') from None
        if storage_bytes(store) + RESERVE > policy.storage_mb * 1024**2:
            raise ValueError('Store budget exhausted; preserve/archive evidence before continuing')
        if task in DOCKER_TASKS and not resume:
            pending = [(p.name, a) for p in store.glob('ap-*') if p.is_dir()
                       for a in pending_cleanups(p)]
            if pending:
                raise ValueError('Unverified container cleanup; resume original run first: ' + pending[0][0])
        if resume:
            if not ID.fullmatch(resume):
                raise ValueError('Invalid resume ID')
            folder = store / resume
            config = json.loads((folder / 'run.json').read_bytes())
            if config['task'] != task or config['policy'] != asdict(policy) or config.get('evidence') != evidence or config.get('corpus') != corpus or config.get('export') != export:
                raise ValueError('Resume must use original task, evidence and policy; budget cannot increase')
            if task in DOCKER_TASKS:
                from .sandbox import DockerSandbox
                for attempt in pending_cleanups(folder):
                    sandbox = DockerSandbox(folder, attempt, policy.ram_mb, 1, 0)
                    cleanup = sandbox.cleanup()
                    exclusive(folder / (attempt + '.cleanup.json'),
                              {'attempt': attempt, 'cleanup': cleanup,
                               'utc': datetime.now(timezone.utc).isoformat(), 'recovery': True})
        else:
            run_id = 'ap-' + uuid.uuid4().hex
            folder = store / run_id
            folder.mkdir(mode=0o700)
            exclusive(folder / 'run.json', {'id': run_id, 'task': task,
                      'policy': asdict(policy), 'created_utc': datetime.now(timezone.utc).isoformat(),
                      'version': '0.9', 'source_read_only': True, 'evidence': evidence, 'corpus': corpus, 'export': export,
                      'implementation_sha256': hashlib.sha256(b''.join(
                          p.read_bytes() for p in sorted(Path(__file__).parent.glob('*.py')))).hexdigest()})
        if task in DOCKER_TASKS:
            pending = [(p.name, a) for p in store.glob('ap-*') if p.is_dir()
                       for a in pending_cleanups(p)]
            if pending:
                raise ValueError('Unverified container cleanup; resume original run first: ' + pending[0][0])
        previous = read_events(folder)
        attempts = attempt_start_files(folder)
        # Charge unfinished attempts their full remaining time: never grant budget on crash.
        elapsed = sum(e.get('duration_s', 0) for e in previous)
        finished = {e['attempt'] for e in previous}
        unfinished = [p for p in attempts if p.stem not in finished]
        if unfinished:
            elapsed = policy.seconds
        errors = 0
        stagnant = 0
        fingerprints = set()
        for event in previous:
            errors = errors + 1 if event['status'] != 'ok' else 0
            stagnant = stagnant + 1 if event.get('no_improvement') else 0
            fingerprints.add(event.get('fingerprint'))
        stop = None
        if previous and previous[-1].get('stop_reason') not in (None, 'interrupted'):
            stop = previous[-1]['stop_reason']
        for _ in range(1 if single else policy.cycles):
            if stop:
                break
            if len(attempts) >= policy.cycles:
                stop = 'cycle_limit'
                break
            if elapsed >= policy.seconds:
                stop = 'time_limit_or_unfinished_attempt'
                break
            free = policy.storage_mb * 1024**2 - storage_bytes(store) - RESERVE
            if task in DOCKER_TASKS:
                from .sandbox import SCRATCH_BYTES
                free -= SCRATCH_BYTES
            capacity = min(1024**2, free // (4 if task == 'verify-corpus' else 3 if task in DOCKER_TASKS or task in ('audit-tokens','audit-padding') else 2))
            if capacity < 4096:
                stop = 'storage_limit'
                break
            attempt = 'attempt-' + uuid.uuid4().hex
            start = time.monotonic()
            exclusive(folder / (attempt + '.jsonl'), {'attempt': attempt, 'state': 'started',
                      'utc': datetime.now(timezone.utc).isoformat(), 'task': task})
            attempts.append(folder / (attempt + '.jsonl'))
            peak = None
            interrupted = False
            try:
                extra = {'evidence': evidence} if task in DOCKER_TASKS else {}
                if task == 'verify-corpus':
                    extra['corpus'] = corpus
                if task == 'audit-tokens':
                    extra['export'] = export
                result, peak = supervise(root, task, policy, folder / (attempt + '.output'),
                                         policy.seconds - elapsed, capacity, **extra)
            except KeyboardInterrupt:
                result = {'status': 'interrupted', 'errors': ['Interrupted safely; worker killed']}
                interrupted = True
            except Exception as exc:
                result = {'status': 'failed', 'errors': [f'{type(exc).__name__}: {exc}'],
                          'traceback': traceback.format_exc()[-8192:]}
                if getattr(exc, 'status', None) == 'cleanup_failed':
                    result['cleanup_failed'] = True
            duration = time.monotonic() - start
            elapsed += duration
            fingerprint_basis = result
            if task in DOCKER_TASKS and result.get('checks'):
                fingerprint_basis = {'status': result['status'], 'artifact': result['evidence_artifact'],
                                     'checks': [(r['id'], r['variant'], r['candidate_sha256'],
                                                 r['verification']['status']) for r in result['checks']]}
            if task == 'audit-tokens' and result.get('token_summary'):
                fingerprint_basis = {k:v for k,v in result.items() if k != 'diagnostic_artifact'}
                fingerprint_basis['diagnostic_sha256'] = result.get('diagnostic_artifact',{}).get('sha256')
            digest = hashlib.sha256(encoded(fingerprint_basis)).hexdigest()
            errors = errors + 1 if result['status'] != 'ok' else 0
            stagnant = stagnant + 1 if result.get('no_improvement') else 0
            if result.get('cleanup_failed'):
                stop = 'cleanup_failed'
            elif interrupted:
                stop = 'interrupted'
            elif result.get('regression'):
                stop = 'regression'
            elif errors >= policy.consecutive_errors:
                stop = 'consecutive_errors'
            elif stagnant >= policy.no_improvement:
                stop = 'no_improvement'
            elif digest in fingerprints:
                stop = 'repeated_result'
            elif len(attempts) >= policy.cycles:
                stop = 'cycle_limit'
            event = {'attempt': attempt, 'id': folder.name, 'task': task,
                     'status': result['status'], 'duration_s': duration,
                     'peak_sampled_rss_bytes': peak, 'fingerprint': digest,
                     'result_sha256': hashlib.sha256(encoded(result)).hexdigest(),
                     'no_improvement': result.get('no_improvement', False),
                     'result': result, 'stop_reason': stop,
                     'utc': datetime.now(timezone.utc).isoformat()}
            exclusive(folder / (attempt + '.event.jsonl'), event)
            with (folder / (attempt + '.summary.txt')).open('x', encoding='utf-8') as summary:
                summary.write(readable(event))
            fingerprints.add(digest)
        return {'id': folder.name, 'stop_reason': stop, 'events': read_events(folder),
                'log_directory': str(folder.relative_to(root))}


def readable(event):
    result = event['result']
    lines = [f"{event['id']} | {event['attempt']}",
             f"{event['task']}: {event['status']} | {event['duration_s']:.3f}s",
             f"stop: {event['stop_reason']} | SHA-256: {event['fingerprint']}"]
    if 'teacher_count' in result:
        lines.append(f"Teacher: {result['teacher_count']} (structural audit only)")
    for row in result.get('comparisons', []):
        lines.append(f"{row['artifact']['path']}: base={row['base_passed']}/{row['total']} "
                     f"lora={row['lora_passed']}/{row['total']} "
                     f"wins={len(row['improvements'])} regressions={len(row['regressions'])}")
    if 'development_summary' in result:
        dev = result['development_summary']
        lines.append(f"Development references: {dev['reference_passed']}/{dev['reference_total']}; "
                     f"mutants rejected: {dev['mutants_rejected']}/{dev['mutants_total']}")
    if 'corpus_summary' in result:
        corpus = result['corpus_summary']
        lines.append(f"Corpus: {corpus['passed']}/{corpus['total']} passed; {corpus['unverified']} unverified")
    if 'token_summary' in result:
        stats = result['token_summary']['distributions']['all']
        lines.append(f"Tokens: {stats['count']} records; max={stats['max']}; p95={stats['p95_nearest_rank']}")
        for limit in result['token_summary']['limits']:
            lines.append(f"Limit {limit['limit']}: exceeded={limit['exceeded']}; partial/missing answers={limit['partial_or_missing_assistant']}")
    if 'padding_summary' in result:
        lines.append('Padding audit: '+str(result['padding_summary']))
    for error in result.get('errors', []):
        lines.append('ERROR: ' + str(error)[:1000])
    # Bounded summaries leave room for durable failure records.
    return '\n'.join(lines)[:8192] + '\n'


def read_events(folder):
    events = []
    for path in folder.glob('attempt-*.event.jsonl'):
        if path.stat().st_size > 2 * 1024**2:
            raise ValueError('Event too large')
        events.append(json.loads(path.read_bytes()))
    return sorted(events, key=lambda e: e['utc'])


def report(root, policy):
    store = root / 'local_autopilot'
    if not store.exists():
        return {'runs': [], 'status': 'no_runs'}
    safe_store(root)
    if storage_bytes(store) > policy.storage_mb * 1024**2:
        raise ValueError('Report input exceeds storage budget')
    runs = []
    failed = False
    for folder in sorted(store.glob('ap-*')):
        if folder.is_dir():
            try:
                events = read_events(folder)
            except (OSError, ValueError, KeyError, TypeError) as exc:
                failed = True
                runs.append({'id': folder.name, 'events': [], 'errors': [str(exc)],
                             'pending_cleanup': pending_cleanups(folder),
                             'unfinished_attempts': ['Corrupt journal; preserve original files']})
                continue
            started = {p.stem for p in attempt_start_files(folder)}
            finished = {e['attempt'] for e in events}
            runs.append({'id': folder.name, 'events': events, 'pending_cleanup': pending_cleanups(folder),
                         'stop_reason': events[-1].get('stop_reason') if events else None,
                         'unfinished_attempts': sorted(started - finished)})
    return {'runs': runs, 'status': 'failed' if failed else 'ok',
            'scope': 'Offline evidence only; no new model improvement established'}
