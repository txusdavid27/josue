"""Private worker entrypoint; invoked exclusively with a fixed argv by the controller."""
import contextlib
import hashlib
import json
from pathlib import Path
import resource
import sys
from .tasks import execute


def main():
    root, task, budget, file_limit, seconds, *extra = sys.argv[1:]
    resource.setrlimit(resource.RLIMIT_FSIZE, (int(file_limit), int(file_limit)))
    resource.setrlimit(resource.RLIMIT_CPU, (int(seconds), int(seconds)))
    try:
        if task in ('audit-tokens','audit-padding'):
            context = json.loads(extra[0])
            diagnostics = Path(context['diagnostics']).resolve()
            if not diagnostics.is_relative_to(Path(root).resolve()/'local_autopilot'):
                raise ValueError('Tokenizer diagnostics must remain in the local journal')
            with diagnostics.open('x',encoding='utf-8') as stream:
                with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
                    if task == 'audit-tokens':
                        from .token_audit import audit_tokens
                        result = audit_tokens(root, int(budget), context['export'])
                    else:
                        from .padding_audit import audit_padding
                        result = audit_padding(root, int(budget))
            raw = diagnostics.read_bytes()
            result['diagnostic_artifact'] = {'path':str(diagnostics.relative_to(Path(root).resolve())),
                                             'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
        elif task in ('verify', 'verify-dev', 'verify-corpus'):
            context = json.loads(extra[0])
            evidence = context.pop('evidence')
            corpus = context.pop('corpus', None)
            if task == 'verify':
                from .verification import verify
                result = verify(root, int(budget), evidence, context)
            elif task == 'verify-corpus':
                from .corpus import verify_corpus
                result = verify_corpus(root, int(budget), corpus, context)
            else:
                from .development import verify_development
                result = verify_development(root, int(budget), context)
        else:
            result = execute(root, task, int(budget))
    except Exception as exc:
        result = {'status': 'failed', 'errors': [f'{type(exc).__name__}: {exc}']}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
