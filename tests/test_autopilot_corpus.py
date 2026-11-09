"""Candidate corpus admission and complete-verification gates, no Docker/MLX."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import test_autopilot_proposal as proposal_fixtures
from test_autopilot_proposal import RUN, PROPOSAL
from josue.autopilot import controller as controller
from josue.autopilot.corpus import assemble, build, check, prepare_entry, verify_corpus
from josue.autopilot.policy import Policy
from josue.autopilot.proposal import build as build_proposal
from josue.autopilot.sandbox import SandboxError

CORPUS='nullability-corpus-test'
ATTEMPT='attempt-'+'c'*32


class FakeSandbox:
    mode='passed'
    def __init__(self,*args):
        pass
    def preflight(self,images):
        return {'mock':True}
    def run(self,prepared,index):
        status = self.mode
        if self.mode=='one_failed':
            status = 'failed' if index==0 else 'passed'
        return {'status':status,'passed':status=='passed','cleanup':{'status':'removed'}}


class CorpusTests(unittest.TestCase):
    def setUp(self):
        # Reuse only the synthetic journal fixture, not its test methods.
        fixture=proposal_fixtures.ProposalTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root=fixture.root
        build_proposal(self.root,RUN,PROPOSAL)
        journal=self.root/'local_autopilot'/('ap-'+'f'*32)
        journal.mkdir()
        self.context=dict(folder=str(journal),attempt=ATTEMPT,ram_mb=256,
                          remaining=30,input_capacity=1024**2,consecutive_errors=2)

    def test_56_sources_preserved_separately_with_six_technical_reviews(self):
        before={p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        folder=build(self.root,PROPOSAL,CORPUS)
        manifest=check(self.root,CORPUS)
        self.assertEqual(manifest['total'],56)
        self.assertEqual(manifest['languages'],dict(python=31,java=14,sql=11))
        self.assertFalse(manifest['training_eligible'])
        entries=[json.loads(x) for x in (folder/'corpus.jsonl').read_text().splitlines()]
        self.assertEqual(sum(e['origin']['kind']=='original_teacher' for e in entries),50)
        self.assertEqual(sum(e['origin']['kind']=='reviewed_proposal' for e in entries),6)
        self.assertTrue(all('prompt' not in e and 'reference_solution' not in e for e in entries))
        self.assertTrue(all(e['training_eligible'] is False for e in entries))
        review=json.loads((folder/'review.json').read_text())
        self.assertEqual(len(review['decisions']),6)
        self.assertFalse(review['human_training_approval'])
        self.assertTrue(all(r['training_authorized'] is False for r in review['decisions']))
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_build_all_56_contracts_without_executing_sources(self):
        raw,_,_=assemble(self.root,PROPOSAL,CORPUS)
        for entry in map(json.loads,raw.splitlines()):
            with self.subTest(case=entry['id']):
                prepared=prepare_entry(entry)
                self.assertEqual(prepared['language'],entry['example']['language'])
                self.assertTrue(prepared['files'])
                self.assertNotIn(entry['example']['reference_solution'],prepared['command'])
                self.assertTrue(set(prepared['files']) <= {'Candidate.py','Candidate.java','fixture.json','check.py'})

    def test_no_overwrite_or_symlink_output(self):
        folder=build(self.root,PROPOSAL,CORPUS)
        before={p:p.read_bytes() for p in folder.iterdir()}
        with self.assertRaisesRegex(ValueError,'never overwrite'):
            build(self.root,PROPOSAL,CORPUS)
        self.assertEqual(before,{p:p.read_bytes() for p in folder.iterdir()})
        alias=folder.parent/'alias'
        alias.symlink_to(folder)
        with self.assertRaises(ValueError):
            check(self.root,'alias')
        with self.assertRaises(ValueError):
            build(self.root,PROPOSAL,'../escape')

    def test_tampered_snapshot_and_review_rejected(self):
        folder=build(self.root,PROPOSAL,CORPUS)
        original=(folder/'corpus.jsonl').read_bytes()
        (folder/'corpus.jsonl').write_bytes(original+b'\n')
        with self.assertRaisesRegex(ValueError,'differs'):
            check(self.root,CORPUS)
        (folder/'corpus.jsonl').write_bytes(original)
        (folder/'review.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'differs'):
            check(self.root,CORPUS)

    def test_mock_complete_56_passes_and_progress_preserved(self):
        build(self.root,PROPOSAL,CORPUS)
        result=verify_corpus(self.root,8*1024**2,CORPUS,self.context,FakeSandbox)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['corpus_summary'],dict(total=56,passed=56,failed=0,unverified=0,complete=True))
        progress=self.root/result['progress_artifact']['path']
        self.assertEqual(len(progress.read_text().splitlines()),56)
        self.assertFalse(result['training_eligible'])
        self.assertNotIn('comparisons',result)

    def test_one_failed_reference_prevents_admission(self):
        build(self.root,PROPOSAL,CORPUS)
        with patch.object(FakeSandbox,'mode','one_failed'):
            result=verify_corpus(self.root,8*1024**2,CORPUS,self.context,FakeSandbox)
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['corpus_summary']['passed'],55)
        self.assertTrue(result['errors'])

    def test_timeout_and_cleanup_failure_never_mark_complete(self):
        build(self.root,PROPOSAL,CORPUS)
        for index,mode in enumerate(('timeout','cleanup_failed')):
            context={**self.context,'attempt':'attempt-'+str(index)*32}
            with self.subTest(mode=mode), patch.object(FakeSandbox,'mode',mode):
                result=verify_corpus(self.root,8*1024**2,CORPUS,context,FakeSandbox)
            self.assertEqual(result['status'],'failed')
            self.assertFalse(result['corpus_summary']['complete'])
            self.assertEqual(result['corpus_summary']['passed'],0)
            if mode=='cleanup_failed':
                self.assertTrue(result['cleanup_failed'])
            self.assertTrue((self.root/result['progress_artifact']['path']).is_file())

    def test_preflight_block_no_references_executed(self):
        build(self.root,PROPOSAL,CORPUS)
        with patch.object(FakeSandbox,'preflight',side_effect=SandboxError('blocked','socket denied')), \
                patch.object(FakeSandbox,'run') as runner:
            result=verify_corpus(self.root,8*1024**2,CORPUS,self.context,FakeSandbox)
        self.assertEqual(result['status'],'blocked')
        self.assertFalse(result['checks'])
        runner.assert_not_called()

    def test_candidate_corpus_legacy_reader_rejection_and_small_budget(self):
        from test_autopilot_proposal import load_script
        folder=build(self.root,PROPOSAL,CORPUS)
        with self.assertRaises(ValueError):
            load_script('combine_teachers').combine([folder/'corpus.jsonl'])
        with self.assertRaises((ValueError,OSError)):
            check(self.root,CORPUS,input_budget=32)

    def test_full_corpus_requires_id_and_shares_pending_cleanup_block(self):
        with self.assertRaisesRegex(ValueError,'--corpus'):
            controller.run(self.root,'verify-corpus',Policy())
        folder=self.root/'local_autopilot'/RUN
        controller.exclusive(folder/(ATTEMPT+'.container-intent.json'),{'attempt':ATTEMPT})
        with self.assertRaisesRegex(ValueError,'resume original run'):
            controller.run(self.root,'verify-corpus',Policy(),corpus=CORPUS)

    def test_interrupt_retains_completed_progress(self):
        build(self.root,PROPOSAL,CORPUS)
        original=FakeSandbox.run
        def interrupt(instance,prepared,index):
            if index==2:
                raise KeyboardInterrupt()
            return original(instance,prepared,index)
        with patch.object(FakeSandbox,'run',interrupt), self.assertRaises(KeyboardInterrupt):
            verify_corpus(self.root,8*1024**2,CORPUS,self.context,FakeSandbox)
        progress=Path(self.context['folder'])/(ATTEMPT+'.corpus-progress.jsonl')
        self.assertEqual(len(progress.read_text().splitlines()),2)


if __name__=='__main__':
    unittest.main()
