"""Second holdout benchmark: code executes only in resource-constrained Docker.

The six problems are new and MUST NOT be copied into SFT/DPO training data.
Supports the existing holdout interface run_contract(case, answer).
"""
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PY = {
    "py-v2-01": '''
assert delta_counts(None,None)=={}
assert delta_counts([" a ","b","b",None,""],["b","c"," c "])=={"a":-1,"b":-1,"c":2}
assert delta_counts(["x","x"],["x","x"])=={}
assert delta_counts(["A"],["a"])=={"A":-1,"a":1}
''',
    "py-v2-02": '''
a={"x":False,"y":None,"z":0,"q":""}
b={"x":True,"y":17,"z":7,"q":"different"}
assert resolve_precedence(a,"x",b,"f") is False
assert resolve_precedence(a,"y",b,"f")==17
assert resolve_precedence(a,"z",b,"f")==0
assert resolve_precedence(a,"q",b,"f")==""
assert resolve_precedence(None,"missing",None,"fallback")=="fallback"
assert a["y"] is None and b["x"] is True
''',
}
JAVA = {
    "java-v2-03": '''
import java.math.*;
import java.util.*;
public class Candidate {
 METHOD
 static void eq(BigDecimal actual,String expected){
  if(actual.compareTo(new BigDecimal(expected))!=0)throw new AssertionError(actual);
 }
 public static void main(String[] args){
  Candidate c=new Candidate();
  eq(c.invoiceTotal(null,null),"0");
  eq(c.invoiceTotal(Arrays.asList(new BigDecimal("1.10"),null,new BigDecimal("2.20")),null),"3.30");
  eq(c.invoiceTotal(Arrays.asList(new BigDecimal("10.25"),new BigDecimal("-1.05")),new BigDecimal("0.20")),"9.00");
  List<BigDecimal> xs=new ArrayList<>(Arrays.asList(BigDecimal.ONE,null));
  eq(c.invoiceTotal(xs,BigDecimal.ZERO),"1");
  if(xs.size()!=2)throw new AssertionError("mutated");
 }
}''',
    "java-v2-04": '''
import java.math.*;
import java.util.*;
public class Candidate {
 METHOD
 static void eq(String actual,String expected){
  if(!Objects.equals(actual,expected))throw new AssertionError(actual);
 }
 public static void main(String[] args){
  Candidate c=new Candidate();
  eq(c.classifyRetry(503,-1),"INVALID");
  eq(c.classifyRetry(503,3),"STOP");
  eq(c.classifyRetry(429,0),"RETRY");
  eq(c.classifyRetry(500,2),"RETRY");
  eq(c.classifyRetry(599,2),"RETRY");
  eq(c.classifyRetry(600,0),"SKIP");
  eq(c.classifyRetry(404,2),"SKIP");
  eq(c.classifyRetry(200,3),"STOP");
 }
}''',
}
SQL = {
    "sql-v2-05": {
        "setup": [
            "CREATE TABLE refunds(refund_id INTEGER,order_id INTEGER)",
            "CREATE TABLE orders(order_id INTEGER)",
            "INSERT INTO orders VALUES (10),(20)",
            "INSERT INTO refunds VALUES (1,10),(2,99),(2,99),(3,NULL),(4,20)"
        ],
        "expected": [[2],[2],[3]],
    },
    "sql-v2-06": {
        "setup": [
            "CREATE TABLE sales(region TEXT,amount INTEGER)",
            "INSERT INTO sales VALUES ('west',10),('east',20),('west',15),('east',5),('north',-2),('zero',NULL),('south',25),(NULL,200)"
        ],
        "expected": [["east",25],["south",25],["west",25]],
    },
}
IMAGES={"python":"python:3.11-alpine","java":"eclipse-temurin:17-jdk","sql":"python:3.11-alpine"}


def unfence(text):
    text=text.strip()
    match=re.search(r"(?ms)^\x60{3}[^\r\n]*\r?\n(.*?)\r?\n\x60{3}\s*$",text)
    return match.group(1).strip() if match else text


def java_method(source,name):
    source=unfence(source)
    match=re.search(r"\b"+re.escape(name)+r"\s*\(",source)
    if not match:
        raise ValueError("Required method absent")
    brace=source.find("{",match.end())
    if brace<0:
        raise ValueError("Missing method body")
    start=source.rfind("\n",0,match.start())+1
    depth=0
    for i in range(brace,len(source)):
        if source[i]=="{":depth+=1
        elif source[i]=="}":
            depth-=1
            if depth==0:
                return source[start:i+1]
    raise ValueError("Unbalanced braces")


def run_contract(case,answer,docker="docker",timeout=60):
    name=case.get("id","")
    if name in PY:language="python"
    elif name in JAVA:language="java"
    elif name in SQL:language="sql"
    else:return {"status":"unsupported","passed":False}
    if shutil.which(docker) is None:
        return {"status":"not_run_no_docker","passed":False}
    try:
        code=unfence(answer)
        if language=="python":
            compile(code,"<untrusted>","exec")  # Syntax only
            filename="Candidate.py"
            source=code+"\n"+PY[name]
            command="python /input/Candidate.py"
        elif language=="java":
            filename="Candidate.java"
            source=JAVA[name].replace("METHOD",java_method(code,case["function"]))
            command=("cp /input/Candidate.java /work/Candidate.java && "
                     "javac /work/Candidate.java && java -cp /work Candidate")
        else:
            filename="check.py"
            source='''import json,sqlite3
fixture=json.load(open("/input/fixture.json",encoding="utf-8"))
db=sqlite3.connect(":memory:")
for statement in fixture["setup"]:
    db.execute(statement)
query=fixture["query"].strip()
if not query.casefold().startswith("select ") or ";" in query.rstrip(";"):
    raise AssertionError("Expected one SELECT statement")
actual=[list(x) for x in db.execute(query).fetchall()]
assert actual==fixture["expected"],repr(actual)
'''
            command="python /input/check.py"
    except (SyntaxError,ValueError,KeyError) as exc:
        return {"status":"syntax_or_extraction_error","passed":False,"error":str(exc)[:300]}
    with tempfile.TemporaryDirectory(prefix="josue_holdout_v2_") as folder:
        root=Path(folder)
        (root/filename).write_text(source,encoding="utf-8")
        if language=="sql":
            (root/"fixture.json").write_text(json.dumps({
                **SQL[name],"query":code}),encoding="utf-8")
        cmd=[docker,"run","--rm","--pull","never","--network","none",
             "--read-only","--cap-drop","ALL","--security-opt","no-new-privileges",
             "--pids-limit","64","--memory","384m","--cpus","1",
             "--user","65534:65534","--tmpfs","/work:rw,nosuid,mode=1777,size=32m",
             "--mount",f"type=bind,src={folder},dst=/input,readonly",
             "--entrypoint","/bin/sh",IMAGES[language],"-c",command]
        try:
            result=subprocess.run(cmd,capture_output=True,text=True,timeout=timeout)
            return {"status":"passed" if result.returncode==0 else "failed",
                    "passed":result.returncode==0,"exit_code":result.returncode,
                    "output":(result.stdout+result.stderr)[-1800:]}
        except subprocess.TimeoutExpired:
            return {"status":"timeout","passed":False}
        except OSError as exc:
            return {"status":"runner_error","passed":False,"error":str(exc)[:300]}
