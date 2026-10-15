"""Build *candidate* DPO pairs only when reference passes executable contracts.

Run locally with Docker. This does not train a model or certify security.
"""
import argparse
import importlib.util
import json
from pathlib import Path

VERIFIER_PATH = Path(__file__).with_name("verify_refactors.py")
spec = importlib.util.spec_from_file_location("josue_verify_refactors", VERIFIER_PATH)
verifier = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verifier)
REJECT_STATUSES = {"failed", "syntax_or_extraction_error"}


def build_pairs(teacher_rows, student_rows, check=verifier.evaluate):
    students = {row["id"]: row for row in student_rows}
    pairs, audit = [], []
    for teacher in teacher_rows:
        case = teacher["id"]
        student = students.get(case)
        if not student or not student.get("student_response"):
            audit.append({"id":case, "status":"missing_student"})
            continue
        preferred = teacher.get("reference_solution", "")
        if not preferred or not teacher.get("prompt"):
            audit.append({"id":case, "status":"missing_teacher"})
            continue
        teacher_check = check(case, preferred)
        rejected_check = check(case, student["student_response"])
        valid_teacher = teacher_check.get("status") == "passed" and teacher_check.get("passed") is True
        invalid_student = (rejected_check.get("status") in REJECT_STATUSES
                           and rejected_check.get("passed") is False)
        if valid_teacher and invalid_student:
            pairs.append({
                "id":case, "prompt":teacher["prompt"], "chosen":preferred,
                "rejected":student["student_response"],
                "metadata":{
                    "student_model":student.get("model"),
                    "teacher_validation":teacher_check["status"],
                    "student_validation":rejected_check["status"],
                    "label_kind":"contract_test_candidate",
                    "review_required":True,
                },
            })
            audit.append({"id":case, "status":"candidate_pair",
                          "teacher":teacher_check["status"],
                          "student":rejected_check["status"]})
        else:
            audit.append({"id":case, "status":"excluded",
                          "teacher":teacher_check.get("status"),
                          "student":rejected_check.get("status")})
    return pairs, audit


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()
            if line.strip()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--teacher", type=Path, required=True)
    parser.add_argument("--student", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    args = parser.parse_args()
    if args.output == args.audit:
        parser.error("--output and --audit must be different")
    if args.output.exists() or args.audit.exists():
        parser.error("Output files must not already exist")
    pairs, audit = build_pairs(read_jsonl(args.teacher), read_jsonl(args.student))
    # Data stay local. Fail closed when Docker is unavailable; the audit explains why.
    with args.output.open("x", encoding="utf-8") as file:
        for row in pairs:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    with args.audit.open("x", encoding="utf-8") as file:
        for row in audit:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"Candidate pairs: {len(pairs)} / {len(audit)}. Human review required.")
    for row in audit:
        print(row["id"], row["status"], row.get("teacher", ""), row.get("student", ""))


if __name__ == "__main__":
    main()
