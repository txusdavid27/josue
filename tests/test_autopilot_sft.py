"""SFT preparation gates using synthetic evidence; never train or invoke Docker."""
import json
import unittest
from dataclasses import asdict
from pathlib import Path

import test_autopilot_proposal as proposal_fixture
from josue.autopilot.controller import encoded
from josue.autopilot.corpus import build as build_corpus, check as check_corpus, prepare_entry
from josue.autopilot.policy import Policy
from josue.autopilot.proposal import build as build_proposal, sha
from josue.autopilot.sft import assemble, build, check, split_entries

PROPOSAL = proposal_fixture.PROPOSAL
CORPUS = 'sft-corpus-test'
RUN = 'ap-'+'e'*32
ATTEMPT = 'attempt-'+'d'*32
EXPORT = 'sft_test_v1'
IMAGES = {'python:3.11-alpine': 'sha256:'+'1'*64,
          'eclipse-temurin:17-jdk': 'sha256:'+'2'*64}


class SFTExportTests(unittest.TestCase):
    def setUp(self):
        fixture = proposal_fixture.ProposalTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.root = fixture.root
        build_proposal(self.root, proposal_fixture.RUN, PROPOSAL)
        self.corpus_folder = build_corpus(self.root, PROPOSAL, CORPUS)
        manifest = check_corpus(self.root, CORPUS)
        corpus_raw = (self.corpus_folder/'corpus.jsonl').read_bytes()
        self.entries = [json.loads(line) for line in corpus_raw.splitlines()]
        self.folder = self.root/'local_autopilot'/RUN
        self.folder.mkdir()
        self.container = 'josue-ap-'+ATTEMPT[8:]
        self.write('run.json', {'id':RUN, 'task':'verify-corpus', 'corpus':CORPUS,
                               'policy':asdict(Policy()), 'implementation_sha256':'e'*64})
        self.write(ATTEMPT+'.jsonl', {'attempt':ATTEMPT, 'state':'started'})
        self.write(ATTEMPT+'.container-intent.json', {'attempt':ATTEMPT, 'container':self.container})
        self.write(ATTEMPT+'.cleanup.json', {'attempt':ATTEMPT, 'cleanup':{
            'status':'absent', 'container':self.container}})
        checks = []
        for index, entry in enumerate(self.entries):
            prepared = prepare_entry(entry)
            inputs = self.folder/(ATTEMPT+'.inputs')/str(index)
            inputs.mkdir(parents=True)
            for name, text in prepared['files'].items():
                (inputs/name).write_text(text)
            checks.append({'id':entry['id'], 'variant':'reference',
                           'candidate_sha256':sha(entry['example']['reference_solution'].encode()),
                           'verification':{'status':'passed', 'passed':True, 'exit_code':0,
                                           'cleanup':{'status':'removed', 'container':self.container},
                                           'image_id':IMAGES[prepared['image']],
                                           'contract_sha256':prepared['contract_sha256'],
                                           'inputs_sha256':{name:sha(text.encode())
                                                           for name,text in prepared['files'].items()}}})
        progress = b''.join(encoded(row) for row in checks)
        (self.folder/(ATTEMPT+'.corpus-progress.jsonl')).write_bytes(progress)
        self.event = {'id':RUN, 'task':'verify-corpus', 'attempt':ATTEMPT, 'status':'ok',
                      'utc':'2026-01-01T00:00:00+00:00',
                      'result':{'status':'ok', 'errors':[], 'corpus_id':CORPUS, 'expected_checks':56,
                                'corpus_summary':dict(total=56,passed=56,failed=0,unverified=0,complete=True),
                                'corpus_manifest_sha256':sha(encoded(manifest)),
                                'evidence_artifact':dict(path=f'experiments/corpora/{CORPUS}/corpus.jsonl',
                                    bytes=len(corpus_raw),rows=56,sha256=sha(corpus_raw)),
                                'progress_artifact':dict(path=f'local_autopilot/{RUN}/{ATTEMPT}.corpus-progress.jsonl',
                                                         sha256=sha(progress)),
                                'preflight':{'endpoint':'unix:///var/run/docker.sock',
                                             'image_ids':IMAGES, 'daemon':{'OSType':'linux','MemoryLimit':True,
                                                 'SwapLimit':True,'PidsLimit':True,'CpuCfsQuota':True}},
                                'checks':checks}}
        self.save_event()

    def write(self,name,value):
        (self.folder/name).write_bytes(encoded(value))

    def save_event(self, update_progress=False):
        if update_progress:
            raw = b''.join(encoded(row) for row in self.event['result']['checks'])
            (self.folder/(ATTEMPT+'.corpus-progress.jsonl')).write_bytes(raw)
            self.event['result']['progress_artifact']['sha256'] = sha(raw)
        self.event['result_sha256'] = sha(encoded(self.event['result']))
        self.write(ATTEMPT+'.event.jsonl',self.event)

    def test_real_format_counts_mapping_and_source_preservation(self):
        before = {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        folder = build(self.root,CORPUS,RUN,EXPORT)
        manifest = check(self.root,EXPORT)
        self.assertEqual(manifest['counts']['train']['count'],45)
        self.assertEqual(manifest['counts']['valid']['count'],11)
        self.assertFalse(manifest['training_performed'])
        self.assertFalse(manifest['training_authorized'])
        self.assertFalse(manifest['model_loaded'])
        self.assertEqual(before,{p:p.read_bytes() for p in before})
        entries = {e['id']:e for e in self.entries}
        audit = [json.loads(line) for line in (folder/'audit.jsonl').read_text().splitlines()]
        self.assertEqual(len(audit),56)
        self.assertEqual(len({r['id'] for r in audit}),56)
        records = {split:[json.loads(line) for line in (folder/(split+'.jsonl')).read_text().splitlines()]
                   for split in ('train','valid')}
        for row in audit:
            record = records[row['split']][row['row_index']]
            source = entries[row['id']]['example']
            self.assertEqual(set(record),{'messages'})
            self.assertEqual([m['role'] for m in record['messages']],['system','user','assistant'])
            self.assertEqual(record['messages'][1]['content'],source['prompt'])
            self.assertEqual(record['messages'][2]['content'],source['reference_solution'])
            self.assertEqual(row['record_sha256'],sha(encoded(record)))

    def test_split_reproducible_order_independent_and_stratified(self):
        train,valid = split_entries(self.entries,42)
        reordered = split_entries(list(reversed(self.entries)),42)
        self.assertEqual((train,valid),reordered)
        self.assertNotEqual([e['id'] for e in train],[e['id'] for e in split_entries(self.entries,43)[0]])
        self.assertEqual(len(train),45)
        self.assertEqual(len(valid),11)
        self.assertFalse({e['id'] for e in train} & {e['id'] for e in valid})
        self.assertEqual({e['example']['language'] for e in valid},{'python','java','sql'})
        self.assertEqual(sum(e['origin']['kind']=='reviewed_proposal' for e in train),4)
        self.assertEqual(sum(e['origin']['kind']=='reviewed_proposal' for e in valid),2)

    def test_invalid_seeds_rejected(self):
        for seed in (True,-1,2**32,1.0,'42'):
            with self.subTest(seed=seed),self.assertRaises(ValueError):
                split_entries(self.entries,seed)

    def test_duplicate_prompts_or_references_rejected_before_split(self):
        for field in ('prompt','reference_solution'):
            rows = json.loads(json.dumps(self.entries))
            rows[1]['example'][field] = rows[0]['example'][field].upper().replace(' ','  ')
            with self.subTest(field=field),self.assertRaises(ValueError):
                split_entries(rows,42)

    def test_no_overwrite_and_modified_export_rejected(self):
        folder = build(self.root,CORPUS,RUN,EXPORT)
        before = {p:p.read_bytes() for p in folder.iterdir()}
        with self.assertRaisesRegex(ValueError,'never overwrite'):
            build(self.root,CORPUS,RUN,EXPORT)
        self.assertEqual(before,{p:p.read_bytes() for p in folder.iterdir()})
        (folder/'train.jsonl').write_bytes(before[folder/'train.jsonl']+b'\n')
        with self.assertRaisesRegex(ValueError,'differs'):
            check(self.root,EXPORT)

    def test_incomplete_or_failed_corpus_never_exports(self):
        self.event['result']['checks'][0]['verification'].update(status='failed',passed=False,exit_code=1)
        self.save_event(update_progress=True)
        with self.assertRaisesRegex(ValueError,'Reference not verified'):
            build(self.root,CORPUS,RUN,EXPORT)
        self.assertFalse((self.root/('local_sft_'+EXPORT)).exists())

    def test_missing_final_cleanup_rejected(self):
        (self.folder/(ATTEMPT+'.cleanup.json')).unlink()
        with self.assertRaises(OSError):
            assemble(self.root,CORPUS,RUN,EXPORT)

    def test_modified_progress_and_retained_input_rejected(self):
        path = self.folder/(ATTEMPT+'.corpus-progress.jsonl')
        original = path.read_bytes()
        path.write_bytes(original+b'\n')
        with self.assertRaisesRegex(ValueError,'progress changed'):
            assemble(self.root,CORPUS,RUN,EXPORT)
        path.write_bytes(original)
        payload = next((self.folder/(ATTEMPT+'.inputs')/'0').iterdir())
        payload.write_text('tampered')
        with self.assertRaisesRegex(ValueError,'Retained verification input'):
            assemble(self.root,CORPUS,RUN,EXPORT)

    def test_holdout_changes_prevent_export(self):
        path = self.root/'experiments/distillation/benchmark_holdout_v2.jsonl'
        path.write_bytes(path.read_bytes()+b'\n')
        with self.assertRaises(ValueError):
            build(self.root,CORPUS,RUN,EXPORT)
        self.assertFalse((self.root/('local_sft_'+EXPORT)).exists())

    def test_wrong_run_binding_and_additional_unfinished_attempt_rejected(self):
        config = json.loads((self.folder/'run.json').read_text())
        config['corpus'] = 'different-corpus'
        self.write('run.json',config)
        with self.assertRaisesRegex(ValueError,'selected corpus'):
            assemble(self.root,CORPUS,RUN,EXPORT)
        config['corpus'] = CORPUS
        self.write('run.json',config)
        self.write('attempt-'+'f'*32+'.jsonl',{'state':'started'})
        with self.assertRaisesRegex(ValueError,'unfinished'):
            assemble(self.root,CORPUS,RUN,EXPORT)

    def test_export_path_traversal_symlink_and_incomplete_export_rejected(self):
        with self.assertRaises(ValueError):
            build(self.root,CORPUS,RUN,'../escape')
        (self.root/('local_sft_'+EXPORT)).symlink_to(self.corpus_folder)
        with self.assertRaises(ValueError):
            build(self.root,CORPUS,RUN,EXPORT)
        (self.root/('local_sft_'+EXPORT)).unlink()
        folder = self.root/('local_sft_'+EXPORT)
        folder.mkdir()
        (folder/'train.jsonl').write_text('partial')
        with self.assertRaises(OSError):
            check(self.root,EXPORT)

    def test_normalized_train_valid_prompt_and_answer_sets_disjoint(self):
        from josue.autopilot.development import normalize
        files = assemble(self.root,CORPUS,RUN,EXPORT)
        records = {split:[json.loads(line) for line in files[split+'.jsonl'].splitlines()]
                   for split in ('train','valid')}
        for index in (1,2):
            train = {normalize(r['messages'][index]['content']) for r in records['train']}
            valid = {normalize(r['messages'][index]['content']) for r in records['valid']}
            self.assertFalse(train & valid)


if __name__=='__main__':
    unittest.main()
