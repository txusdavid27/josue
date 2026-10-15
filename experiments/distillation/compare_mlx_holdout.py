"""Compare local MLX base and LoRA models on the untouched holdout benchmark.

No generated code is run by this process. Behavioral checks use Docker-only
evaluate_holdout.run_contract(), which fails closed without Docker.
Run using the MLX-enabled virtualenv; do not train on benchmark prompts.
"""
import argparse
import importlib.util
import json
import subprocess
import tempfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("josue_holdout",HERE/"evaluate_holdout.py")
holdout=importlib.util.module_from_spec(spec)
spec.loader.exec_module(holdout)

spec_v2=importlib.util.spec_from_file_location("josue_holdout_v2",HERE/"holdout_v2_contracts.py")
holdout_v2=importlib.util.module_from_spec(spec_v2)
spec_v2.loader.exec_module(holdout_v2)


def run_case(case, answer):
    if "-v2-" in case.get("id",""):
        return holdout_v2.run_contract(case,answer)
    return holdout.run_contract(case,answer)


def extract_generation(output):
    """Current mlx_lm.generate CLI surrounds generations with ========== lines."""
    parts=output.split("==========")
    if len(parts)<3:
        raise ValueError("Unexpected MLX output format: generation delimiters absent")
    generated=parts[1].strip()
    if not generated:
        raise ValueError("MLX produced an empty generation")
    return generated


def generate(model, prompt, adapter=None, max_tokens=512, timeout=240):
    cmd=["mlx_lm.generate","--model",str(model),"--prompt",prompt,
         "--max-tokens",str(max_tokens),"--temp","0"]
    if adapter is not None:
        cmd+=["--adapter-path",str(adapter)]
    proc=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout,
                        check=False)
    if proc.returncode:
        raise RuntimeError("MLX inference failed: "+proc.stderr[-900:])
    return extract_generation(proc.stdout)


def evaluate(cases, model, adapter, generator=generate, runner=None):
    if runner is None:
        runner=run_case
    records=[]
    for case in cases:
        for variant, adapter_path in (("base",None),("lora",adapter)):
            try:
                answer=generator(model,case["prompt"],adapter_path)
                verification=runner(case,answer)
                record={"id":case["id"],"variant":variant,
                        "verification":verification,"response":answer}
            except (RuntimeError,ValueError,TimeoutError,subprocess.TimeoutExpired,
                    OSError) as exc:
                record={"id":case["id"],"variant":variant,
                        "verification":{"status":"generation_error",
                                        "passed":False,"error":str(exc)[:500]}}
            records.append(record)
    return records


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model",type=Path,required=True)
    p.add_argument("--adapter",type=Path,required=True)
    p.add_argument("--dataset",type=Path,default=HERE/"benchmark_holdout_v1.jsonl")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if not args.model.is_dir():
        p.error("Local MLX model directory not found")
    if not args.adapter.is_dir():
        p.error("Adapter directory not found")
    if not args.dataset.is_file():
        p.error("Benchmark file not found")
    if args.output.exists():
        p.error("Output file already exists; choose a different path")
    cases=[json.loads(x) for x in args.dataset.read_text(encoding="utf-8").splitlines()
           if x.strip()]
    if len({case["id"] for case in cases})!=len(cases):
        p.error("Duplicate benchmark IDs")
    rows=evaluate(cases,args.model,args.adapter)
    with args.output.open("x",encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row,ensure_ascii=False)+"\n")
    for variant in ("base","lora"):
        subset=[r for r in rows if r["variant"]==variant]
        passed=sum(r["verification"].get("passed") is True for r in subset)
        statuses=", ".join(r["id"]+":"+r["verification"]["status"] for r in subset)
        print(f"{variant}: {passed}/{len(subset)} passed | {statuses}")
    print("Models were not trained; benchmark outputs stay local.")


if __name__=="__main__":
    main()
