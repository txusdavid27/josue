"""Quality checks for versioned Teacher expansion; no Docker invocation."""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/"experiments"/"distillation"

def module(name):
    spec=importlib.util.spec_from_file_location(name, ROOT/(name+".py"))
    obj=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj

contracts=module("expansion_contracts")
combiner=module("combine_teachers")


class TeacherExpansionTests(unittest.TestCase):
    def setUp(self):
        self.rows=[json.loads(x) for x in (ROOT/"teacher_expansion_v1.jsonl").read_text().splitlines() if x.strip()]

    def test_six_unique_examples(self):
        self.assertEqual(len(self.rows),6)
        self.assertEqual(len({row["id"] for row in self.rows}),6)
        self.assertEqual(set(contracts.CONTRACTS),{row["id"] for row in self.rows})

    def test_reference_syntax_and_contract_presence(self):
        for row in self.rows:
            with self.subTest(id=row["id"]):
                compile(row["reference_solution"],row["id"],"exec")
                self.assertIn(row["function"],row["reference_solution"])
                self.assertIn("assert",contracts.CONTRACTS[row["id"]])

    def test_no_overlap_with_holdout_ids_and_prompts(self):
        holdout=[json.loads(x) for x in (ROOT/"benchmark_holdout_v1.jsonl").read_text().splitlines()]
        self.assertFalse({x["id"] for x in holdout}&{x["id"] for x in self.rows})
        self.assertFalse({x["prompt"].casefold().strip() for x in holdout}&
                         {x["prompt"].casefold().strip() for x in self.rows})

    def test_combine_preserves_order(self):
        rows=combiner.combine([ROOT/"teacher_refactor_3.jsonl",
                               ROOT/"teacher_expansion_v1.jsonl"])
        self.assertEqual(len(rows),9)
        self.assertEqual(rows[0]["id"],"java-refactor-01")

    @patch.object(contracts.shutil,"which",return_value=None)
    def test_no_docker_fails_closed(self, _):
        res=contracts.verify(self.rows[0]["id"],self.rows[0]["reference_solution"])
        self.assertEqual(res["status"],"not_run_no_docker")
        self.assertFalse(res["passed"])

    @patch.object(contracts.shutil,"which",return_value="/usr/bin/docker")
    @patch.object(contracts.subprocess,"run")
    def test_isolation_parameters(self, run, _):
        run.return_value.returncode=1
        run.return_value.stdout=""
        run.return_value.stderr="failure"
        res=contracts.verify(self.rows[0]["id"],self.rows[0]["reference_solution"])
        args=run.call_args.args[0]
        self.assertEqual(res["status"],"failed")
        self.assertIn("--network",args)
        self.assertIn("none",args)
        self.assertIn("--pull",args)
        self.assertIn("never",args)


if __name__=="__main__":
    unittest.main()
