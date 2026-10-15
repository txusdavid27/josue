"""Static quality guards for the v0.6 failure-focused Teacher set."""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parents[1]/"experiments"/"distillation"

def load(name):
    spec=importlib.util.spec_from_file_location(name,HERE/(name+".py"))
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

failure=load("failure_contracts")
prepare=load("prepare_sft")
verify=load("verify_refactors")


class FailureTeacherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidates=[json.loads(x) for x in (HERE/"teacher_failure_v1.jsonl").read_text().splitlines() if x.strip()]
        cls.holdout=[json.loads(x) for x in (HERE/"benchmark_holdout_v1.jsonl").read_text().splitlines() if x.strip()]

    def test_twelve_unique_examples_with_contracts(self):
        self.assertEqual(len(self.candidates),12)
        self.assertEqual(set(failure.CONTRACTS),{x["id"] for x in self.candidates})
        self.assertTrue(all(x["quality"]=="proposed_reference_pending_docker" for x in self.candidates))

    def test_python_reference_and_contract_syntax(self):
        for x in self.candidates:
            with self.subTest(case=x["id"]):
                compile(x["reference_solution"],"<reference>","exec")
                compile(failure.CONTRACTS[x["id"]],"<contract>","exec")
                self.assertIn(x["function"],x["reference_solution"])

    def test_no_exact_holdout_reuse(self):
        ids={x["id"] for x in self.holdout}
        hashes={prepare.fingerprint(x["prompt"]) for x in self.holdout}
        for x in self.candidates:
            self.assertNotIn(x["id"],ids)
            self.assertNotIn(prepare.fingerprint(x["prompt"]),hashes)

    @patch("shutil.which",return_value=None)
    def test_router_fails_closed_without_docker(self, _):
        row=self.candidates[0]
        result=verify.evaluate(row["id"],row["reference_solution"])
        self.assertEqual(result["status"],"not_run_no_docker")
        self.assertFalse(result["passed"])


if __name__=="__main__":
    unittest.main()
