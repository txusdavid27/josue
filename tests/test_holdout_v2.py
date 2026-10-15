"""Static regression tests for independent benchmark v2."""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/"experiments"/"distillation"
def load(name):
    spec=importlib.util.spec_from_file_location("josue_"+name,ROOT/(name+".py"))
    instance=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(instance)
    return instance

v2=load("holdout_v2_contracts")
compare=load("compare_mlx_holdout")
prepare=load("prepare_sft")


class HoldoutV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases=[json.loads(line) for line in
                   (ROOT/"benchmark_holdout_v2.jsonl").read_text().splitlines() if line.strip()]

    def test_six_unique_cross_language_cases(self):
        self.assertEqual(len(self.cases),6)
        self.assertEqual(len({r["id"] for r in self.cases}),6)
        self.assertEqual({lang:sum(c["language"]==lang for c in self.cases)
                          for lang in ("python","java","sql")},
                         {"python":2,"java":2,"sql":2})

    def test_not_exact_copies_of_any_teacher_prompt(self):
        sources=("teacher_refactor_3.jsonl","teacher_expansion_v1.jsonl",
                 "teacher_failure_v1.jsonl","teacher_diverse_v1.jsonl")
        train=[json.loads(line) for name in sources
               for line in (ROOT/name).read_text().splitlines() if line.strip()]
        holdout_ids={row["id"] for row in self.cases}
        holdout_prompts={prepare.fingerprint(row["prompt"]) for row in self.cases}
        self.assertFalse(holdout_ids & {row["id"] for row in train})
        self.assertFalse(holdout_prompts & {prepare.fingerprint(row["prompt"]) for row in train})

    def test_fixture_coverage(self):
        self.assertEqual(set(v2.PY)|set(v2.JAVA)|set(v2.SQL),
                         {row["id"] for row in self.cases})
        for contract in v2.PY.values():
            compile(contract,"<contract>","exec")

    @patch.object(v2.shutil,"which",return_value=None)
    def test_no_docker_is_not_pass(self,_):
        result=v2.run_contract(self.cases[0],"def delta_counts(*args): return {}")
        self.assertEqual(result["status"],"not_run_no_docker")
        self.assertFalse(result["passed"])

    @patch.object(compare.holdout_v2,"run_contract",return_value={"status":"failed","passed":False})
    def test_comparator_routes_new_cases(self, runner):
        result=compare.run_case(self.cases[0],"not code")
        self.assertFalse(result["passed"])
        runner.assert_called_once()


if __name__=="__main__":
    unittest.main()
