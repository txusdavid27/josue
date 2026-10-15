"""Evaluate holdout problems with local Ollama and isolated Docker tests.

Never runs model-produced code in the host interpreter. Requires Docker images
cached locally; network is disabled for every candidate execution.
"""
import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("josue_verify", ROOT / "verify_refactors.py")
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)

PY_CONTRACTS = {
"py-bench-01": '''
assert normalize_tags(None)==[]
assert normalize_tags([" Foo ","foo","BAR",None,1," ","bar"])==["foo","bar"]
assert normalize_tags(["STRASSE","Straße"])==["strasse"]
data=[" a ","b"]; assert normalize_tags(data)==["a","b"] and data==[" a ","b"]
''',
"py-bench-02": '''
assert merge_ranges(None)==[]
assert merge_ranges([])==[]
assert merge_ranges([(5,7),(1,2),(3,4),(9,9)])==[(1,7),(9,9)]
assert merge_ranges([(2,3),(1,8),(10,11),(11,12)])==[(1,8),(10,12)]
xs=[(4,5),(1,2)]; merge_ranges(xs); assert xs==[(4,5),(1,2)]
''',
"py-bench-03": '''
assert page_slice(None,1,3)==[]
assert page_slice(list(range(8)),1,3)==[0,1,2]
assert page_slice(list(range(8)),3,3)==[6,7]
assert page_slice([1,2],5,2)==[]
assert page_slice([1,2],True,1)==[]
assert page_slice([1,2],1,False)==[]
assert page_slice([1,2],0,2)==[]
assert page_slice([1,2],1.0,2)==[]
''',
"py-bench-04": '''
from decimal import Decimal
assert summarize_amounts(None)=={}
assert summarize_amounts([])=={}
actual=summarize_amounts([
 {"category":"a","amount":"0.10"},{"category":"a","amount":"0.20"},
 {"category":"b","amount":"-2.50"},{"category":"","amount":"9"},
 {"category":"a","amount":"NaN"},{"category":"a","amount":"Infinity"},
 {"category":"a","amount":"bad"},None])
assert actual=={"a":Decimal("0.30"),"b":Decimal("-2.50")},repr(actual)
''',
}
JAVA_CONTRACTS = {
"java-bench-05": '''import java.util.*;
public class Candidate {
 METHOD
 static void eq(String a,String b) {if (!Objects.equals(a,b)) throw new AssertionError(a+" != "+b);}
 public static void main(String[] args) {
  Candidate c=new Candidate();
  eq(c.normalizeCode(null),"UNKNOWN");
  eq(c.normalizeCode("  ab-12 "),"AB-12");
  eq(c.normalizeCode(" "), "UNKNOWN");
  eq(c.normalizeCode("ß"),"SS");
  eq(c.normalizeCode(" tEst "),"TEST");
 }
}''',
"java-bench-06": '''import java.math.*;
public class Candidate {
 METHOD
 static void eq(BigDecimal a,String b) {if(a.compareTo(new BigDecimal(b))!=0)throw new AssertionError(a.toString());}
 public static void main(String[] args) {
  Candidate c=new Candidate();
  eq(c.shippingFee(new BigDecimal("99.99"),false),"9.99");
  eq(c.shippingFee(new BigDecimal("100.00"),false),"0");
  eq(c.shippingFee(BigDecimal.ZERO,true),"0");
  eq(c.shippingFee(BigDecimal.ZERO,false),"9.99");
  try{c.shippingFee(null,false);throw new AssertionError("null accepted");}
    catch(IllegalArgumentException expected){}
  try{c.shippingFee(new BigDecimal("-0.01"),true);throw new AssertionError("negative accepted");}
    catch(IllegalArgumentException expected){}
 }
}''',
}


def request_ollama(model, prompt, timeout=180):
    payload = {"model":model, "stream":False, "options":{"temperature":0},
               "messages":[{"role":"system","content":
                   "Produce only code, no Markdown or prose. Respect exact signatures and constraints."},
                   {"role":"user","content":prompt}]}
    req = urllib.request.Request("http://127.0.0.1:11434/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type":"application/json"}, method="POST")
    with urllib.request.urlopen(req,timeout=timeout) as response:
        return json.load(response)["message"]["content"]


def run_contract(case, answer, docker="docker", timeout=60):
    language = case["language"]
    case_id = case["id"]
    if case_id not in PY_CONTRACTS and case_id not in JAVA_CONTRACTS:
        return {"status":"unsupported", "passed":False}
    if not shutil.which(docker):
        return {"status":"not_run_no_docker","passed":False}
    try:
        if language == "python":
            code = verify.unfence(answer)
            compile(code, "<untrusted>", "exec")  # syntax parsing ONLY
            file_name = "Candidate.py"
            source = code + "\n" + PY_CONTRACTS[case_id]
            cmd = "python /work/Candidate.py"
        elif language == "java":
            name = case["function"]
            method = verify.extract_method(answer, name)
            source = JAVA_CONTRACTS[case_id].replace("METHOD", method)
            file_name = "Candidate.java"
            cmd = "javac /work/Candidate.java && java -cp /work Candidate"
        else:
            return {"status":"unsupported","passed":False}
    except (SyntaxError, ValueError) as exc:
        return {"status":"syntax_or_extraction_error","passed":False,"error":str(exc)[:300]}
    with tempfile.TemporaryDirectory(prefix="josue_holdout_") as folder:
        Path(folder, file_name).write_text(source,encoding="utf-8")
        image = verify.IMAGES[language]
        args = [docker,"run","--rm","--pull","never","--network","none",
            "--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
            "--pids-limit","64","--memory","384m","--cpus","1",
            "--user","65534:65534","--tmpfs","/work:rw,nosuid,mode=1777,size=32m",
            "--mount",f"type=bind,src={folder},dst=/input,readonly",
            "--entrypoint","/bin/sh",image,"-c",
            f"cp /input/{file_name} /work/{file_name} && {cmd}"]
        try:
            result = subprocess.run(args,capture_output=True,text=True,timeout=timeout)
            return {"status":"passed" if result.returncode==0 else "failed",
                    "passed":result.returncode==0,"exit_code":result.returncode,
                    "output":(result.stdout+result.stderr)[-2200:]}
        except subprocess.TimeoutExpired:
            return {"status":"timeout","passed":False}
        except OSError as exc:
            return {"status":"runner_error","passed":False,"error":str(exc)[:300]}


def evaluate_cases(cases, model, infer=request_ollama, run=run_contract):
    rows=[]
    for case in cases:
        started=time.monotonic()
        try:
            answer=infer(model,case["prompt"])
            verification=run(case,answer)
            rows.append({"id":case["id"],"model":model,
                "response":answer,"verification":verification,
                "elapsed_seconds":round(time.monotonic()-started,2)})
        except (urllib.error.URLError,TimeoutError,KeyError,ValueError) as exc:
            rows.append({"id":case["id"],"model":model,
                "verification":{"status":"inference_error","passed":False,
                                "error":str(exc)[:250]}})
    return rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset",type=Path,
                   default=ROOT/"benchmark_holdout_v1.jsonl")
    p.add_argument("--model",default="qwen2.5-coder:3b")
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    cases=[json.loads(x) for x in args.dataset.read_text(encoding="utf-8").splitlines() if x.strip()]
    ids=[x["id"] for x in cases]
    if len(ids)!=len(set(ids)) or not cases:
        p.error("Dataset empty or contains duplicate IDs")
    results=evaluate_cases(cases,args.model)
    with args.output.open("x",encoding="utf-8") as fp:
        for x in results:
            fp.write(json.dumps(x,ensure_ascii=False)+"\n")
    for row in results:
        print(row["id"],row["verification"]["status"])
    passed=sum(x["verification"]["passed"] for x in results)
    print(f"Passed {passed}/{len(results)}; nonexecuted cases are not passing.")


if __name__=="__main__":
    main()
