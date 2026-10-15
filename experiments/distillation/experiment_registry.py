"""Offline experiment registry for JOSUÉ.

Records SHA-256 fingerprints and aggregate benchmark metrics, not weights, code
generations, prompts, personal filesystem locations or secrets.

Usage:
 python experiments/distillation/experiment_registry.py record \
   --id josue-lora-smoke-001 --model-dir local_models/qwen2.5-coder-3b-4bit \
   --adapter-dir local_adapters/josue-smoke \
   --train-data local_sft_v04_demo/train.jsonl \
   --valid-data local_sft_v04_demo/valid.jsonl \
   --benchmark experiments/distillation/benchmark_holdout_v1.jsonl \
   --results local_mlx_compare_smoke.jsonl \
   --output-dir local_experiments \
   --iterations 2 --layers 4 --batch-size 1 --max-seq-length 512 \
   --learning-rate 1e-5
"""
import argparse
import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{2,79}$")
VARIANTS = ("base", "lora")


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_manifest(path):
    """Fingerprint bytes but never persist a local path."""
    path = Path(path)
    if not path.is_file():
        raise ValueError(f"Not a file: {path.name}")
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def summarize_results(path):
    """Require exactly one result per (variant, case), with paired case IDs."""
    entries = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
               if line.strip()]
    if not entries:
        raise ValueError("Empty evaluation results")
    indexed = {variant: {} for variant in VARIANTS}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Malformed result row")
        variant, case_id = entry.get("variant"), entry.get("id")
        if variant not in indexed or not isinstance(case_id, str) or not case_id:
            raise ValueError("Unexpected variant or empty case ID")
        if case_id in indexed[variant]:
            raise ValueError("Duplicate benchmark case in a variant")
        check = entry.get("verification")
        if not isinstance(check, dict) or not isinstance(check.get("passed"), bool):
            raise ValueError("Missing boolean verification.passed")
        indexed[variant][case_id] = check
    if not indexed["base"] or set(indexed["base"]) != set(indexed["lora"]):
        raise ValueError("Unpaired benchmark results")
    # Never record case IDs, source code, output messages or original file path.
    return {variant: {
        "passed": sum(v["passed"] for v in indexed[variant].values()),
        "total": len(indexed[variant]),
        "not_executed": sum(
            v.get("status") in ("not_run_no_docker", "generation_error",
                                 "runner_error", "timeout", "unsupported")
            for v in indexed[variant].values()),
    } for variant in VARIANTS}


def count_jsonl(path):
    count = 0
    with Path(path).open(encoding="utf-8") as file:
        for line in file:
            if line.strip():
                json.loads(line)
                count += 1
    if not count:
        raise ValueError("Empty dataset")
    return count


def record(args):
    if not ID_PATTERN.fullmatch(args.id):
        raise ValueError("ID must be 3-80 characters: lowercase letters, digits, - or _")
    model = Path(args.model_dir)
    adapter = Path(args.adapter_dir)
    config = adapter / "adapter_config.json"
    weights = adapter / "adapters.safetensors"
    if not model.is_dir() or not adapter.is_dir():
        raise ValueError("Local model or adapter folder is missing")
    for required in (config, weights, args.train_data, args.valid_data,
                     args.benchmark, args.results):
        if not Path(required).is_file():
            raise ValueError(f"Required artifact missing: {Path(required).name}")
    if args.iterations <= 0 or args.layers <= 0 or args.batch_size <= 0 or args.max_seq_length <= 0:
        raise ValueError("Training parameters must be positive")
    if not 0 < args.learning_rate < 1:
        raise ValueError("Learning rate must be between 0 and 1")
    benchmark_cases = {
        json.loads(line)["id"] for line in Path(args.benchmark).read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    results = summarize_results(args.results)
    # Check exact set separately (summarize_results does not leak IDs).
    observed = {
        json.loads(line)["id"] for line in Path(args.results).read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    if benchmark_cases != observed:
        raise ValueError("Result case set differs from benchmark dataset")
    result = {
        "schema_version": 1,
        "experiment_id": args.id,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "runtime": "mlx-lm",
        "training": {
            "method": "lora",
            "iterations": args.iterations,
            "layers": args.layers,
            "batch_size": args.batch_size,
            "max_seq_length": args.max_seq_length,
            "learning_rate": args.learning_rate,
        },
        "artifacts": {
            "adapter_weights": file_manifest(weights),
            "adapter_config": file_manifest(config),
            "train_data": file_manifest(args.train_data),
            "valid_data": file_manifest(args.valid_data),
            "benchmark": file_manifest(args.benchmark),
            "benchmark_results": file_manifest(args.results),
        },
        "dataset": {
            "train_count": count_jsonl(args.train_data),
            "valid_count": count_jsonl(args.valid_data),
        },
        "metrics": results,
        "notes": "User supplied training hyperparameters; not independently verified by registry.",
    }
    output = Path(args.output_dir)
    if output.is_symlink():
        raise ValueError("Experiment folder must not be a symbolic link")
    output.mkdir(parents=True, exist_ok=True)
    path = output / (args.id + ".json")
    # Exclusive create prevents accidental overwrite; follow symlinks is not allowed
    with path.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"Recorded {args.id}")
    print("Base:", results["base"]["passed"], "/", results["base"]["total"])
    print("LoRA:", results["lora"]["passed"], "/", results["lora"]["total"])
    print("Manifest saved locally; no weights or generations copied.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["record"])
    parser.add_argument("--id", required=True)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--adapter-dir", type=Path, required=True)
    parser.add_argument("--train-data", type=Path, required=True)
    parser.add_argument("--valid-data", type=Path, required=True)
    parser.add_argument("--benchmark", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("local_experiments"))
    parser.add_argument("--iterations", type=int, required=True)
    parser.add_argument("--layers", type=int, required=True)
    parser.add_argument("--batch-size", type=int, required=True)
    parser.add_argument("--max-seq-length", type=int, required=True)
    parser.add_argument("--learning-rate", type=float, required=True)
    args = parser.parse_args()
    try:
        record(args)
    except (ValueError, OSError, KeyError, json.JSONDecodeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
