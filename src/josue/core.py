"""Local-only tools and inference. No external Python packages required."""
from __future__ import annotations
import json
import os
import sqlite3
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

DEFAULT_MODEL = "qwen2.5-coder:3b"
DEFAULT_URL = "http://127.0.0.1:11434"
MAX_FILE_BYTES = 300_000

class Workspace:
    def __init__(self, root: str | Path):
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError("Workspace must be a directory")

    def resolve(self, relative: str) -> Path:
        if Path(relative).is_absolute():
            raise PermissionError("Use paths relative to the authorized workspace")
        path = (self.root / relative).resolve()
        if not path.is_relative_to(self.root):
            raise PermissionError("Path escapes the authorized workspace")
        return path

    def read(self, relative: str) -> str:
        path = self.resolve(relative)
        if not path.is_file():
            raise FileNotFoundError(relative)
        if path.stat().st_size > MAX_FILE_BYTES:
            raise ValueError("File exceeds safe size limit")
        return path.read_text(encoding="utf-8")

    def list(self, limit: int = 100) -> list[str]:
        results = []
        for p in self.root.rglob("*"):
            if len(results) >= limit:
                break
            if any(x in {".git", ".venv", "node_modules", "__pycache__"} for x in p.relative_to(self.root).parts):
                continue
            if p.is_file():
                results.append(str(p.relative_to(self.root)))
        return sorted(results)

    def write(self, relative: str, content: str, *, overwrite: bool = False) -> Path:
        path = self.resolve(relative)
        if path.exists() and not overwrite:
            raise FileExistsError("Overwrite prohibited without explicit authorization")
        if not path.parent.is_dir():
            raise FileNotFoundError("Parent directory must exist")
        # Atomic replacement; never follow final-path symlinks.
        if path.is_symlink():
            raise PermissionError("Refusing to write through a symlink")
        import tempfile
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as tmp:
            tmp.write(content)
            temp = Path(tmp.name)
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        return path

class Memory:
    def __init__(self, path: str | Path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, ts TEXT NOT NULL, kind TEXT NOT NULL, detail TEXT NOT NULL)")

    def record(self, kind: str, detail: str) -> None:
        with sqlite3.connect(self.path) as db:
            db.execute("INSERT INTO events(ts,kind,detail) VALUES(?,?,?)", (datetime.now(timezone.utc).isoformat(), kind, detail[:10000]))

    def recent(self, limit: int = 15) -> list[dict]:
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT id,ts,kind,detail FROM events ORDER BY id DESC LIMIT ?", (min(limit, 100),)).fetchall()
        return [dict(zip(("id", "ts", "kind", "detail"), r)) for r in rows]

def ollama_chat(prompt: str, *, model: str = DEFAULT_MODEL, url: str = DEFAULT_URL, timeout: int = 180, json_mode: bool = False) -> str:
    # Fixed localhost endpoint: no arbitrary outbound URL from commands.
    if url not in {DEFAULT_URL, "http://localhost:11434"}:
        raise ValueError("Only loopback Ollama is supported in offline mode")
    payload = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "stream": False}).encode()
    if json_mode:
        body = json.loads(payload)
        body["format"] = "json"
        body["options"] = {"temperature": 0}
        payload = json.dumps(body).encode()
    req = urllib.request.Request(url + "/api/chat", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.load(response)["message"]["content"]

def ollama_models(url: str = DEFAULT_URL) -> list[str]:
    with urllib.request.urlopen(url + "/api/tags", timeout=3) as resp:
        return [m["name"] for m in json.load(resp).get("models", [])]
