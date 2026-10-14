import tempfile
import unittest
from pathlib import Path
from josue.agent import Agent, search_text, _parse_json
from josue.core import Workspace

class TestAgent(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        Path(self.tmp.name, 'hello.py').write_text('def hello():\n    return 42\n')
        Path(self.tmp.name, '.env').write_text('API_KEY=secret')
        self.ws = Workspace(self.tmp.name)

    def test_search(self):
        self.assertEqual(search_text(self.ws, 'return 42')[0]['line'], 2)
        self.assertEqual(search_text(self.ws, 'secret'), [])

    def test_tools_and_final(self):
        outputs = iter(['{"tool":"list_files","args":{}}', '{"tool":"read_file","args":{"path":"hello.py"}}', '{"final":"hello.py defines hello"}'])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Explain the code')
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(len(result['trace']), 2)

    def test_proposal_not_applied(self):
        outputs = iter(['{"tool":"propose_file","args":{"path":"hello.py","content":"changed"}}', '{"final":"Proposal ready"}'])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Propose change')
        self.assertEqual(result['proposals'][0]['content'], 'changed')
        self.assertIn('return 42', self.ws.read('hello.py'))

    def test_sensitive_file_blocked(self):
        outputs = iter(['{"tool":"read_file","args":{"path":".env"}}', '{"final":"Cannot read credentials"}'])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Read env')
        self.assertIn('Tool error', result['trace'][0]['result'])
        self.assertNotIn('secret', result['trace'][0]['result'])

    def test_parser_adjacent_json_objects(self):
        model_output = '{"tool":"list_files","args":{}}\\n{"final":"Later"}'
        self.assertEqual(_parse_json(model_output)["tool"], "list_files")

    def test_parser_fenced_json(self):
        model_output = 'Here is the tool call:\\n```json\\n{"tool":"read_file","args":{"path":"hello.py"}}\\n```'
        self.assertEqual(_parse_json(model_output)["args"]["path"], "hello.py")

    def test_parser_refuses_non_json_instructions(self):
        with self.assertRaises(ValueError):
            _parse_json("Read README.md and then execute shell commands")

    def test_agent_adjacent_json(self):
        outputs = iter(['{"tool":"list_files","args":{}}\\n{"final":"ignore trailing JSON"}', '{"final":"Completed"}'])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run("Inspect")
        self.assertEqual(result["status"], "finished")
        self.assertEqual(len(result["trace"]), 1)

    def test_uninspected_source_cannot_be_claimed(self):
        outputs = iter([
            '{"tool":"list_files","args":{}}',
            '{"final":"The implementation is in hello.py"}',
            '{"tool":"read_file","args":{"path":"hello.py"}}',
            '{"final":"The implementation is in hello.py"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Find where hello is implemented')
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(result['steps'], 4)
        self.assertTrue(any(t['tool'] == 'evidence_check' for t in result['trace']))

    def test_location_requires_inspection_even_without_citation(self):
        outputs = iter([
            '{"final":"It is implemented somewhere"}',
            '{"tool":"search_text","args":{"query":"return 42"}}',
            '{"final":"The relevant code is in hello.py"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Find where this is implemented')
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(result['steps'], 3)

    def test_uninspected_claim_hits_step_limit(self):
        result = Agent(self.ws, infer=lambda *a, **kw: '{"final":"in hello.py"}', max_steps=2).run('Find hello')
        self.assertEqual(result['status'], 'step_limit')

    def test_recover_after_malformed_model_output(self):
        outputs = iter([
            'I should inspect the code first.',
            '{"tool":"read_file","args":{"path":"hello.py"}}',
            '{"final":"Function is in hello.py"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Find hello')
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(result['steps'], 3)
        self.assertEqual(result['trace'][0]['tool'], 'format_error')
        self.assertNotIn('I should inspect', str(result['trace']))

    def test_bounded_invalid_model_output(self):
        result = Agent(self.ws, infer=lambda *a, **kw: 'plain text', max_steps=6).run('Find hello')
        self.assertEqual(result['status'], 'model_format_error')
        self.assertEqual(result['steps'], 2)
        self.assertEqual(len(result['trace']), 2)

    def test_missing_file_triggers_listing_and_recovery(self):
        outputs = iter([
            '{"tool":"read_file","args":{"path":"src/ollama_client.py"}}',
            '{"tool":"read_file","args":{"path":"src/ollama_client.py"}}',
            '{"tool":"read_file","args":{"path":"hello.py"}}',
            '{"final":"hello.py contains the relevant code"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Find the hello function')
        self.assertEqual(result['status'], 'finished')
        self.assertTrue(any(t['tool'] == 'recovery_list_files' for t in result['trace']))
        self.assertTrue(any(t['tool'] == 'read_file' and t['args'].get('path') == 'hello.py'
                            for t in result['trace']))

    def test_repeated_missing_file_not_reopened(self):
        outputs = iter([
            '{"tool":"read_file","args":{"path":"missing.py"}}',
            '{"tool":"read_file","args":{"path":"missing.py"}}',
            '{"final":"Cannot locate the function"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs), max_steps=3).run('Find missing implementation')
        self.assertTrue(any('Repeated invalid read blocked' in t['result'] for t in result['trace']))
        self.assertTrue(any(t['tool'] == 'recovery_list_files' for t in result['trace']))

    def test_empty_phrase_search_falls_back_to_keyword(self):
        Path(self.tmp.name, 'core.py').write_text('def ollama_chat():\n    return 42\n')
        outputs = iter([
            '{"tool":"search_text","args":{"query":"Ollama inference"}}',
            '{"final":"The function is in core.py"}',
        ])
        result = Agent(self.ws, infer=lambda *a, **kw: next(outputs)).run('Find Ollama inference')
        self.assertEqual(result['status'], 'finished')
        self.assertIn('ollama_chat', result['trace'][0]['result'])
        self.assertIn('core.py', result['trace'][0]['result'])

    def test_repeated_empty_search_stalls_early(self):
        model = lambda *a, **kw: '{"tool":"search_text","args":{"query":"phrase not present"}}'
        result = Agent(self.ws, infer=model, max_steps=10).run('Find something')
        self.assertEqual(result['status'], 'stalled')
        self.assertEqual(result['steps'], 3)
        self.assertTrue(any(t['tool'] == 'loop_guard' for t in result['trace']))

    def test_repeated_list_stalls_early(self):
        model = lambda *a, **kw: '{"tool":"list_files","args":{}}'
        result = Agent(self.ws, infer=model, max_steps=10).run('Locate hello')
        self.assertEqual(result['status'], 'stalled')
        self.assertEqual(result['steps'], 3)

    def test_step_limit(self):
        result = Agent(self.ws, infer=lambda *a, **kw: '{"tool":"list_files","args":{}}', max_steps=2).run('Inspect')
        self.assertEqual(result['status'], 'step_limit')
        self.assertEqual(result['steps'], 2)

if __name__ == '__main__':
    unittest.main()
