"""Optional pinned OpenJarvis sidecar: loopback MLX, no tools/cloud/voice changes."""
import argparse
import importlib.metadata
import ipaddress
import json
import os
from pathlib import Path
import sys
import urllib.request
import urllib.parse

REVISION = '9797c9c18b34ab6bc01f3128625fe8f83eee0842'
UPSTREAM = 'http://127.0.0.1:8765'
PORT = 8766
LOCAL_MODEL = 'josue-local'


class LocalModelEngine:
    """Expose a slash-free public ID; map it to the local path only at MLX.

    OpenJarvis's direct router treats arbitrary slash-containing IDs as
    OpenRouter models. Never give that router a filesystem/Hugging Face path.
    """
    engine_id = 'mlx'
    is_cloud = False

    def __init__(self,engine,upstream_model):
        if not isinstance(upstream_model,str) or not upstream_model:
            raise ValueError('The upstream local model ID must be nonempty')
        self._local_engine = engine
        self._upstream_model = upstream_model

    def list_models(self):
        return [LOCAL_MODEL]

    def health(self):
        return self._local_engine.health()

    def _target(self,model,kwargs):
        if model != LOCAL_MODEL or 'tools' in kwargs or 'tool_choice' in kwargs:
            raise ValueError('Only the configured local model without tools is permitted')
        return self._upstream_model

    def generate(self,messages,*,model=LOCAL_MODEL,**kwargs):
        target = self._target(model,kwargs)
        result = dict(self._local_engine.generate(messages,model=target,**kwargs))
        result['model'] = LOCAL_MODEL
        return result

    async def stream(self,messages,*,model=LOCAL_MODEL,**kwargs):
        target = self._target(model,kwargs)
        async for token in self._local_engine.stream(messages,model=target,**kwargs):
            yield token


def require_local(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1','::1','localhost') or parsed.username or parsed.password:
        raise ValueError('Only loopback HTTP endpoints are permitted')
    return url


def pinned_install():
    dist = importlib.metadata.distribution('OpenJarvis')
    direct = json.loads(dist.read_text('direct_url.json') or '{}')
    if direct.get('vcs_info',{}).get('commit_id') != REVISION:
        raise ValueError('OpenJarvis installation must match the reviewed git commit')
    return dist.version


def offline_audit(event,args):
    if event == 'socket.connect':
        address = args[1]
        if not isinstance(address,tuple):
            raise PermissionError('Non-IP connections disabled in OpenJarvis pilot')
        host = address[0]
        if isinstance(host,bytes):
            host = host.decode('ascii')
        try:
            local = ipaddress.ip_address(host).is_loopback
        except ValueError:
            local = host == 'localhost'
        if not local:
            raise PermissionError('External connections disabled in OpenJarvis pilot')
    if event == 'socket.getaddrinfo':
        host = args[0].decode('ascii') if isinstance(args[0],bytes) else args[0]
        if host not in ('127.0.0.1','::1','localhost',None):
            raise PermissionError('External DNS disabled in OpenJarvis pilot')


def validate_request(path,method,body):
    if (path,method) not in (('/v1/models','GET'),('/v1/chat/completions','POST'),('/josue/health','GET')):
        raise ValueError('Endpoint disabled in JOSUE pilot')
    if method == 'POST':
        if len(body) > 65536:
            raise ValueError('Request exceeds 64 KiB')
        data = json.loads(body)
        if set(data)-{'model','messages','stream','max_tokens','temperature','repetition_penalty','repetition_context_size'}:
            raise ValueError('Tools and unknown fields disabled')
        if type(data.get('max_tokens',120)) is not int or not 1 <= data.get('max_tokens',120) <= 512:
            raise ValueError('max_tokens must be 1..512')
        if not isinstance(data.get('messages'),list) or not data['messages']:
            raise ValueError('Messages required')
        for item in data['messages']:
            if set(item) != {'role','content'} or item['role'] not in ('system','user','assistant') or not isinstance(item['content'],str):
                raise ValueError('Text messages only; no tool calls')
        return data


def build_app(root):
    pinned_install()
    require_local(UPSTREAM)
    for name in list(os.environ):
        if name.lower().endswith('_proxy') or name in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','DEEPGRAM_API_KEY','GOOGLE_API_KEY',
                                                       'GEMINI_API_KEY','OPENROUTER_API_KEY','MINIMAX_API_KEY','ATLASCLOUD_API_KEY'):
            os.environ.pop(name,None)
    os.environ.update(HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1',DO_NOT_TRACK='1')
    sys.addaudithook(offline_audit)
    # Probe only the existing MLX process; this sidecar does not load more weights.
    with urllib.request.urlopen(UPSTREAM+'/v1/models',timeout=5) as stream:
        model = json.loads(stream.read(65536))['data'][0]['id']
    from openjarvis.core.config import JarvisConfig
    from openjarvis.engine.openai_compat_engines import MLXEngine
    from openjarvis.server.app import create_app
    from starlette.responses import JSONResponse
    cfg = JarvisConfig()
    cfg.analytics.enabled = False
    cfg.engine.default = 'mlx'; cfg.engine.mlx.host = UPSTREAM
    cfg.intelligence.default_model = LOCAL_MODEL; cfg.intelligence.fallback_model = ''
    cfg.agent.default_agent = 'simple'; cfg.agent.tools = ''; cfg.tools.enabled = ''
    cfg.speech.backend = 'faster-whisper'
    cfg.traces.db_path = str(root/'local_openjarvis/traces.db')
    cfg.telemetry.db_path = str(root/'local_openjarvis/telemetry.db')
    (root/'local_openjarvis').mkdir(exist_ok=True,mode=0o700)
    engine = LocalModelEngine(MLXEngine(host=UPSTREAM),model)
    app = create_app(engine=engine,model=LOCAL_MODEL,config=cfg,engine_name='mlx',
                     agent=None,speech_backend=None,agent_manager=None,agent_scheduler=None,
                     mcp_tools=[],mcp_clients=[],cors_origins=[])

    @app.get('/josue/health')
    def health():
        return dict(service='josue-openjarvis',revision=REVISION,bridge_revision=2,
                    model=LOCAL_MODEL,tools=False,cloud=False)

    @app.middleware('http')
    async def gate(request,call_next):
        try:
            parts = []; size = 0
            async for part in request.stream():
                size += len(part)
                if size > 65536:
                    raise ValueError('Request exceeds 64 KiB')
                parts.append(part)
            body = b''.join(parts)
            request._body = body
            data = validate_request(request.url.path,request.method,body)
            if data and data.get('model',LOCAL_MODEL) not in (LOCAL_MODEL,model):
                raise ValueError('Only the configured local model is permitted')
            if data:
                # MLX permits an omitted model, but OpenJarvis's request schema
                # requires one. Complete it only with the fixed local target.
                data['model'] = LOCAL_MODEL
                request._body = json.dumps(data).encode()
        except (ValueError,KeyError,TypeError) as exc:
            return JSONResponse({'error':str(exc)},status_code=403)
        return await call_next(request)
    return app


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('check','serve'))
    parser.add_argument('--root',type=Path,default=Path(__file__).resolve().parents[2])
    args = parser.parse_args(argv)
    try:
        if args.action == 'check':
            print(json.dumps(dict(status='ready',version=pinned_install(),revision=REVISION,bridge_revision=2,
                                  model=LOCAL_MODEL,upstream=UPSTREAM,tools=False)))
        else:
            import uvicorn
            uvicorn.run(build_app(args.root.resolve()),host='127.0.0.1',port=PORT,workers=1,timeout_keep_alive=5)
        return 0
    except (ImportError,ValueError,OSError) as exc:
        print('OpenJarvis no disponible:',exc,file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
