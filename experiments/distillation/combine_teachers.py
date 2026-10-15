"""Combine versioned Teacher JSONL sets without overwriting originals."""
import argparse
import json
from pathlib import Path


def combine(paths):
    rows, ids = [], set()
    for path in paths:
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            obj=json.loads(line)
            for field in ("id", "prompt", "reference_solution"):
                if not isinstance(obj.get(field), str) or not obj[field].strip():
                    raise ValueError(f"{path}:{number}: missing {field}")
            if obj["id"] in ids:
                raise ValueError(f"Duplicate teacher ID: {obj['id']}")
            ids.add(obj["id"])
            rows.append(obj)
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--inputs", nargs="+", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args=p.parse_args()
    if args.output.exists():
        p.error("Output already exists")
    all_rows=combine(args.inputs)
    with args.output.open("x",encoding="utf-8") as dest:
        for row in all_rows:
            dest.write(json.dumps(row,ensure_ascii=False)+"\n")
    print(f"Combined {len(all_rows)} teacher examples at {args.output}")


if __name__=="__main__":
    main()
