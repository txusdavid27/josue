"""Review-only export and rejection guards using synthetic local evidence."""
import importlib.util
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

from josue.autopilot.controller import encoded
from josue.autopilot.development import DATASET, MUTANTS, load_cases, prepare_bundle
from josue.autopilot.policy import Policy
from josue.autopilot.proposal import assemble, build, check, sha
from josue.autopilot.tasks import TEACHERS, BENCHMARKS

ROOT = Path(__file__).resolve().parents[1]
RUN = 'ap-' + 'a'*32
ATTEMPT = 'attempt-' + 'b'*32
IMAGE = 'sha256:' + 'c'*64
PROPOSAL = 'nullability-teacher-test'


def load_script(name):
    path = ROOT/'experiments/distillation'/(name+'.py')
    spec = importlib.util.spec_from_file_location('proposal_test_'+name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ProposalTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for path in [DATASET, *('experiments/distillation/'+n+'.jsonl' for n in TEACHERS+BENCHMARKS)]:
            target = self.root/path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT/path).read_bytes())
        self.folder = self.root/'local_autopilot'/RUN
        self.folder.mkdir(parents=True)
        self.container = 'josue-ap-' + ATTEMPT[8:]
        rows, manifest, exclusions = load_cases(self.root, 4*1024**2)
        self.rows = rows
        self.store_json('run.json', {'id':RUN, 'task':'verify-dev', 'policy':asdict(Policy()),
                                     'implementation_sha256':'d'*64})
        self.store_json(ATTEMPT+'.jsonl', {'attempt':ATTEMPT, 'state':'started'})
        self.store_json(ATTEMPT+'.container-intent.json', {'attempt':ATTEMPT,'container':self.container})
        self.store_json(ATTEMPT+'.cleanup.json', {'attempt':ATTEMPT,'cleanup':{
            'status':'absent', 'container':self.container}})
        checks = []
        for row in rows:
            versions = [('reference',row['reference_solution'],True)]
            versions += [(key,source,False) for key,source in MUTANTS[row['id']].items()]
            for variant,source,expected in versions:
                prepared = prepare_bundle(row,source)
                target = self.folder/(ATTEMPT+'.inputs')/str(len(checks))
                target.mkdir(parents=True)
                for name,text in prepared['files'].items():
                    (target/name).write_text(text)
                checks.append({'id':row['id'],'variant':variant,'expected_passed':expected,
                               'expectation_met':True,'candidate_sha256':sha(source.encode()),
                               'verification':{'status':'passed' if expected else 'failed',
                                               'passed':expected,'exit_code':0 if expected else 1,
                                               'image_id':IMAGE,'contract_sha256':prepared['contract_sha256'],
                                               'inputs_sha256':{k:sha(v.encode()) for k,v in prepared['files'].items()},
                                               'cleanup':{'status':'removed','container':self.container}}})
        self.event = {'attempt':ATTEMPT,'id':RUN,'task':'verify-dev','status':'ok',
                      'utc':'2026-01-01T00:00:00+00:00',
                      'result':{'status':'ok','errors':[],'training_eligible':False,
                                'evidence_artifact':manifest,'exclusion_artifacts':exclusions,
                                'expected_checks':18,'checks':checks,
                                'development_summary':dict(reference_passed=6,reference_total=6,
                                    mutants_rejected=12,mutants_total=12,complete=True),
                                'preflight':{'endpoint':'unix:///var/run/docker.sock',
                                             'daemon':{'OSType':'linux','MemoryLimit':True,'SwapLimit':True,
                                                       'PidsLimit':True,'CpuCfsQuota':True},
                                             'image_ids':{'python:3.11-alpine':IMAGE}}}}
        self.save_event()

    def store_json(self,name,value):
        (self.folder/name).write_bytes(encoded(value))

    def save_event(self):
        self.event['result_sha256'] = sha(encoded(self.event['result']))
        self.store_json(ATTEMPT+'.event.jsonl',self.event)

    def test_exports_six_references_only_and_is_reproducible(self):
        first = assemble(self.root,RUN,PROPOSAL)
        self.assertEqual(first,assemble(self.root,RUN,PROPOSAL))
        candidates = [json.loads(x) for x in first[0].splitlines()]
        self.assertEqual(len(candidates),6)
        self.assertEqual({r['language'] for r in candidates},{'python','sql'})
        for candidate,source in zip(candidates,self.rows):
            self.assertFalse(candidate['training_eligible'])
            self.assertEqual(candidate['promotion_status'],'pending_review')
            self.assertNotIn('prompt',candidate)
            self.assertNotIn('reference_solution',candidate)
            self.assertEqual(candidate['candidate']['reference_solution'],source['reference_solution'])
            self.assertEqual(candidate['provenance']['source_case_id'],source['id'])
            self.assertEqual(candidate['provenance']['validation_run_id'],RUN)
            self.assertNotIn(candidate['candidate']['reference_solution'],MUTANTS[source['id']].values())

    def test_build_check_and_no_overwrite_preserve_sources(self):
        before = {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        folder = build(self.root,RUN,PROPOSAL)
        manifest = check(self.root,PROPOSAL)
        self.assertEqual(manifest['candidate_count'],6)
        self.assertFalse(manifest['training_performed'])
        self.assertFalse(manifest['merged_into_teacher'])
        generated = {p:p.read_bytes() for p in folder.iterdir()}
        with self.assertRaisesRegex(ValueError,'never overwrite'):
            build(self.root,RUN,PROPOSAL)
        self.assertEqual(generated,{p:p.read_bytes() for p in folder.iterdir()})
        self.assertEqual(before,{p:p.read_bytes() for p in before})

    def test_legacy_teacher_and_sft_readers_reject_proposal(self):
        folder = build(self.root,RUN,PROPOSAL)
        combine = load_script('combine_teachers')
        prepare = load_script('prepare_sft')
        with self.assertRaises(ValueError):
            combine.combine([folder/'candidates.jsonl'])
        candidates = [json.loads(x) for x in (folder/'candidates.jsonl').read_text().splitlines()]
        verifier = Mock()
        with self.assertRaises(ValueError):
            prepare.prepare(candidates,[],verifier,minimum=2)
        verifier.assert_not_called()

    def test_missing_or_incorrect_cleanup_is_rejected(self):
        for receipt in ({'attempt':ATTEMPT,'cleanup':{'status':'unknown','container':self.container}},
                        {'attempt':'foreign','cleanup':{'status':'absent','container':self.container}}):
            self.store_json(ATTEMPT+'.cleanup.json',receipt)
            with self.assertRaisesRegex(ValueError,'cleanup'):
                assemble(self.root,RUN,PROPOSAL)

    def test_mutation_survival_rejected_even_with_rehashed_result(self):
        check_row = self.event['result']['checks'][1]
        check_row['verification'].update(status='passed',passed=True,exit_code=0)
        self.save_event()
        with self.assertRaisesRegex(ValueError,'mutation survived'):
            assemble(self.root,RUN,PROPOSAL)

    def test_duplicate_control_rejected(self):
        self.event['result']['checks'][1]=self.event['result']['checks'][0]
        self.save_event()
        with self.assertRaisesRegex(ValueError,'Duplicate'):
            assemble(self.root,RUN,PROPOSAL)

    def test_reference_source_or_contract_mismatch_rejected(self):
        original = self.event['result']['checks'][0]['verification']['contract_sha256']
        self.event['result']['checks'][0]['verification']['contract_sha256']={'development.py':'0'*64}
        self.save_event()
        with self.assertRaisesRegex(ValueError,'contracts changed'):
            assemble(self.root,RUN,PROPOSAL)
        self.event['result']['checks'][0]['verification']['contract_sha256']=original
        self.event['result']['checks'][0]['candidate_sha256']='0'*64
        self.save_event()
        with self.assertRaisesRegex(ValueError,'source changed'):
            assemble(self.root,RUN,PROPOSAL)

    def test_changed_retained_input_rejected(self):
        path=self.folder/(ATTEMPT+'.inputs')/'0/Candidate.py'
        path.write_text('changed')
        with self.assertRaisesRegex(ValueError,'Retained input'):
            assemble(self.root,RUN,PROPOSAL)

    def test_changed_exclusions_or_development_dataset_rejected(self):
        path=self.root/'experiments/distillation'/(BENCHMARKS[0]+'.jsonl')
        path.write_bytes(path.read_bytes()+b'\n')
        with self.assertRaisesRegex(ValueError,'Exclusion artifacts changed'):
            assemble(self.root,RUN,PROPOSAL)

    def test_additional_unfinished_attempt_rejected(self):
        self.store_json('attempt-'+'e'*32+'.jsonl',{'state':'started'})
        with self.assertRaisesRegex(ValueError,'unfinished'):
            assemble(self.root,RUN,PROPOSAL)

    def test_corrupt_result_hash_rejected(self):
        self.event['result']['errors'].append('hidden error')
        self.store_json(ATTEMPT+'.event.jsonl',self.event)
        with self.assertRaisesRegex(ValueError,'Result hash mismatch'):
            assemble(self.root,RUN,PROPOSAL)

    def test_tampered_proposal_and_missing_manifest_rejected(self):
        folder=build(self.root,RUN,PROPOSAL)
        (folder/'candidates.jsonl').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'differs'):
            check(self.root,PROPOSAL)
        (folder/'manifest.json').unlink()
        with self.assertRaises(OSError):
            check(self.root,PROPOSAL)

    def test_paths_and_symlinks_rejected(self):
        for value in ('../escape','/tmp/escape'):
            with self.assertRaises(ValueError):
                assemble(self.root,value,PROPOSAL)
            with self.assertRaises(ValueError):
                build(self.root,RUN,value)
        parent=self.root/'experiments/proposals'
        parent.symlink_to(self.root/'experiments/development')
        with self.assertRaisesRegex(ValueError,'Unsafe'):
            build(self.root,RUN,PROPOSAL)


if __name__ == '__main__':
    unittest.main()
