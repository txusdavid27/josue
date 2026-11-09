"""Local-only Docker adapter with bounded I/O and explicit container ownership.

No fallback to host execution, remote endpoints, pulls or privileged containers.
The Docker daemon remains trusted infrastructure, not an absolute security boundary.
"""
import hashlib
import json
import os
import re
import selectors
import subprocess
import time
from pathlib import Path

from .contracts import COMMANDS, IMAGES

ENDPOINT = 'unix:///var/run/docker.sock'
OWNER_KEY = 'org.josue.autopilot.attempt'
NAME = re.compile(r'^attempt-[a-f0-9]{32}$')
IMAGE_ID = re.compile(r'^sha256:[a-f0-9]{64}$')
BINARIES = ('/usr/local/bin/docker', '/opt/homebrew/bin/docker', '/usr/bin/docker')
SCRATCH_BYTES = 2 * 1024**2 + 65536


class SandboxError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def command(argv, timeout, limit=65536, env=None):
    """Drain a pipe incrementally. A noisy candidate cannot fill host RAM/disk."""
    proc = None
    chunks = bytearray()
    deadline = time.monotonic() + timeout
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, env=env, cwd='/', close_fds=True)
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while selector.get_map():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise SandboxError('timeout', 'Docker command exceeded its time budget')
                for key, _ in selector.select(min(remaining, 0.05)):
                    data = os.read(key.fd, min(8192, limit - len(chunks) + 1))
                    if not data:
                        selector.unregister(key.fileobj)
                        continue
                    chunks.extend(data)
                    if len(chunks) > limit:
                        raise SandboxError('output_limit', 'Docker output exceeded byte budget')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise SandboxError('timeout', 'Docker command exceeded its time budget')
            try:
                code = proc.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                raise SandboxError('timeout', 'Docker command exceeded its time budget') from None
        return code, bytes(chunks).decode('utf-8', errors='replace')
    except OSError as exc:
        raise SandboxError('blocked', f'Docker unavailable: {exc}') from exc
    finally:
        if proc is not None:
            if proc.poll() is None:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                proc.wait()
            if proc.stdout is not None:
                proc.stdout.close()


class DockerSandbox:
    def __init__(self, folder, attempt, ram_mb, seconds, input_capacity, runner=command):
        if not NAME.fullmatch(attempt):
            raise ValueError('Invalid attempt ownership ID')
        self.folder = Path(folder).resolve()
        if any(c in str(self.folder) for c in ',\n\r'):
            raise ValueError('Container input path cannot contain comma or newline')
        self.attempt = attempt
        self.name = 'josue-ap-' + attempt[8:]
        self.memory = ram_mb * 1024**2 // 2
        if self.memory < 32 * 1024**2:
            raise ValueError('verify requires at least 64 MiB combined RAM budget')
        self.deadline = time.monotonic() + seconds
        self.input_capacity = input_capacity
        self.input_bytes = 0
        self.runner = runner
        self.binary = next((p for p in BINARIES if Path(p).is_file() and os.access(p, os.X_OK)), None)
        self.config = self.folder / (attempt + '.docker-config')
        if self.config.is_symlink():
            raise ValueError('Symlink Docker config forbidden')
        self.config.mkdir(mode=0o700, exist_ok=True)
        self.env = {'PATH': '/usr/bin:/bin', 'HOME': str(self.config), 'LC_ALL': 'C'}
        self.images = {}
        self.preflight_evidence = None

    def call(self, args, *, cleanup=False, limit=65536):
        if self.binary is None:
            raise SandboxError('blocked', 'No allowlisted local Docker binary')
        # Cleanup has its own fixed emergency allowance after a timeout/cancellation.
        seconds = 2 if cleanup else min(10, self.deadline - time.monotonic())
        if seconds <= 0:
            raise SandboxError('timeout', 'Verification time budget exhausted')
        return self.runner([self.binary, '--config', str(self.config), '--host', ENDPOINT, *args],
                           seconds, limit=limit, env=self.env)

    def preflight(self, images):
        if set(images) - set(IMAGES.values()):
            raise ValueError('Image is not allowlisted')
        code, output = self.call(['info', '--format', '{{json .}}'])
        if code:
            diagnostic = '\n'.join(line for line in output.splitlines()
                                   if not line.lstrip().startswith('{'))[-1000:]
            raise SandboxError('blocked', 'Local Docker unavailable: ' + (diagnostic or f'exit {code}'))
        info = json.loads(output)
        required = ('MemoryLimit', 'SwapLimit', 'PidsLimit', 'CpuCfsQuota')
        if info.get('OSType') != 'linux' or any(info.get(k) is not True for k in required):
            raise SandboxError('blocked', 'Linux daemon with memory/swap/PID/CPU limits required')
        self.preflight_evidence = {k: info[k] for k in ('OSType', *required)}
        for image in sorted(set(images)):
            code, output = self.call(['image', 'inspect', '--format', '{{.Id}}', image])
            image_id = output.strip()
            if code or not IMAGE_ID.fullmatch(image_id):
                raise SandboxError('blocked', 'Required cached image unavailable: ' + image)
            self.images[image] = image_id
        return {'endpoint': ENDPOINT, 'daemon': self.preflight_evidence,
                'image_ids': self.images.copy()}

    def inspect(self, *, cleanup=False):
        code, output = self.call(['container', 'inspect', self.name], cleanup=cleanup)
        if code:
            if 'no such container' in output.lower() or 'no such object' in output.lower():
                return None
            raise SandboxError('cleanup_failed' if cleanup else 'runner_error', output[-1000:])
        try:
            items = json.loads(output)
            item = items[0]
            labels = item['Config']['Labels'] or {}
            if len(items) != 1 or labels.get(OWNER_KEY) != self.attempt:
                raise ValueError('Ownership mismatch')
            return item
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise SandboxError('cleanup_failed' if cleanup else 'runner_error',
                               'Cannot verify container ownership') from exc

    def cleanup(self):
        item = self.inspect(cleanup=True)
        if item is None:
            return {'status': 'absent', 'container': self.name}
        code, output = self.call(['container', 'rm', '--force', self.name], cleanup=True)
        if code or self.inspect(cleanup=True) is not None:
            raise SandboxError('cleanup_failed', 'Owned container removal not verified: ' + output[-500:])
        return {'status': 'removed', 'container': self.name}

    def run(self, prepared, index):
        if prepared.get('command') != COMMANDS.get(prepared.get('language')):
            raise ValueError('Container command is not allowlisted')
        if prepared['image'] != IMAGES.get(prepared['language']):
            raise ValueError('Container image/language mismatch')
        if prepared['image'] not in self.images:
            raise SandboxError('blocked', 'Image was not preflighted')
        if type(index) is not int or index < 0:
            raise ValueError('Invalid input index')
        inputs = self.folder / (self.attempt + '.inputs') / str(index)
        inputs.mkdir(parents=True, mode=0o755)
        # Docker user 65534 must traverse the read-only bind, not the private store.
        os.chmod(inputs.parent, 0o755)
        os.chmod(inputs, 0o755)
        file_hashes = {}
        for name, source in prepared['files'].items():
            if name not in ('Candidate.py', 'Candidate.java', 'fixture.json', 'check.py'):
                raise ValueError('Unexpected container input filename')
            raw = source.encode('utf-8')
            if self.input_bytes + len(raw) > self.input_capacity:
                raise SandboxError('storage_limit', 'Container input capacity exhausted')
            with (inputs / name).open('xb') as stream:
                stream.write(raw)
            os.chmod(inputs / name, 0o444)
            self.input_bytes += len(raw)
            file_hashes[name] = hashlib.sha256(raw).hexdigest()
        image_id = self.images[prepared['image']]
        argv = ['container', 'create', '--name', self.name,
                '--label', OWNER_KEY + '=' + self.attempt, '--pull', 'never',
                '--network', 'none', '--read-only', '--cap-drop', 'ALL',
                '--security-opt', 'no-new-privileges', '--pids-limit', '64',
                '--memory', str(self.memory), '--memory-swap', str(self.memory), '--cpus', '1',
                '--user', '65534:65534', '--log-driver', 'none', '--shm-size', '65536', '--workdir', '/work',
                '--ulimit', 'core=0:0', '--ulimit', 'nofile=128:128',
                '--ulimit', 'fsize=1048576:1048576',
                '--tmpfs', '/work:rw,noexec,nosuid,nodev,mode=1777,size=1m',
                '--tmpfs', '/tmp:rw,noexec,nosuid,nodev,mode=1777,size=1m',
                '--mount', f'type=bind,src={inputs},dst=/input,readonly',
                '--env', 'JAVA_TOOL_OPTIONS=-XX:MaxRAMPercentage=60.0 -XX:ActiveProcessorCount=1 -XX:-UsePerfData',
                '--entrypoint', '/bin/sh', image_id, '-c', prepared['command']]
        result = None
        try:
            intent = self.folder / (self.attempt + '.container-intent.json')
            if not intent.exists():
                with intent.open('x', encoding='utf-8') as stream:
                    json.dump({'attempt': self.attempt, 'container': self.name,
                               'owner_label': OWNER_KEY}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
            code, output = self.call(argv)
            if code:
                raise SandboxError('runner_error', 'Container create failed: ' + output[-1000:])
            item = self.inspect()
            if item is None:
                raise SandboxError('runner_error', 'Created container missing')
            host = item['HostConfig']
            if (host.get('Memory') != self.memory or host.get('MemorySwap') != self.memory
                    or host.get('NanoCpus') != 10**9 or host.get('PidsLimit') != 64
                    or host.get('NetworkMode') != 'none' or not host.get('ReadonlyRootfs')
                    or host.get('Privileged') or item['Config'].get('User') != '65534:65534'
                    or 'ALL' not in (host.get('CapDrop') or [])
                    or not any(s in ('no-new-privileges', 'no-new-privileges=true')
                               for s in (host.get('SecurityOpt') or []))
                    or host.get('LogConfig', {}).get('Type') != 'none'
                    or host.get('ShmSize') != 65536):
                raise SandboxError('blocked', 'Container resource/isolation settings not confirmed')
            code, output = self.call(['container', 'start', '--attach', self.name], limit=8192)
            item = self.inspect()
            if item is None or item['State'].get('Running') is not False:
                raise SandboxError('runner_error', 'Container did not finish')
            state = item['State']
            exit_code = state.get('ExitCode')
            if type(exit_code) is not int or (code != 0 and exit_code == 0):
                raise SandboxError('runner_error', 'Docker client/container exit codes disagree')
            if state.get('OOMKilled'):
                status = 'memory_limit'
            else:
                status = 'passed' if exit_code == 0 else 'failed'
            result = {'status': status, 'passed': status == 'passed', 'exit_code': exit_code,
                      'output': output[-1800:], 'image_id': image_id,
                      'inputs_sha256': file_hashes, 'contract_sha256': prepared['contract_sha256'],
                      'container_memory_bytes': self.memory}
        except (SandboxError, ValueError, KeyError, TypeError) as exc:
            result = {'status': getattr(exc, 'status', 'runner_error'), 'passed': False,
                      'error': str(exc)[:1000], 'image_id': image_id, 'inputs_sha256': file_hashes}
        finally:
            # Cancellation also passes through here. Parent repeats cleanup if the worker is killed.
            try:
                cleanup = self.cleanup()
            except (SandboxError, ValueError, OSError) as exc:
                if result is None:
                    raise
                result['original_status'] = result['status']
                result.update(status='cleanup_failed', passed=False, cleanup_error=str(exc)[:1000])
            else:
                if result is not None:
                    result['cleanup'] = cleanup
        return result
