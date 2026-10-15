"""Unit tests for the isolated refactoring verifier; no Docker required."""
import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch

FILE = Path(__file__).resolve().parents[1] / "experiments" / "distillation" / "verify_refactors.py"
spec = importlib.util.spec_from_file_location("josue_verify_refactors", FILE)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)


class VerifierTests(unittest.TestCase):
    def test_strip_fences(self):
        fence = chr(96) * 3
        self.assertEqual(verifier.unfence(fence + "python\ndef f(): return 1\n" + fence),
                         "def f(): return 1")

    def test_extract_method(self):
        result = verifier.extract_method(
            'class X {\n String decide(Request r, Instant now) {return "REVIEW";}\n}', "decide")
        self.assertIn('return "REVIEW"', result)
        self.assertNotIn("class X", result)

    def test_missing_method(self):
        with self.assertRaises(ValueError):
            verifier.extract_method("class X {}", "price")

    @patch.object(verifier.shutil, "which", return_value=None)
    def test_no_docker_fail_closed(self, _):
        result = verifier.evaluate("python-refactor-02", "def extract_ids(x): return []")
        self.assertEqual(result["status"], "not_run_no_docker")
        self.assertFalse(result["passed"])

    @patch.object(verifier.shutil, "which", return_value="/usr/bin/docker")
    @patch.object(verifier.subprocess, "run")
    def test_container_restrictions(self, runner, _):
        runner.return_value.returncode = 1
        runner.return_value.stdout = ""
        runner.return_value.stderr = "failed"
        result = verifier.evaluate("python-refactor-02", "def extract_ids(x): return []")
        args = runner.call_args.args[0]
        self.assertEqual(result["status"], "failed")
        self.assertIn("--network", args)
        self.assertIn("none", args)
        self.assertIn("--read-only", args)
        self.assertIn("--cap-drop", args)
        self.assertIn("65534:65534", args)

    @patch.object(verifier.shutil, "which", return_value="/usr/bin/docker")
    @patch.object(verifier.subprocess, "run")
    def test_invalid_python_never_runs(self, runner, _):
        result = verifier.evaluate("python-refactor-02", "def broken(")
        self.assertEqual(result["status"], "syntax_or_extraction_error")
        runner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
