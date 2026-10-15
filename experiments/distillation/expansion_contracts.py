"""Six additional Python Teacher contracts, Docker-only; no host execution."""
import subprocess
import shutil
import tempfile
from pathlib import Path

CONTRACTS = {
"py-teacher-04": """
assert parse_positive_ids(None)==[]
assert parse_positive_ids(['1',' 2 ','02','0','-4','+5',3,True,'3.2','003'])==[1,2,3]
assert parse_positive_ids(['','  ','9','9','１２'])==[9]
""",
"py-teacher-05": """
assert group_active_users(None)=={}
assert group_active_users([{'team':' X ', 'name':' A ', 'active':True},
 {'team':'X','name':'B','active':True},
 {'team':'Y','name':'C','active':1},
 {'team':'Y','name':'C','active':True},
 {'team':'','name':'D','active':True},
 None])=={'X':['A','B'],'Y':['C']}
""",
"py-teacher-06": """
from decimal import Decimal
assert safe_ratio('2','4')==Decimal('0.5')
assert safe_ratio('0.3','0.1')==Decimal('3')
assert safe_ratio('1','0') is None
assert safe_ratio('NaN','1') is None
assert safe_ratio('1','Infinity') is None
assert safe_ratio(None,'3') is None
assert safe_ratio('abc','3') is None
""",
"py-teacher-07": """
assert first_nonempty(None) is None
assert first_nonempty([None,0,'','  ',' apple ','banana'])=='apple'
assert first_nonempty([False,'  ']) is None
values=[' a ','b']; assert first_nonempty(values)=='a' and values==[' a ','b']
""",
"py-teacher-08": """
assert count_events(None)=={}
assert count_events([{'type':' ERROR '},{'type':'error'},{'type':'Info'},
 {'type':''},{'type':None},None,{'type':1}])=={'error':2,'info':1}
assert count_events([{'type':'Straße'},{'type':'STRASSE'}])=={'strasse':2}
""",
"py-teacher-09": """
assert sanitize_filename(None) is None
assert sanitize_filename('   ') is None
assert sanitize_filename('  hello world.txt  ')=='hello_world_txt'
assert sanitize_filename('a__b')=='a_b'
assert sanitize_filename(' /a../b/ ')=='a_b'
assert sanitize_filename('ñ') is None
assert sanitize_filename('ABC-123_z')=='ABC-123_z'
"""
}


def verify(case_id, source, docker="docker", timeout=45):
    """No candidate code is evaluated in the host Python interpreter."""
    if case_id not in CONTRACTS:
        return {"status":"unsupported", "passed":False}
    if shutil.which(docker) is None:
        return {"status":"not_run_no_docker", "passed":False}
    # Keep source intact; Markdown fences may be stripped only when complete.
    code = source.strip()
    fence = chr(96)*3
    if code.startswith(fence):
        import re
        match = re.search(r"(?m)^"+re.escape(fence)+
                          r"[^\r\n]*\r?\n([\s\S]*?)\r?\n"+
                          re.escape(fence)+r"[ \t]*(?=\r?\n|$)",code)
        if match:
            code=match.group(1).strip()
    try:
        compile(code,"<untrusted>","exec")  # Syntax only; never invoke exec.
    except SyntaxError as exc:
        return {"status":"syntax_or_extraction_error","passed":False,"error":str(exc)[:300]}
    with tempfile.TemporaryDirectory(prefix="josue_teacher_") as folder:
        Path(folder,"candidate.py").write_text(code+"\n"+CONTRACTS[case_id],encoding="utf-8")
        args=[docker,"run","--rm","--pull","never","--network","none","--read-only",
              "--cap-drop","ALL","--security-opt","no-new-privileges",
              "--pids-limit","64","--memory","384m","--cpus","1",
              "--user","65534:65534","--tmpfs","/work:rw,nosuid,mode=1777,size=32m",
              "--mount",f"type=bind,src={folder},dst=/input,readonly",
              "--entrypoint","/bin/sh","python:3.11-alpine","-c",
              "cp /input/candidate.py /work/candidate.py && python /work/candidate.py"]
        try:
            result=subprocess.run(args,capture_output=True,text=True,timeout=timeout)
            return {"status":"passed" if result.returncode==0 else "failed",
                    "passed":result.returncode==0,
                    "exit_code":result.returncode,
                    "output":(result.stdout+result.stderr)[-2000:]}
        except subprocess.TimeoutExpired:
            return {"status":"timeout","passed":False}
        except OSError as exc:
            return {"status":"runner_error","passed":False,"error":str(exc)[:300]}
