"""Functional evaluation orchestration; no Docker, MLX or candidate host execution."""
import copy
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

from josue.autopilot import functional_compare as f
from josue.autopilot.controller import encoded, exclusive
from josue.autopilot.proposal import sha
from josue.autopilot.sandbox import SandboxError


class FakeSandbox:
    outcomes = None

    def __init__(self,*args):
        pass

    def preflight(self,images):
        return {'mock':True}

    def run(self,prepared,index):
        return self.outcomes[index] if self.outcomes else dict(status='passed',passed=True,cleanup={'status':'removed'})

    def cleanup(self):
        return {'status':'absent'}


class FunctionalComparisonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.expected = [('case-'+str(i), {'messages':[dict(role='system',content='Return code'),
                            dict(role='user',content='Task '+str(i)),dict(role='assistant',content='SECRET solution')]})
                         for i in range(11)]
        self.prompts = f.prompt_only(self.expected)
        self.folder = self.root/f.FOLDER
        (self.root/Path(f.PROMPTS).parent).mkdir(parents=True)
        (self.root/f.PROMPTS).write_bytes(b''.join(encoded(row) for row in self.prompts))
        self.entries = [dict(id=i,example=dict(language='python')) for i,_ in self.expected]
        self.checks = [dict(id=i,variant=v,response_sha256='hash',
                           verification=dict(status='passed',passed=True,cleanup={'status':'removed'}))
                       for i,_ in self.expected for v in ('base','lora')]

    def saved(self):
        self.folder.mkdir(parents=True)
        for variant in ('base','lora'):
            rows = [dict(id=p['id'],variant=variant,messages_sha256=p['messages_sha256'],
                         prompt_tokens_sha256='tokens'+p['id'],response='pass',response_sha256=sha(b'pass'),
                         generation_tokens=1,finish_reason='stop') for p in self.prompts]
            (self.folder/(variant+'.jsonl')).write_bytes(b''.join(encoded(r) for r in rows))

    def verify(self,sandbox=FakeSandbox):
        with patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'candidate_bundle',return_value={}):
            return f.verify_candidates(self.root,self.folder,'attempt-'+'1'*32,60,sandbox)

    def test_prompt_projection_never_contains_assistant_solution(self):
        self.assertNotIn('SECRET',json.dumps(self.prompts))
        self.assertTrue(all([m['role'] for m in r['messages']] == ['system','user'] for r in f.read_prompts(self.root)))

    def test_prompt_reader_rejects_reference_or_unknown_fields(self):
        for key,value in (('reference_solution','hidden'),('messages',[dict(role='assistant',content='hidden')])):
            rows = copy.deepcopy(self.prompts)
            rows[0][key] = value
            (self.root/f.PROMPTS).write_bytes(b''.join(encoded(r) for r in rows))
            with self.assertRaises(ValueError):
                f.read_prompts(self.root)

    def test_summary_counts_wins_regressions_and_ties(self):
        self.checks[0]['verification'] = dict(status='failed',passed=False,cleanup={'status':'removed'})
        self.checks[3]['verification'] = dict(status='failed',passed=False,cleanup={'status':'removed'})
        result = f.summarize(self.checks,[i for i,_ in self.expected])
        self.assertEqual(result['base_passed'],10)
        self.assertEqual(result['lora_passed'],10)
        self.assertEqual(result['improvements'],['case-0'])
        self.assertEqual(result['regressions'],['case-1'])
        self.assertEqual(result['net_gain'],0)
        self.assertFalse(result['adapter_promoted'])

    def test_infrastructure_failure_is_never_counted_as_regression(self):
        self.checks[1]['verification'] = dict(status='timeout',passed=False)
        with self.assertRaisesRegex(ValueError,'Infrastructure'):
            f.summarize(self.checks,[i for i,_ in self.expected])

    def test_missing_ordered_checks_and_cleanup_are_rejected(self):
        for checks in (self.checks[:-1],list(reversed(self.checks))):
            with self.assertRaises(ValueError):
                f.summarize(checks,[i for i,_ in self.expected])
        self.checks[0]['verification'].pop('cleanup')
        with self.assertRaisesRegex(ValueError,'Cleanup'):
            f.summarize(self.checks,[i for i,_ in self.expected])

    def test_generated_response_tampering_detected(self):
        self.saved()
        rows,_ = f.generated_rows(self.root,self.folder,'base')
        rows[0]['response'] = 'changed'
        (self.folder/'base.jsonl').write_bytes(b''.join(encoded(r) for r in rows))
        with self.assertRaisesRegex(ValueError,'hash'):
            f.generated_rows(self.root,self.folder,'base')

    def test_all_22_candidates_verified_with_mock_sandbox(self):
        self.saved()
        result = self.verify()
        self.assertEqual(result['status'],'ok')
        self.assertEqual(len(result['checks']),22)
        self.assertEqual(result['comparison']['base_passed'],11)
        self.assertEqual(len((self.folder/'checks.jsonl').read_text().splitlines()),22)

    def test_extraction_failure_counts_as_candidate_failure(self):
        self.saved()
        with patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'candidate_bundle',side_effect=ValueError('missing method')):
            result = f.verify_candidates(self.root,self.folder,'attempt-'+'1'*32,60,FakeSandbox)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['comparison']['base_passed'],0)
        self.assertEqual(result['comparison']['lora_passed'],0)

    def test_stop_after_two_infrastructure_errors_or_cleanup_failure(self):
        for status,expected in (('timeout',2),('cleanup_failed',1)):
            with self.subTest(status=status):
                if not self.folder.exists():
                    self.saved()
                else:
                    (self.folder/'checks.jsonl').unlink()
                outcomes = [dict(status=status,passed=False)]*22
                with patch.object(FakeSandbox,'outcomes',outcomes):
                    result = self.verify()
                self.assertEqual(result['status'],'failed')
                self.assertEqual(len(result['checks']),expected)

    def test_candidate_text_not_executed_on_host_and_source_not_mutated(self):
        repo = Path(f.__file__).resolve().parents[3]
        entries = [json.loads(line) for line in (repo/'experiments/corpora/nullability-corpus-v1/corpus.jsonl').read_bytes().splitlines()]
        entry = next(e for e in entries if e['id']=='python-div-03')
        original = copy.deepcopy(entry)
        marker = self.root/'MUST_NOT_EXIST'
        malicious = "from pathlib import Path\nPath("+repr(str(marker))+").write_text('executed')"
        prepared = f.candidate_bundle(entry,'```python\n'+malicious+'\n```')
        self.assertIn(malicious,prepared['files']['Candidate.py'])
        self.assertFalse(marker.exists())
        self.assertEqual(entry,original)

    def test_reference_bundle_compatibility_for_all_real_validation_contracts(self):
        repo = Path(f.__file__).resolve().parents[3]
        for entry in f.validation_entries(repo):
            with self.subTest(case=entry['id']):
                self.assertEqual(f.candidate_bundle(entry,entry['example']['reference_solution']), f.prepare_entry(entry))

    def test_run_docker_block_never_starts_inference(self):
        with patch.object(f,'preflight',return_value={}), patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'DockerSandbox') as sandbox, patch.object(f,'supervise') as run:
            sandbox.return_value.preflight.side_effect = SandboxError('blocked','socket denied')
            result = f.execute(self.root)
        self.assertEqual(result['status'],'blocked')
        run.assert_not_called()
        self.assertTrue((self.folder/'summary.json').exists())

    def test_worker_cancellation_repeats_owned_container_cleanup(self):
        def interrupt(*args):
            start = json.loads((self.folder/'start.json').read_bytes())
            (self.folder/(start['attempt']+'.container-intent.json')).write_text('{}')
            raise KeyboardInterrupt()
        with patch.object(f,'preflight',return_value={}), patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'DockerSandbox',return_value=FakeSandbox()), patch.object(f,'supervise',side_effect=interrupt):
            result = f.execute(self.root)
        self.assertEqual(result['status'],'interrupted')
        self.assertEqual(json.loads((self.folder/'cleanup.json').read_bytes())['status'],'absent')

    def test_no_overwrite_of_failed_experiment(self):
        with patch.object(f,'preflight',return_value={}), patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'DockerSandbox') as sandbox:
            sandbox.return_value.preflight.side_effect = SandboxError('blocked','socket denied')
            f.execute(self.root)
            original = (self.folder/'summary.json').read_bytes()
            with self.assertRaises(FileExistsError):
                f.execute(self.root)
            self.assertEqual((self.folder/'summary.json').read_bytes(),original)

    def test_cleanup_failure_overrides_interruption(self):
        def interrupt(*args):
            start = json.loads((self.folder/'start.json').read_bytes())
            (self.folder/(start['attempt']+'.container-intent.json')).write_text('{}')
            raise KeyboardInterrupt()
        sandbox = FakeSandbox()
        with patch.object(f,'preflight',return_value={}), patch.object(f,'validation_entries',return_value=self.entries), patch.object(f,'DockerSandbox',return_value=sandbox), patch.object(f,'supervise',side_effect=interrupt), patch.object(sandbox,'cleanup',side_effect=SandboxError('cleanup_failed','ownership unknown')):
            self.assertEqual(f.execute(self.root)['status'],'cleanup_failed')

    def test_supervisor_caps_rss_time_storage_and_uses_fixed_argv(self):
        self.folder.mkdir(parents=True)
        for index,(phase,current,now,size) in enumerate((('base',f.RSS+1,1,0),('lora',1,600,0),('verify',1,1,f.STORAGE),('verify',257*f.MIB,1,0))):
            folder = self.folder/str(index)
            folder.mkdir()
            proc = Mock(pid=123)
            proc.poll.return_value = None
            with patch.object(f.subprocess,'Popen',return_value=proc) as popen, patch.object(f,'resident_bytes',return_value=current), patch.object(f.time,'monotonic',return_value=now), patch.object(f,'output_bytes',return_value=size), patch.object(f,'stop') as stop:
                with self.assertRaises(ValueError):
                    f.supervise(self.root,folder,phase,600)
                stop.assert_called_once_with(proc)
                self.assertNotIn('shell',popen.call_args.kwargs)
                self.assertEqual(popen.call_args.kwargs['env']['HF_HUB_OFFLINE'],'1')
                if phase == 'verify':
                    self.assertIn('-S',popen.call_args.args[0])

    def test_emergency_cleanup_preserves_original_results(self):
        self.folder.mkdir(parents=True)
        exclusive(self.folder/'start.json',dict(attempt='attempt-'+'1'*32))
        exclusive(self.folder/'summary.json',dict(status='cleanup_failed'))
        before = (self.folder/'summary.json').read_bytes()
        with patch.object(f,'DockerSandbox',return_value=FakeSandbox()):
            self.assertEqual(f.cleanup_owned(self.root)['status'],'ok')
        self.assertEqual((self.folder/'summary.json').read_bytes(),before)
        self.assertEqual(len(list(self.folder.glob('cleanup-recovery-*.json'))),1)

    def test_mock_generation_receives_only_prompt_messages_and_fixed_configuration(self):
        self.folder.mkdir(parents=True)
        mx = Mock()
        mx.metal.is_available.return_value = True
        mlx = types.ModuleType('mlx'); mlx.core = mx
        tokenizer = Mock()
        tokenizer.apply_chat_template.return_value = [1,2,3]
        load = Mock(return_value=(Mock(),tokenizer))
        sampler = Mock(return_value='greedy')
        response = types.SimpleNamespace(text='pass',generation_tokens=1,finish_reason='stop')
        stream = Mock(side_effect=lambda *args,**kwargs: iter([response]))
        modules = {'mlx':mlx,'mlx.core':mx,
                   'mlx_lm.utils':types.SimpleNamespace(load=load),
                   'mlx_lm.generate':types.SimpleNamespace(stream_generate=stream),
                   'mlx_lm.sample_utils':types.SimpleNamespace(make_sampler=sampler)}
        with patch.dict(f.sys.modules,modules), patch.object(f.sys,'addaudithook'), patch.object(f.loss_compare,'validation_rows',side_effect=AssertionError('reference read')):
            f.generate(self.root,self.folder,'base')
        self.assertEqual(stream.call_count,11)
        self.assertIsNone(load.call_args.kwargs['adapter_path'])
        for call in tokenizer.apply_chat_template.call_args_list:
            self.assertEqual([m['role'] for m in call.args[0]],['system','user'])
            self.assertNotIn('SECRET',json.dumps(call.args[0]))
        for call in stream.call_args_list:
            self.assertEqual(call.kwargs['max_tokens'],512)
            self.assertEqual(call.kwargs['sampler'],'greedy')
            self.assertNotIn('prompt_cache',call.kwargs)
        self.assertEqual(f.generated_rows(self.root,self.folder,'base')[0][0]['response'],'pass')


if __name__ == '__main__':
    unittest.main()
