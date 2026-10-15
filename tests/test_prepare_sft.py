"""SFT preparation tests never run generated code or require Docker."""
import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1]/"experiments"/"distillation"/"prepare_sft.py"
spec = importlib.util.spec_from_file_location("josue_prepare_sft", SCRIPT)
prep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prep)


class SFTPreparationTests(unittest.TestCase):
    example = {"id":"test-1","prompt":"Implement foo","reference_solution":"def foo(): return 1"}

    def test_validated_examples_produce_mlx_chat_split(self):
        teacher=[self.example,{"id":"test-2","prompt":"Implement bar",
                               "reference_solution":"def bar(): return 2"}]
        train, valid, audit=prep.prepare(teacher, [], lambda i,a:
            {"status":"passed","passed":True},demo=True)
        self.assertEqual((len(train),len(valid)),(1,1))
        self.assertEqual([x["status"] for x in audit],["accepted","accepted"])
        self.assertEqual(train[0]["messages"][-1]["role"],"assistant")

    def test_unverified_teacher_cannot_be_added(self):
        teacher=[self.example,{"id":"test-2","prompt":"Implement bar",
                               "reference_solution":"bad"}]
        with self.assertRaises(ValueError):
            prep.prepare(teacher,[],lambda i,a:{"status":"failed","passed":False},
                         demo=True)

    def test_holdout_rejected_even_when_contract_passes(self):
        teacher=[self.example,{"id":"test-2","prompt":"Implement bar",
                               "reference_solution":"bar"}]
        holdout=[{"id":"test-1","prompt":"Implement foo"}]
        with self.assertRaises(ValueError):
            prep.prepare(teacher,holdout,lambda i,a:{"status":"passed","passed":True},
                         demo=True)

    def test_duplicate_prompt_not_accepted(self):
        teacher=[self.example,
                 {"id":"test-2","prompt":" implement   FOO ","reference_solution":"bar"},
                 {"id":"test-3","prompt":"Implement bar","reference_solution":"bar"}]
        _,_,audit=prep.prepare(teacher,[],lambda i,a:
            {"status":"passed","passed":True},demo=True)
        self.assertEqual(audit[1]["status"],"duplicate")

    def test_non_demo_requires_minimum(self):
        teacher=[self.example,{"id":"test-2","prompt":"Implement bar",
                               "reference_solution":"bar"}]
        with self.assertRaisesRegex(ValueError,"require 20"):
            prep.prepare(teacher,[],lambda i,a:{"status":"passed","passed":True})


if __name__=="__main__":
    unittest.main()
