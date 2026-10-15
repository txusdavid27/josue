"""Static verification of diversified Teacher candidates (no Docker needed in CI)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]/"experiments"/"distillation"
spec=importlib.util.spec_from_file_location("josue_diverse_contracts",ROOT/"diverse_contracts.py")
diverse=importlib.util.module_from_spec(spec)
spec.loader.exec_module(diverse)


class DiverseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=list(diverse.fixtures().values())

    def test_all_29_cases_unique(self):
        self.assertEqual(len(self.rows),29)
        self.assertEqual({lang:sum(x["language"]==lang for x in self.rows)
                          for lang in ("java","python","sql")},
                         {"java":12,"python":9,"sql":8})
        self.assertEqual(len({x["prompt"] for x in self.rows}),29)

    def test_python_sources_compile(self):
        for row in self.rows:
            if row["language"]=="python":
                with self.subTest(id=row["id"]):
                    filename,source=diverse.build_source(row,row["reference_solution"])
                    self.assertEqual(filename,"candidate.py")
                    compile(source,"<python-teacher>","exec")

    def test_java_sources_have_methods(self):
        for row in self.rows:
            if row["language"]=="java":
                with self.subTest(id=row["id"]):
                    filename,source=diverse.build_source(row,row["reference_solution"])
                    self.assertIn("public class Candidate",source)
                    self.assertIn(row["function"],source)
                    self.assertNotIn("METHOD",source)

    def test_sql_reference_is_select(self):
        for row in self.rows:
            if row["language"]=="sql":
                self.assertTrue(row["reference_solution"].startswith("SELECT "))
                self.assertTrue(row["setup"])
                self.assertIsInstance(row["expected"],list)

    @patch.object(diverse.shutil,"which",return_value=None)
    def test_no_docker_never_passes(self,_):
        row=self.rows[0]
        result=diverse.verify(row["id"],row["reference_solution"])
        self.assertEqual(result["status"],"not_run_no_docker")

    @patch.object(diverse.shutil,"which",return_value="/usr/bin/docker")
    @patch.object(diverse.subprocess,"run")
    def test_docker_disables_network_and_caps(self, runner,_):
        runner.return_value.returncode=1
        runner.return_value.stdout=""
        runner.return_value.stderr="failure"
        row=self.rows[0]
        result=diverse.verify(row["id"],row["reference_solution"])
        self.assertFalse(result["passed"])
        cmd=runner.call_args.args[0]
        self.assertEqual(cmd[cmd.index("--network")+1],"none")
        self.assertEqual(cmd[cmd.index("--pull")+1],"never")
        self.assertIn("--cap-drop",cmd)

    def test_no_exact_overlap_with_original_holdout(self):
        benchmark=[json.loads(line) for line in
                   (ROOT/"benchmark_holdout_v1.jsonl").read_text().splitlines()]
        ids={r["id"] for r in benchmark}
        prompts={r["prompt"].strip().casefold() for r in benchmark}
        for r in self.rows:
            self.assertNotIn(r["id"],ids)
            self.assertNotIn(r["prompt"].strip().casefold(),prompts)


if __name__=="__main__":
    unittest.main()
