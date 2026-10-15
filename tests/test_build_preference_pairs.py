"""Unit checks for DPO candidate pair gating, no Docker required."""
import importlib.util
import unittest
from pathlib import Path

FILE = (Path(__file__).resolve().parents[1] / "experiments" /
        "distillation" / "build_preference_pairs.py")
spec = importlib.util.spec_from_file_location("josue_build_pairs", FILE)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


class PairGatingTests(unittest.TestCase):
    teacher = [{"id":"python-refactor-02", "prompt":"Refactor", "reference_solution":"good"}]
    student = [{"id":"python-refactor-02", "model":"qwen2.5-coder:3b",
                "student_response":"bad"}]

    def test_valid_reference_and_invalid_student(self):
        def check(case, content):
            return {"status":"passed" if content == "good" else "failed",
                    "passed":content == "good"}
        pairs, audit = tool.build_pairs(self.teacher, self.student, check=check)
        self.assertEqual(len(pairs), 1)
        self.assertEqual(audit[0]["status"], "candidate_pair")
        self.assertTrue(pairs[0]["metadata"]["review_required"])

    def test_reference_fails_excludes_pair(self):
        def check(case, content):
            return {"status":"failed", "passed":False}
        pairs, audit = tool.build_pairs(self.teacher, self.student, check=check)
        self.assertEqual(pairs, [])
        self.assertEqual(audit[0]["status"], "excluded")

    def test_no_docker_excludes_pair(self):
        def check(case, content):
            return {"status":"not_run_no_docker", "passed":False}
        pairs, audit = tool.build_pairs(self.teacher, self.student, check=check)
        self.assertEqual(pairs, [])
        self.assertEqual(audit[0]["teacher"], "not_run_no_docker")

    def test_passed_student_not_rejected(self):
        def check(case, content):
            return {"status":"passed", "passed":True}
        pairs, audit = tool.build_pairs(self.teacher, self.student, check=check)
        self.assertEqual(pairs, [])
        self.assertEqual(audit[0]["student"], "passed")


if __name__ == "__main__":
    unittest.main()
