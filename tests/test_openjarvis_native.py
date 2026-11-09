"""Real OpenJarvis/FastAPI route test, with only the upstream engine simulated."""
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, AsyncMock

from josue import openjarvis_bridge as bridge
from josue.voice.brain import parse_openai_sse


class LoopbackAuditTests(unittest.TestCase):
    def test_binary_hostnames_remain_local_only(self):
        bridge.offline_audit('socket.getaddrinfo',(b'127.0.0.1',8765))
        bridge.offline_audit('socket.connect',(None,(b'127.0.0.1',8765)))
        with self.assertRaises(PermissionError):
            bridge.offline_audit('socket.getaddrinfo',(b'example.com',443))
        with self.assertRaises(PermissionError):
            bridge.offline_audit('socket.connect',(None,(b'8.8.8.8',443)))


@unittest.skipUnless(importlib.util.find_spec('openjarvis'), 'Optional OpenJarvis environment unavailable')
class OpenJarvisNativeTests(unittest.TestCase):
    def test_real_routes_accept_tony_missing_model_and_preserve_request_guards(self):
        from fastapi.testclient import TestClient
        from openjarvis.engine.openai_compat_engines import MLXEngine

        class LocalEngine:
            engine_id = 'mlx'
            calls = []
            def health(self): return True
            def list_models(self): return ['/Users/example/josue/local_models/qwen2.5-coder-3b-4bit']
            def generate(self,messages,**kwargs):
                self.calls.append(kwargs)
                return dict(content='Respuesta local.',model=kwargs['model'],usage={})
            async def stream(self,messages,**kwargs):
                self.calls.append(kwargs)
                yield 'Hola, señor.'

        engine = LocalEngine()
        with tempfile.TemporaryDirectory() as temporary, \
             patch.object(bridge,'pinned_install',return_value='test'), \
             patch.object(bridge.sys,'addaudithook'), \
             patch.dict(bridge.os.environ), \
             patch.object(bridge.urllib.request,'urlopen',return_value=io.BytesIO(b'{"data":[{"id":"/Users/example/josue/local_models/qwen2.5-coder-3b-4bit"}]}')), \
             patch('openjarvis.engine.openai_compat_engines.MLXEngine',return_value=engine), \
             patch('openjarvis.server.cloud_router._load_keys',side_effect=AssertionError('Cloud keys must never be read')) as cloud_keys, \
             patch('openjarvis.server.cloud_router.list_local_models',new_callable=AsyncMock) as discovery:
            app = bridge.build_app(Path(temporary))
            with TestClient(app) as client:
                health = client.get('/josue/health')
                self.assertEqual(health.status_code,200)
                self.assertEqual(health.json()['bridge_revision'],2)
                models = client.get('/v1/models')
                self.assertEqual(models.status_code,200)
                self.assertEqual([m['id'] for m in models.json()['data']],['josue-local'])
                body = dict(messages=[dict(role='system',content='Eres TONY.'),dict(role='user',content='Hola')],
                            max_tokens=12,temperature=0.3,stream=True)
                response = client.post('/v1/chat/completions',json=body)
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(''.join(parse_openai_sse(line.encode() for line in response.text.splitlines())),'Hola, señor.')
                self.assertEqual(engine.calls[-1]['model'],'/Users/example/josue/local_models/qwen2.5-coder-3b-4bit')
                plain = client.post('/v1/chat/completions',json={**body,'stream':False})
                self.assertEqual(plain.status_code,200,plain.text)
                self.assertEqual(plain.json()['model'],'josue-local')
                self.assertEqual(plain.json()['choices'][0]['message']['content'],'Respuesta local.')
                legacy = client.post('/v1/chat/completions',json={**body,'model':'/Users/example/josue/local_models/qwen2.5-coder-3b-4bit'})
                self.assertEqual(''.join(parse_openai_sse(line.encode() for line in legacy.text.splitlines())),'Hola, señor.')
                self.assertEqual(client.post('/v1/chat/completions',json={**body,'model':'remote-model'}).status_code,403)
                self.assertEqual(client.post('/v1/chat/completions',json={**body,'tools':[]}).status_code,403)
                self.assertEqual(client.get('/connectors').status_code,403)
                cloud_keys.assert_not_called()
                discovery.assert_not_awaited()


if __name__ == '__main__': unittest.main()
