"""Fixed validation generation + isolated Docker contracts, never training.

Only prompt-only records are read by generation workers. Reference solutions,
fixtures and tests are consumed solely by trusted verification code.
"""
import argparse
import copy
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone

from .controller import encoded, exclusive, resident_bytes
from .corpus import prepare_entry, teacher_modules
from .contracts import IMAGES
from .proposal import require, sha
from .sandbox import DockerSandbox, SandboxError
from .smoke import ADAPTER, PARAMETERS, file_hash, safe, output_bytes, stop
from . import validation_compare as loss_compare

FOLDER = 'local_autopilot/functional-nullability-smoke-v1'
PROPOSAL = 'experiments/proposals/nullability-functional-v1/'
PROMPTS = PROPOSAL+'prompts.jsonl'
PIN = PROPOSAL+'execution-pin-v2.json'
MIB = 1024**2
WALL = 600
RSS = 4096*MIB
STORAGE = 16*MIB
GENERATION = dict(temperature=0.0, max_tokens=512, seed=42, max_prompt_tokens=1536,
                  prefill_step_size=128, shared_cache=False)
LIMITS = dict(wall_seconds=600, generation_rss_watchdog_mib=4096,
              verifier_rss_watchdog_mib=256, container_memory_mib=256,
              mlx_guidance_mib=3072, output_storage_mib=16, external_spend=0)
FUNCTIONAL = ('passed', 'failed', 'syntax_or_extraction_error')


def prompt_only(expected):
    rows = []
    for identifier, record in expected:
        messages = record['messages']
        require([m['role'] for m in messages] == ['system', 'user', 'assistant'], 'Unsupported SFT roles')
        clean = [dict(role=m['role'], content=m['content']) for m in messages[:-1]]
        rows.append(dict(id=identifier, messages=clean, messages_sha256=sha(encoded(clean))))
    return rows


def read_prompts(root):
    rows = [json.loads(line) for line in safe(root, PROMPTS).read_bytes().splitlines()]
    require(len(rows) == 11 and len({r['id'] for r in rows}) == 11, 'Expected eleven unique prompts')
    for row in rows:
        require(set(row) == {'id', 'messages', 'messages_sha256'}, 'Unexpected prompt fields')
        require([m['role'] for m in row['messages']] == ['system', 'user'], 'Assistant/reference in prompt')
        require(all(set(m) == {'role','content'} and isinstance(m['content'], str) for m in row['messages']),
                'Unexpected message fields')
        require(sha(encoded(row['messages'])) == row['messages_sha256'], 'Prompt hash mismatch')
    return rows


def preflight(root, resources=True):
    root = Path(root).resolve(strict=True)
    info = loss_compare.preflight(root, resources=resources)
    previous = loss_compare.report(root)
    require(previous['status'] == 'ok', 'Complete paired reference-loss comparison first')
    pin = json.loads(safe(root, PIN).read_bytes())
    for relative, digest in pin['files'].items():
        require(file_hash(safe(root, relative)) == digest, 'Functional input/source changed: '+relative)
    require(pin['generation'] == GENERATION, 'Generation profile changed')
    require(pin['limits'] == LIMITS, 'Functional limits changed')
    expected = prompt_only(loss_compare.validation_rows(root))
    require(read_prompts(root) == expected, 'Prompts do not match the eleven validation statements')
    info.update(generation=GENERATION, evaluation='functional', functional_pin_sha256=file_hash(root/PIN),
                limits=LIMITS,docker='Checked at run start before any generation', training_performed=False)
    for key in ('mask_prompt','max_seq_length','batch_size'):
        info.pop(key,None)
    return info


def validation_entries(root):
    path = 'experiments/corpora/nullability-corpus-v1/corpus.jsonl'
    entries = [json.loads(line) for line in safe(root, path).read_bytes().splitlines()]
    selected = {entry['id']:entry for entry in entries}
    ids = [r['id'] for r in read_prompts(root)]
    require(all(i in selected for i in ids), 'Missing validation contract')
    return [selected[i] for i in ids]


def candidate_bundle(entry, response):
    require(isinstance(response,str) and response.strip() and len(response.encode()) <= 65536,
            'Missing or oversized generated code')
    # Trusted text extraction only. Candidate text is never compiled/executed on host.
    source = teacher_modules()['verify_refactors'].unfence(response)
    candidate = copy.deepcopy(entry)
    candidate['example']['reference_solution'] = source
    return prepare_entry(candidate)


def generated_rows(root, folder, variant):
    raw = safe(root, FOLDER+'/'+variant+'.jsonl').read_bytes()
    rows = [json.loads(line) for line in raw.splitlines()]
    prompts = read_prompts(root)
    require(len(rows) == 11, 'Incomplete generation: '+variant)
    for row, prompt in zip(rows, prompts):
        require(row['variant'] == variant and row['id'] == prompt['id']
                and row['messages_sha256'] == prompt['messages_sha256'], 'Unpaired generation')
        require(isinstance(row['response'],str) and len(row['response'].encode()) <= 65536
                and sha(row['response'].encode()) == row['response_sha256'], 'Response hash/size mismatch')
        require(type(row['generation_tokens']) is int and 0 <= row['generation_tokens'] <= 512,
                'Generation token budget violated')
    return rows, sha(raw)


def summarize(checks, ids):
    expected = [(identifier, variant) for identifier in ids for variant in ('base','lora')]
    require([(r['id'],r['variant']) for r in checks] == expected, 'Incomplete/reordered functional checks')
    require(all(r['verification']['status'] in FUNCTIONAL for r in checks),
            'Infrastructure failure is not a functional model failure')
    for row in checks:
        outcome = row['verification']
        require(outcome.get('passed') is (outcome['status'] == 'passed'), 'Inconsistent verification status')
        if outcome['status'] in ('passed','failed'):
            require(outcome.get('cleanup',{}).get('status') in ('absent','removed'), 'Cleanup unverified')
    grouped = {v:{r['id']:r['verification']['passed'] for r in checks if r['variant'] == v}
               for v in ('base','lora')}
    base, lora = grouped['base'], grouped['lora']
    improvements = [i for i in ids if not base[i] and lora[i]]
    regressions = [i for i in ids if base[i] and not lora[i]]
    return dict(total=11, base_passed=sum(base.values()), lora_passed=sum(lora.values()),
                improvements=improvements, regressions=regressions,
                net_gain=sum(lora.values())-sum(base.values()),
                both_passed=[i for i in ids if base[i] and lora[i]],
                both_failed=[i for i in ids if not base[i] and not lora[i]],
                scope='Functional development validation only; no independent reserved test',
                adapter_promoted=False, training_performed=False)


def verify_candidates(root, folder, attempt, remaining, sandbox_factory=DockerSandbox):
    entries = validation_entries(root)
    base, _ = generated_rows(root,folder,'base')
    lora, _ = generated_rows(root,folder,'lora')
    require(all(a['prompt_tokens_sha256'] == b['prompt_tokens_sha256'] for a,b in zip(base,lora)),
            'Base/LoRA tokenized prompts differ')
    sandbox = sandbox_factory(folder,attempt,512,remaining,4*MIB)
    preflight_evidence = sandbox.preflight([IMAGES[e['example']['language']] for e in entries])
    checks = []
    consecutive = 0
    with (folder/'checks.jsonl').open('xb') as progress:
        for entry, left, right in zip(entries,base,lora):
            for row in (left,right):
                try:
                    prepared = candidate_bundle(entry,row['response'])
                except (ValueError,KeyError,SyntaxError) as exc:
                    outcome = dict(status='syntax_or_extraction_error',passed=False,error=str(exc)[:500])
                else:
                    outcome = sandbox.run(prepared,len(checks))
                item = dict(id=entry['id'],variant=row['variant'],response_sha256=row['response_sha256'],
                            verification=outcome)
                progress.write(encoded(item)); progress.flush(); os.fsync(progress.fileno())
                checks.append(item)
                consecutive = 0 if outcome['status'] in FUNCTIONAL else consecutive+1
                if outcome['status'] == 'cleanup_failed' or consecutive >= 2:
                    return dict(status='failed',checks=checks,error='Infrastructure/cleanup failure; preserved partial checks')
    if any(r['verification']['status'] not in FUNCTIONAL for r in checks):
        return dict(status='failed',checks=checks,error='Some candidates were not functionally verified')
    return dict(status='ok',comparison=summarize(checks,[e['id'] for e in entries]),
                checks=checks,docker_preflight=preflight_evidence)


def supervise(root, folder, phase, deadline):
    require(phase in ('base','lora','verify'), 'Phase not allowlisted')
    env = dict(PATH='/usr/bin:/bin', PYTHONPATH=str(Path(__file__).resolve().parents[2]),
               PYTHONDONTWRITEBYTECODE='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
               HF_HUB_DISABLE_TELEMETRY='1', DO_NOT_TRACK='1', TOKENIZERS_PARALLELISM='false',
               RAYON_NUM_THREADS='1', OMP_NUM_THREADS='1', LC_ALL='C', TERM='dumb')
    interpreter = root/('.venv/bin/python' if phase == 'verify' else '.venv-training/bin/python')
    argv = [str(interpreter),'-B', *(['-S'] if phase == 'verify' else []), '-m',
            'josue.autopilot.functional_compare','_worker','--root',str(root),'--phase',phase,
            '--remaining',str(max(0,deadline-time.monotonic()))]
    proc = None
    peak = 0
    ram_limit = 256*MIB if phase == 'verify' else RSS
    try:
        with (folder/(phase+'.log')).open('xb') as log:
            proc = subprocess.Popen(argv,cwd=root,env=env,stdout=log,stderr=log,start_new_session=True)
            while proc.poll() is None:
                require(time.monotonic() < deadline,'Functional wall-clock budget exhausted')
                try:
                    current = resident_bytes(proc.pid)
                except (OSError,RuntimeError) as observation_error:
                    # proc_pidinfo may lose a terminating process before waitpid
                    # sees its exit. Confirm termination within 50 ms; never
                    # treat unreadable RAM on a live worker as zero usage.
                    try:
                        proc.wait(timeout=0.05)
                    except subprocess.TimeoutExpired:
                        raise observation_error
                    break
                peak = max(peak,current)
                require(current <= ram_limit,'Functional RSS watchdog exceeded')
                require(output_bytes(folder) <= STORAGE-131072,'Functional storage budget exceeded')
                time.sleep(0.02)
        require(proc.returncode == 0, phase+' worker failed; see '+phase+'.log')
        require(time.monotonic() <= deadline,'Functional wall-clock budget exhausted')
        require(output_bytes(folder) <= STORAGE-131072,'Functional storage budget exceeded')
        return peak
    finally:
        if proc is not None:
            stop(proc)


def execute(root):
    root = Path(root).resolve(strict=True)
    info = preflight(root)
    folder = safe(root,FOLDER)
    folder.parent.mkdir(mode=0o700,exist_ok=True)
    folder.mkdir(mode=0o700)
    start = time.monotonic()
    attempt = 'attempt-'+uuid.uuid4().hex
    exclusive(folder/'start.json',dict(utc=datetime.now(timezone.utc).isoformat(),attempt=attempt,preflight=info))
    sandbox = DockerSandbox(folder,attempt,512,WALL,4*MIB)
    peak = 0
    result = dict(status='failed',training_performed=False)
    try:
        # No expensive inference until daemon, limits and cached images are confirmed.
        initial = sandbox.preflight([IMAGES[e['example']['language']] for e in validation_entries(root)])
        exclusive(folder/'docker-preflight.json',initial)
        for phase in ('base','lora'):
            peak = max(peak,supervise(root,folder,phase,start+WALL))
            generated_rows(root,folder,phase)
        peak = max(peak,supervise(root,folder,'verify',start+WALL))
        result = json.loads(safe(root,FOLDER+'/verification.json').read_bytes())
        require(result['status'] == 'ok','Verification incomplete; see verification.json and checks.jsonl')
        # Independently recompute the comparison from durable checks.
        checks = [json.loads(line) for line in (folder/'checks.jsonl').read_bytes().splitlines()]
        require(result['comparison'] == summarize(checks,[r['id'] for r in read_prompts(root)]),
                'Verification summary mismatch')
    except KeyboardInterrupt:
        result = dict(status='interrupted',error='User interruption; partial evidence preserved')
    except Exception as exc:
        result = dict(status='blocked' if isinstance(exc,SandboxError) else 'failed',
                      error=f'{type(exc).__name__}: {exc}')
    finally:
        # A killed Docker CLI does not stop its container. Inspect ownership and
        # repeat emergency cleanup independently, including on interrupted workers.
        if (folder/(attempt+'.container-intent.json')).exists():
            try:
                cleanup = sandbox.cleanup()
                exclusive(folder/'cleanup.json',cleanup)
            except Exception as exc:
                result = dict(status='cleanup_failed',error=str(exc),previous_result=result)
    result.update(duration_seconds=time.monotonic()-start,sampled_peak_rss_bytes=peak,
                  training_performed=False,adapter_promoted=False,utc=datetime.now(timezone.utc).isoformat())
    result['evidence_sha256'] = {name:file_hash(folder/name) for name in
                               ('base.jsonl','lora.jsonl','checks.jsonl','verification.json','cleanup.json')
                               if (folder/name).is_file()}
    exclusive(folder/'summary.json',result)
    return result


def generate(root,folder,variant):
    # This worker reads only the prompt-only file, local weights and adapter config.
    # It never opens the validation/reference file or imports contract fixtures.
    def offline(event,args):
        if event in ('socket.connect','socket.getaddrinfo','socket.bind'):
            raise PermissionError('Network disabled during generation')
    sys.addaudithook(offline)
    import mlx.core as mx
    require(mx.metal.is_available(),'Metal required; no CPU generation fallback')
    mx.set_memory_limit(3072*MIB); mx.set_cache_limit(64*MIB)
    from mlx_lm.utils import load
    from mlx_lm.generate import stream_generate
    from mlx_lm.sample_utils import make_sampler
    model,tokenizer = load(str(root/PARAMETERS['model']),
                           adapter_path=str(root/ADAPTER) if variant == 'lora' else None,
                           tokenizer_config={'trust_remote_code':False},trust_remote_code=False)
    model.freeze(); model.eval()
    with (folder/(variant+'.jsonl')).open('xb') as stream:
        for item in read_prompts(root):
            mx.random.seed(42)
            tokens = tokenizer.apply_chat_template(item['messages'],add_generation_prompt=True,return_dict=False)
            require(len(tokens) <= GENERATION['max_prompt_tokens'],'Prompt context budget exceeded')
            started = time.monotonic()
            answer = ''
            last = None
            for response in stream_generate(model,tokenizer,tokens,max_tokens=512,
                                            sampler=make_sampler(temp=0.0),prefill_step_size=128):
                answer += response.text
                require(len(answer.encode()) <= 65536,'Response exceeds byte budget')
                last = response
            row = dict(id=item['id'],variant=variant,messages_sha256=item['messages_sha256'],
                       prompt_tokens_sha256=sha(encoded(tokens)),response=answer,
                       response_sha256=sha(answer.encode()),generation_tokens=last.generation_tokens if last else 0,
                       finish_reason=last.finish_reason if last else 'empty',duration_seconds=time.monotonic()-started)
            stream.write(encoded(row)); stream.flush(); os.fsync(stream.fileno())
            mx.clear_cache()


def worker(root,phase,remaining):
    require(phase in ('base','lora','verify') and 0 < remaining <= WALL,'Invalid private worker phase/budget')
    resource.setrlimit(resource.RLIMIT_CPU,(WALL,WALL))
    resource.setrlimit(resource.RLIMIT_FSIZE,(STORAGE-131072,STORAGE-131072))
    root = Path(root).resolve(strict=True)
    folder = safe(root,FOLDER)
    start = json.loads((folder/'start.json').read_bytes())
    exclusive(folder/(phase+'-start.json'),dict(pid=os.getpid()))
    if phase == 'verify':
        result = verify_candidates(root,folder,start['attempt'],remaining)
        exclusive(folder/'verification.json',result)
    else:
        generate(root,folder,phase)


def report(root):
    root = Path(root).resolve(strict=True)
    folder = safe(root,FOLDER)
    if not folder.exists():
        return dict(status='not_started',training_performed=False)
    if not (folder/'summary.json').exists():
        return dict(status='incomplete',error='Preserve partial evidence; no automatic retry')
    summary = json.loads((folder/'summary.json').read_bytes())
    for name,digest in summary.get('evidence_sha256',{}).items():
        require(name in ('base.jsonl','lora.jsonl','checks.jsonl','verification.json','cleanup.json'),
                'Unexpected evidence name')
        require(file_hash(safe(root,FOLDER+'/'+name)) == digest,'Saved evidence changed: '+name)
    if summary['status'] == 'ok':
        base,_ = generated_rows(root,folder,'base'); lora,_ = generated_rows(root,folder,'lora')
        require(all(a['prompt_tokens_sha256'] == b['prompt_tokens_sha256'] for a,b in zip(base,lora)),
                'Prompt token mismatch')
        checks = [json.loads(line) for line in (folder/'checks.jsonl').read_bytes().splitlines()]
        responses = {(r['id'],r['variant']):r['response_sha256'] for r in base+lora}
        require(all(r['response_sha256'] == responses[(r['id'],r['variant'])] for r in checks),
                'Checks do not match generated responses')
        require(summary['comparison'] == summarize(checks,[r['id'] for r in read_prompts(root)]),
                'Saved comparison mismatch')
    # Full raw checks remain in files; terminal report stays readable.
    return {k:v for k,v in summary.items() if k != 'checks'}


def cleanup_owned(root):
    """Emergency recovery only; never regenerate, overwrite or touch other containers."""
    root = Path(root).resolve(strict=True)
    folder = safe(root,FOLDER)
    start = json.loads(safe(root,FOLDER+'/start.json').read_bytes())
    sandbox = DockerSandbox(folder,start['attempt'],512,6,4*MIB)
    cleanup = sandbox.cleanup()
    exclusive(folder/('cleanup-recovery-'+uuid.uuid4().hex+'.json'),cleanup)
    return dict(status='ok',cleanup=cleanup,training_performed=False,
                note='Original experiment status preserved; no automatic retry')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('check','run','report','cleanup','_worker'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    parser.add_argument('--phase',choices=('base','lora','verify'))
    parser.add_argument('--remaining',type=float)
    args = parser.parse_args(argv)
    try:
        require((args.action == '_worker' and args.phase is not None and args.remaining is not None)
                or (args.action != '_worker' and args.phase is None and args.remaining is None),
                'Phase and remaining budget are private to worker')
        if args.action == '_worker':
            worker(args.root,args.phase,args.remaining); return 0
        result = (preflight(args.root) if args.action == 'check' else execute(args.root)
                  if args.action == 'run' else cleanup_owned(args.root) if args.action == 'cleanup' else report(args.root))
        if args.action == 'run':
            result = report(args.root)
        print(json.dumps(result,ensure_ascii=False,indent=2))
        return 0 if result['status'] in ('ready','ok','not_started') else 2
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        print('BLOQUEADO:',exc); return 2


if __name__ == '__main__':
    raise SystemExit(main())
