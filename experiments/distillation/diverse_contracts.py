"""Verify diverse Teacher candidate solutions only in isolated Docker containers.

Python/Java candidate code never executes on host. SQLite checks also run in
container. Docker is defense in depth, NOT a hardened isolation boundary.
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

DATA = Path(__file__).with_name("teacher_diverse_v1.jsonl")
IMAGES = {"python":"python:3.11-alpine","java":"eclipse-temurin:17-jdk","sql":"python:3.11-alpine"}


def fixtures():
    return {row["id"]:row for row in
            (json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines() if line.strip())}


def extract_java_method(text, name):
    """Brace match is sufficient for our authored examples, not arbitrary Java."""
    code = text.strip()
    start = re.search(r"\b"+re.escape(name)+r"\s*\(",code)
    if not start:
        raise ValueError("Required Java method missing")
    brace = code.find("{",start.end())
    if brace<0:
        raise ValueError("Missing method body")
    left = code.rfind("\n",0,start.start())+1
    depth=0
    for index in range(brace,len(code)):
        if code[index]=="{":
            depth+=1
        elif code[index]=="}":
            depth-=1
            if depth==0:
                return code[left:index+1]
    raise ValueError("Unbalanced Java braces")


def build_source(row, answer):
    language=row["language"]
    if language=="python":
        compile(answer,"<teacher-reference>","exec")  # Compile only, never execute.
        return "candidate.py",answer+"\n"+row["contract"]+"\n"
    if language=="java":
        candidate=extract_java_method(answer,row["function"])
        body = """import java.math.*;
import java.time.*;
import java.util.*;
public class Candidate {
METHOD
static void eq(Object actual,Object expected){if(!Objects.equals(actual,expected))throw new AssertionError(actual+" != "+expected);}
static void num(BigDecimal actual,String expected){if(actual.compareTo(new BigDecimal(expected))!=0)throw new AssertionError(actual);}
static void ok(boolean value){if(!value)throw new AssertionError("condition failed");}
public static void main(String[] args) {
Candidate c=new Candidate();
CONTRACT
}
}"""
        return "Candidate.java",body.replace("METHOD",candidate).replace("CONTRACT",row["contract"])
    if language=="sql":
        # SQL used as string data, not executed by the host.
        runner = """import json,sqlite3
payload=json.load(open("/input/fixture.json",encoding="utf-8"))
db=sqlite3.connect(":memory:")
for statement in payload["setup"]:
    db.execute(statement)
query=payload["reference_solution"].strip()
if not query.lower().startswith("select ") or ";" in query.rstrip(";"):
    raise AssertionError("Only one SELECT query is allowed")
result=[list(row) for row in db.execute(query).fetchall()]
assert result==payload["expected"],repr((result,payload["expected"]))
"""
        return "check.py",runner
    raise ValueError("Unsupported language")


def verify(case_id, answer, docker="docker", timeout=60):
    row=fixtures().get(case_id)
    if row is None:
        return {"status":"unsupported","passed":False}
    if shutil.which(docker) is None:
        return {"status":"not_run_no_docker","passed":False}
    try:
        filename, source = build_source(row,answer)
    except (ValueError,SyntaxError) as exc:
        return {"status":"syntax_or_extraction_error","passed":False,"error":str(exc)[:300]}
    with tempfile.TemporaryDirectory(prefix="josue_diverse_") as folder:
        root=Path(folder)
        (root/filename).write_text(source,encoding="utf-8")
        if row["language"]=="sql":
            (root/"fixture.json").write_text(json.dumps({
                "setup":row["setup"],"expected":row["expected"],
                "reference_solution":answer}),encoding="utf-8")
        command = ("cp /input/Candidate.java /work/Candidate.java && "
                   "javac /work/Candidate.java && java -cp /work Candidate"
                   if row["language"]=="java" else
                   "python /input/check.py" if row["language"]=="sql" else
                   "python /input/candidate.py")
        args=[docker,"run","--rm","--pull","never","--network","none","--read-only",
              "--cap-drop","ALL","--security-opt","no-new-privileges",
              "--pids-limit","64","--memory","384m","--cpus","1",
              "--user","65534:65534",
              "--tmpfs","/work:rw,nosuid,mode=1777,size=32m",
              "--mount",f"type=bind,src={folder},dst=/input,readonly",
              "--entrypoint","/bin/sh",IMAGES[row["language"]],"-c",command]
        try:
            process=subprocess.run(args,text=True,capture_output=True,timeout=timeout)
            return {"status":"passed" if process.returncode==0 else "failed",
                    "passed":process.returncode==0,
                    "exit_code":process.returncode,
                    "output":(process.stdout+process.stderr)[-1500:]}
        except subprocess.TimeoutExpired:
            return {"status":"timeout","passed":False}
        except OSError as exc:
            return {"status":"runner_error","passed":False,"error":str(exc)[:300]}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only",choices=["java","python","sql","all"],default="all")
    args=parser.parse_args()
    selected=[row for row in fixtures().values() if args.only in ("all",row["language"])]
    passed=0
    for row in selected:
        result=verify(row["id"],row["reference_solution"])
        print(row["id"],result["status"],result.get("output","")[-200:])
        passed+=result["passed"]
    print(f"{passed}/{len(selected)} passed")
    if passed!=len(selected):
        raise SystemExit(1)


if __name__=="__main__":
    main()
