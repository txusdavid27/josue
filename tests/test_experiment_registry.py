"""Tests for local experiment registry; no models, network or Docker required."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parents[1] / "experiments" / "distillation" / "experiment_registry.py"
spec = importlib.util.spec_from_file_location("josue_registry", SOURCE)
registry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry)


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        model = self.root/"model"
        model.mkdir()
        adapter = self.root/"adapter"
        adapter.mkdir()
        (adapter/"adapters.safetensors").write_bytes(b"mock-weights")
        (adapter/"adapter_config.json").write_text("{}")
        training = self.root/"train.jsonl"
        training.write_text('{"messages": []}\n')
        valid = self.root/"valid.jsonl"
        valid.write_text('{"messages": []}\n')
        bench = self.root/"benchmark.jsonl"
        bench.write_text('{"id":"case1"}\n{"id":"case2"}\n')
        results = self.root/"results.jsonl"
        result_rows = [
            {"id":case, "variant":variant,
             "response":"PRIVATE_GENERATED_SOURCE",
             "verification":{"passed":passed,"status":"passed" if passed else "failed",
                             "output":"PRIVATE_TRACE"}}
            for variant in ("base","lora") for case,passed in
            (("case1",True),("case2",variant=="lora"))
        ]
        results.write_text("".join(json.dumps(r)+"\n" for r in result_rows))
        self.args = SimpleNamespace(
            id="smoke-001", model_dir=model, adapter_dir=adapter,
            train_data=training, valid_data=valid, benchmark=bench,
            results=results, output_dir=self.root/"registry",
            iterations=2,layers=4,batch_size=1,max_seq_length=512,
            learning_rate=1e-5)

    def test_summarizes_without_private_content_or_paths(self):
        registry.record(self.args)
        output=(self.args.output_dir/"smoke-001.json").read_text()
        obj=json.loads(output)
        self.assertEqual(obj["metrics"]["base"]["passed"],1)
        self.assertEqual(obj["metrics"]["lora"]["passed"],2)
        self.assertEqual(len(obj["artifacts"]["adapter_weights"]["sha256"]),64)
        self.assertNotIn("PRIVATE_",output)
        self.assertNotIn(self.tmp.name,output)
        self.assertNotIn("case1",output)

    def test_immutable_record(self):
        registry.record(self.args)
        with self.assertRaises(FileExistsError):
            registry.record(self.args)

    def test_rejects_unpaired_results(self):
        self.args.results.write_text('{"id":"case1","variant":"base","verification":{"passed":true}}\n')
        with self.assertRaisesRegex(ValueError,"Unpaired"):
            registry.record(self.args)

    def test_rejects_mismatched_benchmark(self):
        self.args.benchmark.write_text('{"id":"case1"}\n{"id":"different"}\n')
        with self.assertRaisesRegex(ValueError,"differs"):
            registry.record(self.args)

    def test_rejects_invalid_experiment_id(self):
        self.args.id="../escape"
        with self.assertRaisesRegex(ValueError,"ID must"):
            registry.record(self.args)

    def test_rejects_duplicate_result_pair(self):
        line='{"id":"case1","variant":"base","verification":{"passed":true}}\n'
        self.args.results.write_text(line+line)
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            registry.record(self.args)


if __name__ == "__main__":
    unittest.main()
