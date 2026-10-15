"""Fail-closed local Docker verifier for three JOSUÉ refactoring exercises.
No student code runs on the host. Use only a dedicated machine for untrusted code.
"""
import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

IMAGES = {"python": "python:3.11-alpine", "java": "eclipse-temurin:17-jdk"}
PY_TESTS = '''
import unittest
class Contract(unittest.TestCase):
 def test_none(self): self.assertEqual(extract_ids(None), [])
 def test_missing(self): self.assertEqual(extract_ids({}), [])
 def test_ids_none(self): self.assertEqual(extract_ids({"ids":None}), [])
 def test_order(self): self.assertEqual(extract_ids({"ids":[3,1,3,2,1]}), [3,1,2])
 def test_invalid(self): self.assertEqual(extract_ids({"ids":[True,False,0,-5,2,2]}), [2])
 def test_empty(self): self.assertEqual(extract_ids({"ids":[]}), [])
if __name__=="__main__": unittest.main(verbosity=2)
'''
JAVA = {
"java-refactor-01": '''import java.math.*;
import java.util.*;
record Item(int quantity, BigDecimal unitPrice, boolean cancelled) {}
record Order(List<Item> items, boolean vip) {}
public class Candidate {
 METHOD
 static void eq(String n, BigDecimal x, String y) {
  if (x.compareTo(new BigDecimal(y))!=0) throw new AssertionError(n+": "+x);
 }
 public static void main(String[] a) {
  Candidate c = new Candidate();
  eq("null",c.price(null),"0");
  eq("list-null",c.price(new Order(null,false)),"0");
  eq("empty",c.price(new Order(List.of(),true)),"0");
  eq("basic",c.price(new Order(List.of(new Item(2,new BigDecimal("12.50"),false)),false)),"25");
  eq("vip",c.price(new Order(List.of(new Item(2,new BigDecimal("12.50"),false)),true)),"22.50");
  eq("cancel",c.price(new Order(Arrays.asList(null,new Item(3,BigDecimal.TEN,true)),true)),"0");
  eq("negative",c.price(new Order(List.of(new Item(-1,BigDecimal.TEN,false)),false)),"0");
 }
}''',
"java-refactor-03": '''import java.math.*;
import java.time.*;
record Request(String customerId,boolean blocked,Instant expiresAt,BigDecimal amount) {}
public class Candidate {
 METHOD
 static final Instant NOW = Instant.parse("2026-01-01T00:00:00Z");
 static void eq(String n,String x,String y) {
  if(!x.equals(y)) throw new AssertionError(n+": "+x);
 }
 public static void main(String[] a) {
  Candidate c=new Candidate();
  eq("null",c.decide(null,NOW),"INVALID");
  eq("blank",c.decide(new Request(" ",false,null,BigDecimal.TEN),NOW),"INVALID");
  eq("blocked",c.decide(new Request("a",true,null,new BigDecimal("2000")),NOW),"BLOCKED");
  eq("expired",c.decide(new Request("a",false,NOW.minusSeconds(1),new BigDecimal("2000")),NOW),"EXPIRED");
  eq("boundary",c.decide(new Request("a",false,NOW,new BigDecimal("2000")),NOW),"EXPIRED");
  eq("approve",c.decide(new Request("a",false,null,new BigDecimal("1000")),NOW),"APPROVED");
  eq("review",c.decide(new Request("a",false,NOW.plusSeconds(1),new BigDecimal("999")),NOW),"REVIEW");
 }
}'''
}


def unfence(code):
    """Extract one Markdown code fence without truncating multiline code."""
    code = code.strip()
    fence = chr(96) * 3
    expression = (r"(?m)^" + re.escape(fence)
                  + r"[^\r\n]*\r?\n([\s\S]*?)\r?\n"
                  + re.escape(fence) + r"[ \t]*(?=\r?\n|$)")
    match = re.search(expression, code)
    return match.group(1).strip() if match else code

def extract_method(source, method):
    code = unfence(source)
    m = re.search(r"\b(?:BigDecimal|String)\s+" + re.escape(method) + r"\s*\(", code)
    if not m:
        raise ValueError("Required method not found")
    start = code.rfind("\n", 0, m.start()) + 1
    brace = code.find("{", m.end())
    if brace < 0:
        raise ValueError("Missing body")
    depth = 0
    for i in range(brace, len(code)):
        depth += (code[i] == "{") - (code[i] == "}")
        if depth == 0:
            return code[start:i + 1]
    raise ValueError("Unbalanced braces")


def evaluate(case, answer, docker="docker", timeout=45):
    if case.startswith(("java-div-", "python-div-", "sql-div-")):
        module_path = Path(__file__).with_name("diverse_contracts.py")
        spec = importlib.util.spec_from_file_location("josue_diverse_contracts", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.verify(case, answer, docker=docker, timeout=timeout)
    if case.startswith("py-sft-"):
        module_path = Path(__file__).with_name("failure_contracts.py")
        spec = importlib.util.spec_from_file_location("josue_failure_contracts", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.verify(case, answer, docker=docker, timeout=timeout)
    if case.startswith("py-teacher-"):
        module_path = Path(__file__).with_name("expansion_contracts.py")
        spec = importlib.util.spec_from_file_location("josue_expansion_contracts", module_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module.verify(case, answer, docker=docker, timeout=timeout)
    if case not in set(JAVA) | {"python-refactor-02"}:
        return {"status":"unsupported", "passed":False}
    if shutil.which(docker) is None:
        return {"status":"not_run_no_docker", "passed":False}
    language = "python" if case.startswith("python") else "java"
    try:
        if language == "python":
            code = unfence(answer)
            compile(code, "<untrusted>", "exec")  # Syntax only, never execute.
            content = code + "\n" + PY_TESTS
            name, command = "test_case.py", "python /work/test_case.py"
        else:
            method = "price" if case.endswith("01") else "decide"
            content = JAVA[case].replace("METHOD", extract_method(answer, method))
            name, command = "Candidate.java", "javac /work/Candidate.java && java -cp /work Candidate"
    except (SyntaxError, ValueError) as exc:
        return {"status":"syntax_or_extraction_error", "passed":False, "error":str(exc)[:400]}
    with tempfile.TemporaryDirectory(prefix="josue_verification_") as folder:
        Path(folder, name).write_text(content, encoding="utf-8")
        cmd = [docker, "run", "--rm", "--network", "none", "--read-only",
               "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
               "--pids-limit", "64", "--memory", "384m", "--cpus", "1",
               "--user", "65534:65534",
               "--tmpfs", "/work:rw,nosuid,mode=1777,size=32m",
               "--mount", f"type=bind,src={folder},dst=/input,readonly",
               "--entrypoint", "/bin/sh", IMAGES[language], "-c",
               f"cp /input/{name} /work/{name} && {command}"]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
            return {"status":"passed" if p.returncode == 0 else "failed",
                    "passed":p.returncode == 0, "exit_code":p.returncode,
                    "output":(p.stdout + p.stderr)[-2500:]}
        except subprocess.TimeoutExpired:
            return {"status":"timeout", "passed":False}
        except OSError as exc:
            return {"status":"runner_error", "passed":False, "error":str(exc)[:300]}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    rows = [json.loads(line) for line in args.results.read_text().splitlines() if line.strip()]
    with args.output.open("x", encoding="utf-8") as dest:
        for row in rows:
            result = {"id":row["id"], "model":row.get("model"),
                      "verification":evaluate(row["id"],row.get("student_response",""))}
            dest.write(json.dumps(result,ensure_ascii=False)+"\n")
            print(row["id"],result["verification"]["status"])


if __name__ == "__main__":
    main()
