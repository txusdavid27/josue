"""JOSUÉ CLI. No autonomous shell execution is enabled in the initial version."""
import argparse
import json
import platform
import shutil
import sys
from pathlib import Path
from .core import Workspace, Memory, ollama_chat, ollama_models, DEFAULT_MODEL
from .agent import Agent

def main():
    p = argparse.ArgumentParser(prog="josue", description="JOSUÉ Local v0.2")
    p.add_argument("--workspace", default=".", help="Authorized working directory")
    p.add_argument("--memory", default="~/.josue/memory.sqlite3")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor")
    sub.add_parser("models")
    sub.add_parser("list")
    sub.add_parser("history")
    agent = sub.add_parser("agent", help="Bounded local agent; read-only execution, proposals only")
    agent.add_argument("task", nargs="+")
    agent.add_argument("--model", default=DEFAULT_MODEL)
    agent.add_argument("--steps", type=int, default=8)
    agent.add_argument("--save-proposals", help="Write proposals to JSON outside workspace")
    ask = sub.add_parser("ask"); ask.add_argument("prompt", nargs="+"); ask.add_argument("--model", default=DEFAULT_MODEL)
    read = sub.add_parser("read"); read.add_argument("path")
    analyze = sub.add_parser("analyze"); analyze.add_argument("question", nargs="?", default="Summarize the architecture and main modules"); analyze.add_argument("--model", default=DEFAULT_MODEL)
    write = sub.add_parser("write"); write.add_argument("path"); write.add_argument("--text", required=True); write.add_argument("--overwrite", action="store_true")
    args = p.parse_args()
    if args.command == "doctor":
        print(json.dumps({"system": platform.platform(), "architecture": platform.machine(), "python": sys.version.split()[0], "ollama_executable": shutil.which("ollama"), "workspace": str(Path(args.workspace).expanduser().resolve()), "offline": "No public API calls; Ollama is loopback only"}, indent=2)); return
    if args.command == "models":
        try: print("\n".join(ollama_models()) or "No downloaded models")
        except Exception as e: print(f"Ollama unavailable: {e}", file=sys.stderr); sys.exit(2)
        return
    ws = Workspace(args.workspace)
    db = Memory(args.memory)
    if args.command == "list": print("\n".join(ws.list())); return
    if args.command == "history": print(json.dumps(db.recent(), indent=2, ensure_ascii=False)); return
    if args.command == "read":
        content = ws.read(args.path); db.record("read", args.path); print(content); return
    if args.command == "write":
        ws.write(args.path, args.text, overwrite=args.overwrite)
        db.record("write", args.path); print(f"Wrote {args.path}"); return
    if args.command == "agent":
        try:
            result = Agent(ws, model=args.model, max_steps=args.steps).run(" ".join(args.task))
            if args.save_proposals:
                dest = Path(args.save_proposals).expanduser().resolve()
                if dest.is_relative_to(ws.root):
                    raise PermissionError("Proposal JSON must be saved outside the source workspace")
                if dest.exists():
                    raise FileExistsError("Proposal file already exists")
                dest.write_text(json.dumps(result["proposals"], ensure_ascii=False, indent=2), encoding="utf-8")
            db.record("agent", f"status={result['status']}; task={' '.join(args.task)[:300]}; tools={[x['tool'] for x in result['trace']]}")
            print(json.dumps(result, ensure_ascii=False, indent=2))
        except Exception as exc:
            print(f"Agent failed: {exc}", file=sys.stderr)
            sys.exit(2)
        return
    if args.command == "ask": prompt = " ".join(args.prompt)
    elif args.command == "analyze":
        paths = ws.list(60)
        snippets = []
        for relative in paths:
            if Path(relative).suffix.lower() in {".py", ".java", ".js", ".ts", ".md", ".toml", ".json", ".yaml", ".yml"}:
                try: snippets.append(f"\nFILE: {relative}\n{ws.read(relative)[:4000]}")
                except (OSError, UnicodeError, ValueError): continue
            if sum(map(len, snippets)) > 23000: break
        prompt = f"Question: {args.question}\nOnly claim what is supported by these files; cite paths.\n" + "\n".join(snippets)
    else: raise AssertionError("Unexpected command")
    try:
        result = ollama_chat(prompt, model=args.model)
        print(result)
        db.record(args.command, f"model={args.model}; prompt={prompt[:600]}; response={result[:1000]}")
    except Exception as e:
        print(f"Local inference failed: {e}. Start Ollama and download the specified model.", file=sys.stderr)
        sys.exit(2)

if __name__ == "__main__": main()
