"""Verify a new practice batch before SFT admission; never trains a model."""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import time
import uuid

from .controller import encoded, exclusive, resident_bytes
from .contracts import IMAGES, COMMANDS
from .proposal import require, sha
from .sandbox import DockerSandbox
from .smoke import safe, file_hash, stop, output_bytes
from .tasks import TEACHERS, BENCHMARKS

DATA = 'experiments/proposals/technical-practice-v1/'
STORE = 'local_autopilot/technical-practice-v1'
IDS = ('tech-py-ready-01','tech-py-switch-02','tech-java-cost-03','tech-java-flags-04')
MIB = 1024**2
WALL = 60
STORAGE = 16*MIB
LIMITS = dict(wall_seconds=60,worker_rss_mib=256,container_memory_mib=256,output_mib=16,external_spend=0)


def normalized(text):
    return ' '.join(text.casefold().split())


def check(root):
    root = Path(root).resolve(strict=True)
    pin = json.loads(safe(root,DATA+'execution-pin.json').read_bytes())
    require(pin['limits'] == LIMITS,'Practice limits differ from fixed profile')
    for name,digest in pin['files'].items():
        require(file_hash(safe(root,name)) == digest, 'Practice source/input changed: '+name)
    raw = safe(root,DATA+'cases.jsonl').read_bytes()
    manifest = json.loads(safe(root,DATA+'manifest.json').read_bytes())
    require(sha(raw) == manifest['source_sha256'], 'Practice manifest mismatch')
    rows = [json.loads(line) for line in raw.splitlines()]
    require(tuple(r['id'] for r in rows) == IDS, 'Unexpected practice IDs/order')
    for row in rows:
        require(row['training_eligible'] is False and row['purpose'] == 'candidate_practice_not_teacher',
                'Unreviewed practice cannot be admitted as Teacher')
        require(row['language'] in ('python','java') and len(row['mutants']) == 2, 'Unsupported practice layout')
        for text in (row['candidate']['prompt'],row['candidate']['source'],row['contract'],*row['mutants'].values()):
            require(isinstance(text,str) and 0 < len(text.encode()) <= 65536, 'Invalid/oversized practice text')
        require(len({row['candidate']['source'],*row['mutants'].values()}) == 3, 'Duplicate practice variants')
    # Exact normalized exclusion, plus human review documented separately.
    prompts = {normalized(r['candidate']['prompt']) for r in rows}
    sources = {normalized(r['candidate']['source']) for r in rows}
    require(len(prompts) == len(sources) == 4, 'Duplicate practice content')
    for name in TEACHERS+BENCHMARKS:
        path = safe(root,'experiments/distillation/'+name+'.jsonl')
        require(path.stat().st_size <= MIB,'Oversized exclusion input')
        for line in path.read_bytes().splitlines():
            row = json.loads(line)
            require(row['id'] not in IDS and normalized(row['prompt']) not in prompts
                    and normalized(row.get('reference_solution','')) not in sources, 'Existing dataset overlap')
    corpus = safe(root,'experiments/corpora/nullability-corpus-v1/corpus.jsonl')
    for line in corpus.read_bytes().splitlines():
        row = json.loads(line)['example']
        require(row['id'] not in IDS and normalized(row['prompt']) not in prompts
                and normalized(row['reference_solution']) not in sources, 'Corpus/validation overlap')
    return rows


def bundle(row,source):
    if row['language'] == 'python':
        files = {'Candidate.py':source+'\n'+row['contract']+'\n'}
    else:
        files = {'Candidate.java':'''public class Candidate {
'''+source+'''
static void eq(java.math.BigDecimal value, String expected) {
    if (value.compareTo(new java.math.BigDecimal(expected)) != 0) throw new AssertionError(value);
}
public static void main(String[] args) {
    Candidate c = new Candidate();
'''+row['contract']+'\n}\n}\n'}
    return dict(language=row['language'],image=IMAGES[row['language']],command=COMMANDS[row['language']],
                files=files,contract_sha256={'technical_cases':sha(encoded(row))})


def verify(root,folder,attempt,sandbox_factory=DockerSandbox):
    rows = check(root)
    sandbox = sandbox_factory(folder,attempt,512,WALL,4*MIB)
    preflight = sandbox.preflight([IMAGES[r['language']] for r in rows])
    checks = []
    errors = 0
    with (folder/'checks.jsonl').open('xb') as stream:
        for row in rows:
            variants = [('reference',row['candidate']['source'],True)]
            variants += [(name,source,False) for name,source in row['mutants'].items()]
            for variant,source,expected in variants:
                outcome = sandbox.run(bundle(row,source),len(checks))
                functional = outcome['status'] in ('passed','failed') and outcome.get('passed') is (outcome['status']=='passed')
                clean = outcome.get('cleanup',{}).get('status') in ('removed','absent')
                met = functional and clean and outcome['passed'] == expected
                item = dict(id=row['id'],variant=variant,source_sha256=sha(source.encode()),
                            expected_passed=expected,expectation_met=met,verification=outcome)
                stream.write(encoded(item)); stream.flush(); os.fsync(stream.fileno())
                checks.append(item)
                errors = 0 if functional and clean else errors+1
                if outcome['status'] == 'cleanup_failed' or errors >= 2:
                    return dict(status='failed',checks=checks,error='Infrastructure failure; preserve evidence')
    return dict(status='ok' if len(checks)==12 and all(r['expectation_met'] for r in checks) else 'failed',
                references_passed=sum(r['variant']=='reference' and r['expectation_met'] for r in checks),
                references_total=4,mutants_rejected=sum(r['variant']!='reference' and r['expectation_met'] for r in checks),
                mutants_total=8,checks=checks,docker_preflight=preflight,training_performed=False,
                training_eligible=False,scope='Candidate reference/mutant QA, not model capability evaluation')


def supervise(root,folder):
    env = dict(PATH='/usr/bin:/bin',PYTHONPATH=str(Path(__file__).resolve().parents[2]),
               PYTHONDONTWRITEBYTECODE='1',LC_ALL='C')
    argv = [str(root/'.venv/bin/python'),'-B','-S','-m','josue.autopilot.technical_cycle','_worker','--root',str(root)]
    started = time.monotonic()
    proc = None
    try:
        with (folder/'verification.log').open('xb') as log:
            proc = subprocess.Popen(argv,cwd=root,env=env,stdout=log,stderr=log,start_new_session=True)
            while proc.poll() is None:
                require(time.monotonic()-started < WALL,'Practice wall-clock budget exhausted')
                try:
                    rss = resident_bytes(proc.pid)
                except (OSError,RuntimeError) as exc:
                    try:
                        proc.wait(timeout=0.05)
                    except subprocess.TimeoutExpired:
                        raise exc
                    break
                require(rss <= 256*MIB,'Practice RSS watchdog exceeded')
                require(output_bytes(folder) <= STORAGE-65536,'Practice storage budget exceeded')
                time.sleep(0.02)
        require(proc.returncode == 0,'Practice worker failed; see verification.log')
        require(time.monotonic()-started <= WALL,'Practice wall-clock budget exhausted')
        require(output_bytes(folder) <= STORAGE-65536,'Practice storage budget exceeded')
        return json.loads((folder/'verification.json').read_bytes())
    finally:
        if proc is not None:
            stop(proc)


def execute(root):
    root = Path(root).resolve(strict=True)
    check(root)
    folder = safe(root,STORE)
    folder.parent.mkdir(exist_ok=True,mode=0o700)
    folder.mkdir(mode=0o700)
    attempt = 'attempt-'+uuid.uuid4().hex
    exclusive(folder/'start.json',dict(attempt=attempt,pin_sha256=file_hash(root/(DATA+'execution-pin.json'))))
    sandbox = DockerSandbox(folder,attempt,512,WALL,4*MIB)
    started = time.monotonic()
    result = dict(status='failed')
    try:
        result = supervise(root,folder)
    except KeyboardInterrupt:
        result = dict(status='interrupted',error='User interrupted; partial evidence preserved')
    except Exception as exc:
        result = dict(status='failed',error=f'{type(exc).__name__}: {exc}')
    finally:
        if (folder/(attempt+'.container-intent.json')).exists():
            try:
                exclusive(folder/'cleanup.json',sandbox.cleanup())
            except Exception as exc:
                result = dict(status='cleanup_failed',error=str(exc),previous=result)
    result.update(training_performed=False,training_eligible=False,duration_seconds=time.monotonic()-started)
    result['evidence_sha256'] = {name:file_hash(folder/name) for name in ('checks.jsonl','verification.json','cleanup.json') if (folder/name).exists()}
    exclusive(folder/'summary.json',result)
    return result


def report(root):
    root = Path(root).resolve(strict=True)
    folder = safe(root,STORE)
    if not folder.exists():
        return dict(status='not_started',training_performed=False)
    if not (folder/'summary.json').exists():
        return dict(status='incomplete',error='Preserve journal; no automatic retry')
    result = json.loads((folder/'summary.json').read_bytes())
    for name,digest in result['evidence_sha256'].items():
        require(name in ('checks.jsonl','verification.json','cleanup.json'),'Unexpected evidence name')
        require(file_hash(safe(root,STORE+'/'+name)) == digest,'Saved evidence changed')
    return {k:v for k,v in result.items() if k != 'checks'}


def cleanup(root):
    root = Path(root).resolve(strict=True)
    folder = safe(root,STORE)
    attempt = json.loads(safe(root,STORE+'/start.json').read_bytes())['attempt']
    outcome = DockerSandbox(folder,attempt,512,6,4*MIB).cleanup()
    exclusive(folder/('cleanup-recovery-'+uuid.uuid4().hex+'.json'),outcome)
    return dict(status='ok',cleanup=outcome,training_performed=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('check','verify','report','cleanup','_worker'))
    parser.add_argument('--root',type=Path,default=Path.cwd())
    args = parser.parse_args(argv)
    try:
        if args.action == '_worker':
            resource.setrlimit(resource.RLIMIT_CPU,(WALL,WALL))
            resource.setrlimit(resource.RLIMIT_FSIZE,(STORAGE-65536,STORAGE-65536))
            folder = safe(args.root.resolve(),STORE)
            start = json.loads((folder/'start.json').read_bytes())
            exclusive(folder/'worker-start.json',dict(pid=os.getpid()))
            exclusive(folder/'verification.json',verify(args.root,folder,start['attempt']))
            return 0
        result = (dict(status='ready',references=len(check(args.root)),mutants=8,training_performed=False,
                       training_eligible=False,docker='Checked by verify before candidate execution')
                  if args.action == 'check' else execute(args.root) if args.action == 'verify'
                  else cleanup(args.root) if args.action == 'cleanup' else report(args.root))
        print(json.dumps({k:v for k,v in result.items() if k!='checks'},ensure_ascii=False,indent=2))
        return 0 if result['status'] in ('ready','ok','not_started') else 2
    except (OSError,ValueError,KeyError,TypeError) as exc:
        print('BLOQUEADO:',exc); return 2


if __name__ == '__main__':
    raise SystemExit(main())
