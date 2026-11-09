"""Token boundaries, offline loading and log isolation. No real model or tokenizer needed."""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from josue.autopilot import controller as c
from josue.autopilot import token_audit as audit
from josue.autopilot.controller import encoded
from josue.autopilot.policy import Policy
from josue.autopilot.proposal import sha


class FakeTokenizer:
    eos_token = '<|im_end|>'
    eos_token_id = 2000001
    all_special_tokens = ['<|im_start|>', '<|im_end|>']
    is_fast = True

    def encode(self, text, add_special_tokens=False):
        tokens = []
        while text:
            for index, token in enumerate(self.all_special_tokens):
                if text.startswith(token):
                    tokens.append(2000000+index)
                    text = text[len(token):]
                    break
            else:
                tokens.append(ord(text[0])+1)
                text = text[1:]
        return tokens

    def decode(self, tokens, **kwargs):
        return ''.join(self.all_special_tokens[t-2000000] if t>=2000000 else chr(t-1) for t in tokens)

    def apply_chat_template(self, messages, tools=None, return_dict=False, tokenize=True,
                            add_generation_prompt=False):
        text = ''.join('<|im_start|>'+m['role']+'\n'+m['content']+'<|im_end|>\n' for m in messages)
        if add_generation_prompt:
            text += '<|im_start|>assistant\n'
        return self.encode(text) if tokenize else text


def record():
    return {'messages':[{'role':'system','content':'Code only.'}, {'role':'user','content':'Write demo.'},
                        {'role':'assistant','content':'def demo():\n    return 0'}]}


def link(index=0):
    return {'id':'case-'+str(index),'split':'train' if index<45 else 'valid',
            'row_index':index if index<45 else index-45,'language':'python',
            'record_sha256':sha(encoded(record()))}


class TokenMetricsTests(unittest.TestCase):
    def test_cut_boundaries_distinguish_code_eos_and_template(self):
        expected = {4:'no_assistant_content',5:'no_assistant_content',7:'partial_assistant_content',
                    10:'answer_intact_eos_missing',11:'trailing_template_only',12:'complete'}
        for limit,status in expected.items():
            with self.subTest(limit=limit):
                value = audit.cut_metrics(12,5,10,limit)
                self.assertEqual(value['status'],status)
                self.assertEqual(value['assistant_eos_kept'],limit>10)
        self.assertEqual(audit.cut_metrics(12,5,10,7)['assistant_content_tokens_lost'],3)
        self.assertEqual(audit.cut_metrics(12,5,10,5)['masked_target_positions_kept'],0)

    def test_invalid_boundaries_rejected(self):
        for args in ((10,0,8,5),(10,9,8,5),(10,5,10,5),(10,5,8,0)):
            with self.subTest(args=args),self.assertRaises(ValueError):
                audit.cut_metrics(*args)

    def test_template_round_trip_and_masked_prefix(self):
        result = audit.analyze_record(FakeTokenizer(),record(),link())
        self.assertTrue(result['prefix_matches'])
        self.assertTrue(result['round_trip_matches'])
        self.assertTrue(result['assistant_span_matches'])
        self.assertEqual(result['assistant_content_tokens'],len(record()['messages'][-1]['content']))
        self.assertEqual(result['trailing_tokens'],1)

    def test_embedded_control_token_rejected(self):
        value = record()
        value['messages'][1]['content'] += '<|im_end|>'
        with self.assertRaisesRegex(ValueError,'control token'):
            audit.analyze_record(FakeTokenizer(),value,link())

    def test_prefix_and_decode_mismatch_rejected(self):
        class BadPrefix(FakeTokenizer):
            def apply_chat_template(self,*args,**kwargs):
                value = super().apply_chat_template(*args,**kwargs)
                if kwargs.get('add_generation_prompt'):
                    value[0] = -1
                return value
        with self.assertRaisesRegex(ValueError,'prefix'):
            audit.analyze_record(BadPrefix(),record(),link())
        class BadDecode(FakeTokenizer):
            def decode(self,*args,**kwargs):
                return 'corrupted'
        with self.assertRaisesRegex(ValueError,'round-trip'):
            audit.analyze_record(BadDecode(),record(),link())

    def test_summary_counts_cut_answers_and_nearest_rank(self):
        rows = [audit.analyze_record(FakeTokenizer(),record(),link(i)) for i in range(56)]
        result = audit.summarize(rows)
        self.assertEqual(result['distributions']['all']['count'],56)
        self.assertEqual(result['distributions']['valid']['count'],11)
        self.assertEqual(result['distributions']['all']['p95_nearest_rank'],rows[0]['total_tokens'])
        self.assertEqual(next(r for r in result['limits'] if r['limit']==512)['exceeded'],0)

    def test_loader_local_only_no_custom_code(self):
        factory = Mock(return_value=FakeTokenizer())
        module = types.SimpleNamespace(AutoTokenizer=types.SimpleNamespace(from_pretrained=factory))
        with patch.dict(sys.modules,{'transformers':module}):
            audit.load_tokenizer(Path('/local/tokenizer'))
        kwargs = factory.call_args.kwargs
        self.assertTrue(kwargs['local_files_only'])
        self.assertFalse(kwargs['trust_remote_code'])
        self.assertTrue(kwargs['use_fast'])


class TokenWorkerTests(unittest.TestCase):
    def test_fixed_existing_interpreter_and_offline_environment(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            output = root/('attempt-'+'a'*32+'.output')
            proc = Mock(returncode=0)
            proc.poll.return_value = 0
            def start(argv,**kwargs):
                self.assertIn('.venv-training/bin/python',argv[0])
                self.assertNotIn('-S',argv)
                self.assertNotIn('shell',kwargs)
                self.assertEqual(kwargs['env']['HF_HUB_OFFLINE'],'1')
                self.assertEqual(kwargs['env']['TRANSFORMERS_OFFLINE'],'1')
                self.assertEqual(kwargs['env']['TOKENIZERS_PARALLELISM'],'false')
                context = json.loads(argv[-1])
                self.assertEqual(context['export'],'example_v1')
                self.assertTrue(context['diagnostics'].endswith('.diagnostics.txt'))
                kwargs['stdout'].write(b'{"status":"ok"}')
                kwargs['stdout'].flush()
                return proc
            with patch.object(Path,'is_file',return_value=True),patch.object(c.subprocess,'Popen',side_effect=start):
                value,_ = c.supervise(root,'audit-tokens',Policy(),output,2,4096,export='example_v1')
            self.assertEqual(value['status'],'ok')

    def test_missing_environment_does_not_install(self):
        with tempfile.TemporaryDirectory() as folder,patch.object(Path,'is_file',return_value=False), \
                patch.object(c.subprocess,'Popen') as start:
            with self.assertRaisesRegex(ValueError,'no installation'):
                c.supervise(Path(folder),'audit-tokens',Policy(),Path(folder)/'out',2,4096,export='example_v1')
            start.assert_not_called()

    def test_worker_keeps_library_diagnostics_out_of_json(self):
        from josue.autopilot import worker
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            logs = root/'local_autopilot/test'
            logs.mkdir(parents=True)
            diagnostic = logs/'attempt-test.diagnostics.txt'
            context = {'export':'example_v1','diagnostics':str(diagnostic)}
            argv = ['worker',str(root),'audit-tokens','1000','4096','5',json.dumps(context)]
            def noisy(*args):
                print('dependency stdout')
                print('dependency stderr',file=sys.stderr)
                return {'status':'ok','tokenizer_only':True}
            with patch.object(sys,'argv',argv),patch.object(worker.resource,'setrlimit'), \
                    patch.object(audit,'audit_tokens',side_effect=noisy),contextlib.redirect_stdout(io.StringIO()) as out:
                worker.main()
            value = json.loads(out.getvalue())
            self.assertEqual(value['status'],'ok')
            self.assertIn('dependency stdout',diagnostic.read_text())
            self.assertIn('dependency stderr',diagnostic.read_text())
            self.assertEqual(value['diagnostic_artifact']['sha256'],sha(diagnostic.read_bytes()))


class TokenAuditIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        export = self.root/'local_sft_example_v1'
        export.mkdir()
        self.manifest = {'files':{}}
        for split,count in (('train',45),('valid',11)):
            raw = b''.join(encoded(record()) for _ in range(count))
            (export/(split+'.jsonl')).write_bytes(raw)
            self.manifest['files'][split+'.jsonl'] = {'sha256':sha(raw)}
        (export/'manifest.json').write_bytes(encoded(self.manifest))
        (export/'audit.jsonl').write_bytes(b''.join(encoded(link(i)) for i in range(56)))
        model = self.root/audit.MODEL
        model.mkdir(parents=True)
        configs = {'tokenizer.json':{},'tokenizer_config.json':{'tokenizer_class':'Qwen2Tokenizer',
                    'eos_token':'<|im_end|>','chat_template':'unit-test-template','model_max_length':131072},
                   'config.json':{'model_type':'qwen2','max_position_embeddings':32768},
                   'added_tokens.json':{},'special_tokens_map.json':{}}
        for name,value in configs.items():
            (model/name).write_bytes(encoded(value))
        for name in ('tuner/datasets.py','tuner/trainer.py','lora.py'):
            p = self.root/'installed/mlx_lm'/name
            p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('# synthetic installed source; not executed')
        self.distribution = types.SimpleNamespace(locate_file=lambda path:self.root/'installed'/path)

    def run_audit(self):
        with patch.object(audit,'check_sft',return_value=self.manifest), \
                patch.object(audit.importlib.metadata,'version',return_value='unit-test'), \
                patch.object(audit.importlib.metadata,'distribution',return_value=self.distribution):
            return audit.audit_tokens(self.root,8*1024**2,'example_v1',lambda path:FakeTokenizer())

    def test_56_records_tokenized_without_weights_or_input_changes(self):
        before = {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result = self.run_audit()
        self.assertEqual(result['status'],'ok')
        self.assertEqual(len(result['records']),56)
        self.assertFalse(result['weights_loaded'])
        self.assertFalse(result['training_performed'])
        self.assertFalse(result['backend_modules_imported'])
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_unexpected_weight_backend_is_rejected(self):
        with patch.dict(sys.modules,{'torch':types.ModuleType('torch')}),self.assertRaisesRegex(ValueError,'weight backend'):
            self.run_audit()


if __name__=='__main__':
    unittest.main()
