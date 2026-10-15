"""Unit tests for comparing base MLX against a saved adapter (no model needed)."""
import importlib.util
import unittest
from pathlib import Path

SCRIPT=Path(__file__).resolve().parents[1]/"experiments"/"distillation"/"compare_mlx_holdout.py"
spec=importlib.util.spec_from_file_location("josue_compare_mlx",SCRIPT)
compare=importlib.util.module_from_spec(spec)
spec.loader.exec_module(compare)


class CompareMlxTests(unittest.TestCase):
    def test_extract_cli_generation(self):
        raw="Loading model\n==========\ndef demo():\n    return 1\n==========\nGeneration: 8 tokens"
        self.assertEqual(compare.extract_generation(raw),"def demo():\n    return 1")

    def test_fail_on_unexpected_format(self):
        with self.assertRaises(ValueError):
            compare.extract_generation("unrecognized output")

    def test_both_variants_use_same_prompt_and_contract(self):
        calls=[]
        def fake_generate(model,prompt,adapter):
            calls.append((prompt,adapter))
            return "def solution(): return 1"
        result=compare.evaluate([{"id":"py-bench-01","prompt":"SAME","language":"python"}],
            "local-model","local-adapter",generator=fake_generate,
            runner=lambda c,a:{"status":"failed","passed":False})
        self.assertEqual(len(result),2)
        self.assertEqual([x["variant"] for x in result],["base","lora"])
        self.assertEqual([x[0] for x in calls],["SAME","SAME"])
        self.assertEqual([x[1] for x in calls],[None,"local-adapter"])

    def test_failed_generation_not_marked_passed(self):
        def broken(*args):
            raise RuntimeError("Model failed")
        rows=compare.evaluate([{"id":"py-bench-03","prompt":"X"}],"M","A",
                              generator=broken)
        self.assertEqual(len(rows),2)
        self.assertTrue(all(r["verification"]["status"]=="generation_error" for r in rows))
        self.assertFalse(any(r["verification"]["passed"] for r in rows))


if __name__=="__main__":
    unittest.main()
