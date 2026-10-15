"""Prepare reproducible, contract-verified MLX SFT data without training a model.

A teacher example enters the dataset only if the existing Docker contract
verifier passes. Uses a deterministic per-ID split and guards holdout leakage.
"""
import argparse
import hashlib
import importlib.util
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_module():
    spec = importlib.util.spec_from_file_location("josue_verify", HERE / "verify_refactors.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def fingerprint(text):
    return hashlib.sha256(" ".join(text.casefold().split()).encode("utf-8")).hexdigest()


def prepare(teachers, holdout, verifier, *, minimum=20, seed=42, demo=False):
    banned_prompts = {fingerprint(row["prompt"]) for row in holdout}
    banned_ids = {row["id"] for row in holdout}
    examples, audit, seen_ids, seen_prompts = [], [], set(), set()
    for item in teachers:
        case = item.get("id", "")
        prompt = item.get("prompt", "")
        answer = item.get("reference_solution", "")
        issue = None
        if not all(isinstance(v, str) and v.strip() for v in (case, prompt, answer)):
            issue = "invalid_fields"
        elif case in seen_ids or fingerprint(prompt) in seen_prompts:
            issue = "duplicate"
        elif case in banned_ids or fingerprint(prompt) in banned_prompts:
            issue = "holdout_overlap"
        if issue:
            audit.append({"id": case, "status": issue})
            continue
        seen_ids.add(case)
        seen_prompts.add(fingerprint(prompt))
        evidence = verifier(case, answer)
        if evidence.get("status") != "passed" or evidence.get("passed") is not True:
            audit.append({"id": case, "status": "reference_not_verified",
                          "verification": evidence.get("status", "unknown")})
            continue
        examples.append({"id": case, "messages": [
            {"role": "system", "content": "Eres un desarrollador backend senior. Respeta estrictamente el contrato y devuelve código correcto, sin explicaciones."},
            {"role": "user", "content": prompt},
            {"role": "assistant", "content": answer},
        ]})
        audit.append({"id": case, "status": "accepted"})
    if len(examples) < minimum and not demo:
        raise ValueError(f"Only {len(examples)} verified examples; require {minimum}. "
                         "Use --demo for formatting checks only, not real fine-tuning.")
    if len(examples) < 2:
        raise ValueError("At least two validated records required for train/valid split")
    random.Random(seed).shuffle(examples)
    validation_size = max(1, round(len(examples)*0.2))
    train, valid = examples[validation_size:], examples[:validation_size]
    return ([{"messages": r["messages"]} for r in train],
            [{"messages": r["messages"]} for r in valid], audit)


def write_jsonl(path, records):
    with path.open("x", encoding="utf-8") as output:
        for item in records:
            output.write(json.dumps(item, ensure_ascii=False)+"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", type=Path, required=True)
    parser.add_argument("--holdout", type=Path, default=HERE/"benchmark_holdout_v1.jsonl")
    parser.add_argument("--additional-holdout", type=Path, action="append", default=[],
                        help="Extra holdout datasets excluded from SFT (may repeat)")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--minimum", type=int, default=20)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args()
    if not args.teacher.is_file() or not args.holdout.is_file():
        parser.error("Teacher or holdout dataset not found")
    if any(not path.is_file() for path in args.additional_holdout):
        parser.error("Additional holdout not found")
    if args.minimum < 2:
        parser.error("--minimum must be >= 2")
    if args.output_dir.exists():
        parser.error("Output directory exists; choose a new name to avoid overwriting data")
    verifier = load_module()
    excluded = rows(args.holdout)
    for path in args.additional_holdout:
        excluded.extend(rows(path))
    train, valid, audit = prepare(rows(args.teacher), excluded,
                                   verifier.evaluate, minimum=args.minimum,
                                   seed=args.seed, demo=args.demo)
    args.output_dir.mkdir(parents=True)
    write_jsonl(args.output_dir/"train.jsonl", train)
    write_jsonl(args.output_dir/"valid.jsonl", valid)
    write_jsonl(args.output_dir/"audit.jsonl", audit)
    write_jsonl(args.output_dir/"manifest.jsonl", [{
        "kind": "sft_demo" if args.demo else "sft_dataset",
        "train_count": len(train), "valid_count": len(valid),
        "seed": args.seed, "teacher": str(args.teacher),
        "holdout": str(args.holdout),
        "additional_holdout": [str(p) for p in args.additional_holdout],
        "verification": "docker_contract_passed",
        "training_performed": False,
    }])
    print(f"Verified SFT: train={len(train)} valid={len(valid)}, "
          f"demo={args.demo}. No model was trained.")


if __name__ == "__main__":
    main()
