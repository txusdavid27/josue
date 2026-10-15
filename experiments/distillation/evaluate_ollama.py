#!/usr/bin/env python3
"""Local-only Ollama baseline; does not execute untrusted model-generated code."""
import argparse
import json
import re
import time
import urllib.request
from pathlib import Path


def query(model, prompt, timeout):
    payload = json.dumps({
        "model": model,
        "stream": False,
        "options": {"temperature": 0},
        "messages": [
            {"role": "system", "content": "Senior backend developer. Refactor without changing behavior. Output code only, no Markdown fences."},
            {"role": "user", "content": prompt},
        ],
    }).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)["message"]["content"]


def heuristic(row, answer):
    """Non-authoritative quality hints; never claims functional correctness."""
    text = answer.casefold()
    has_function = bool(re.search(r"\b(def extract_ids|price\s*\(|decide\s*\()", answer))
    no_placeholder = not bool(re.search(r"\b(todo|notimplemented|your code here)\b", text))
    if row["language"] == "java":
        signals = ["bigdecimal" in text, "return" in text, "if" in text]
    else:
        signals = ["seen" in text, "continue" in text, "type(" in text]
    return {"function_present": has_function, "no_placeholder": no_placeholder,
            "suggestive_patterns": sum(signals),
            "score_hint_0_to_5": int(has_function) + int(no_placeholder) + sum(signals),
            "warning": "Heuristic only: not a security, equivalence or complexity test."}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", type=Path, default=Path(__file__).with_name("teacher_refactor_3.jsonl"))
    ap.add_argument("--output", type=Path, default=Path("student_results.jsonl"))
    ap.add_argument("--model", default="qwen2.5-coder:3b")
    ap.add_argument("--timeout", type=int, default=180)
    args = ap.parse_args()
    if args.output.exists():
        ap.error(f"Output exists: {args.output}; use a new --output name")
    rows = [json.loads(line) for line in args.dataset.read_text(encoding="utf-8").splitlines() if line.strip()]
    try:
        with args.output.open("x", encoding="utf-8") as fp:
            for row in rows:
                started = time.monotonic()
                try:
                    answer = query(args.model, row["prompt"], args.timeout)
                    result = {"id": row["id"], "status": "ok", "model": args.model,
                              "student_response": answer, "reference_solution": row["reference_solution"],
                              "reasoning_summary": row["reasoning_summary"],
                              "evaluation": heuristic(row, answer),
                              "elapsed_seconds": round(time.monotonic()-started, 2)}
                except Exception as exc:
                    result = {"id": row["id"], "status": "error", "error": f"{type(exc).__name__}: {exc}"}
                fp.write(json.dumps(result, ensure_ascii=False) + "\n")
                fp.flush()
                print(row["id"], result["status"], result.get("evaluation", {}).get("score_hint_0_to_5", "-"))
    except FileExistsError:
        ap.error("Output already exists")
    print(f"Saved: {args.output}")


if __name__ == "__main__":
    main()
