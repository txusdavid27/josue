"""Holdout benchmark tests run without Ollama or Docker."""
import importlib.util
import json
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/"experiments"/"distillation"
spec=importlib.util.spec_from_file_location("josue_holdout",ROOT/"evaluate_holdout.py")
holdout=importlib.util.module_from_spec(spec)
spec.loader.exec_module(holdout)


class HoldoutTests(unittest.TestCase):
    def test_holdout_cases_unique_and_complete(self):
        cases=[json.loads(x) for x in (ROOT/"benchmark_holdout_v1.jsonl").read_text().splitlines()]
        self.assertEqual(len(cases),6)
        self.assertEqual(len({c["id"] for c in cases}),6)
        self.assertTrue(all(c["prompt"] and c["function"] for c in cases))
        self.assertTrue(all(c["id"] in holdout.PY_CONTRACTS or c["id"] in holdout.JAVA_CONTRACTS for c in cases))

    def test_python_reference_contract(self):
        case={"id":"py-bench-01","language":"python","function":"normalize_tags"}
        expected="def normalize_tags(values):\n    return []"
        self.assertIn("normalize_tags",holdout.PY_CONTRACTS[case["id"]])
        self.assertFalse(holdout.run_contract(case,expected,docker="missing-docker")["passed"])

    @patch.object(holdout.shutil,"which",return_value=None)
    def test_missing_docker_fail_closed(self, _):
        case={"id":"py-bench-03","language":"python"}
        out=holdout.run_contract(case,"def page_slice(*args): return []")
        self.assertEqual(out["status"],"not_run_no_docker")
        self.assertFalse(out["passed"])

    @patch.object(holdout.shutil,"which",return_value="/usr/bin/docker")
    @patch.object(holdout.subprocess,"run")
    def test_isolation_arguments(self, runner, _):
        runner.return_value.returncode=1
        runner.return_value.stdout=""
        runner.return_value.stderr="assertion failed"
        case={"id":"py-bench-03","language":"python"}
        out=holdout.run_contract(case,"def page_slice(*args): return []")
        args=runner.call_args.args[0]
        self.assertEqual(out["status"],"failed")
        self.assertEqual(args[args.index("--network")+1],"none")
        self.assertEqual(args[args.index("--pull")+1],"never")
        self.assertIn("--read-only",args)
        self.assertIn("--cap-drop",args)

    def test_mock_inference_does_not_run_code(self):
        case={"id":"py-bench-03","language":"python","prompt":"P"}
        calls=[]
        def fake_infer(model,prompt):
            calls.append((model,prompt))
            return "def page_slice(*args): return []"
        rows=holdout.evaluate_cases([case],"mock",infer=fake_infer,
                                   run=lambda c,a:{"status":"failed","passed":False})
        self.assertEqual(len(calls),1)
        self.assertFalse(rows[0]["verification"]["passed"])

    def test_java_contract_methods_defined(self):
        self.assertIn("shippingFee",holdout.JAVA_CONTRACTS["java-bench-06"])
        self.assertIn("normalizeCode",holdout.JAVA_CONTRACTS["java-bench-05"])


if __name__=="__main__":
    unittest.main()
