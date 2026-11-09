"""Build container inputs using the existing, trusted holdout contracts.

Only fixed project modules are imported, never modules from an audited --root.
Candidate text is written as data; no eval/exec/compile or subprocess on the host.
"""
import hashlib
import importlib.util
import json
from functools import lru_cache
from pathlib import Path

CONTRACT_ROOT = Path(__file__).resolve().parents[3] / 'experiments' / 'distillation'
IMAGES = {'python': 'python:3.11-alpine', 'java': 'eclipse-temurin:17-jdk',
          'sql': 'python:3.11-alpine'}

COMMANDS = {'python': 'python -B /input/Candidate.py',
            'java': 'cp /input/Candidate.java /work/Candidate.java && '
                    'javac /work/Candidate.java && java -cp /work Candidate',
            'sql': 'python -B /input/check.py'}


@lru_cache(maxsize=1)
def modules():
    loaded = []
    for name in ('evaluate_holdout', 'holdout_v2_contracts'):
        path = CONTRACT_ROOT / (name + '.py')
        if path.is_symlink():
            raise ValueError('Symlink contract module forbidden')
        spec = importlib.util.spec_from_file_location('autopilot_' + name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        loaded.append(module)
    return loaded


def bundle(case, answer):
    if not isinstance(answer, str) or not answer.strip() or len(answer.encode()) > 65536:
        raise ValueError('Candidate must be a nonempty string of at most 64 KiB')
    v1, v2 = modules()
    name = case['id']
    files = {}
    if name in v1.PY_CONTRACTS:
        language = 'python'
        files['Candidate.py'] = v1.verify.unfence(answer) + '\n' + v1.PY_CONTRACTS[name]
    elif name in v2.PY:
        language = 'python'
        files['Candidate.py'] = v2.unfence(answer) + '\n' + v2.PY[name]
    elif name in v1.JAVA_CONTRACTS:
        language = 'java'
        method = v1.verify.extract_method(answer, case['function'])
        files['Candidate.java'] = v1.JAVA_CONTRACTS[name].replace('METHOD', method)
    elif name in v2.JAVA:
        language = 'java'
        method = v2.java_method(answer, case['function'])
        files['Candidate.java'] = v2.JAVA[name].replace('METHOD', method)
    elif name in v2.SQL:
        language = 'sql'
        files['fixture.json'] = json.dumps({**v2.SQL[name], 'query': v2.unfence(answer)})
        files['check.py'] = '''import json,sqlite3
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
    else:
        raise ValueError('Unsupported contract ID')
    if case.get('language') != language:
        raise ValueError('Contract language mismatch')
    # Shell text is a fixed command, never interpolated from a candidate or model.
    contract_files = ('evaluate_holdout.py', 'holdout_v2_contracts.py', 'verify_refactors.py')
    hashes = {p: hashlib.sha256((CONTRACT_ROOT / p).read_bytes()).hexdigest() for p in contract_files}
    return {'language': language, 'image': IMAGES[language], 'command': COMMANDS[language],
            'files': files, 'contract_sha256': hashes}
