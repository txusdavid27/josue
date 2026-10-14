# JOSUÉ Local — v0.1 (SOVEREIGN prototype)

A real, minimal, offline-first local CLI built from the attached SOVEREIGN specification. **This is not yet a full autonomous/multimodal JOSUÉ.** No remote APIs or cloud services are used by the app. Model inference requires a separately installed, running Ollama service and downloaded model.

## Install on Apple Silicon Mac

Prerequisites: Python >=3.10, Ollama installed from its official website, compatible macOS. In a terminal:

```bash
cd josue-local
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --no-build-isolation -e .
ollama pull qwen2.5-coder:3b  # requires internet once
ollama serve                 # only if Ollama is not already running
```

`pip install --no-build-isolation -e .` needs an existing compatible setuptools install. If unavailable, use `PYTHONPATH=src python -m josue.cli ...` without installation or download dependencies before disconnecting. This repository's Python runtime uses **only the standard library**.

## Verify

```bash
josue doctor
josue models
josue --workspace . list
josue --workspace . read README.md
josue ask "Write a Python function that reverses a string"
josue --workspace . analyze "What does this repository do?"
josue --memory ~/.josue/memory.sqlite3 history
python -m unittest discover -s tests -v
```

If `josue` is unavailable, run `PYTHONPATH=src python -m josue.cli` instead.

## Offline acceptance test

1. Download Ollama and the model while online.
2. Disconnect Wi-Fi / Ethernet.
3. Run `josue models`, `josue ask "Hola, responde en español"`, and `josue --workspace . read README.md`.
4. Check `josue history`. All content remains local. Ollama uses `127.0.0.1:11434` only.

## Current boundaries

* **Implemented**: CLI, basic machine diagnostic, local inference via loopback Ollama, authorized workspace file listing/read/atomic write, size limits, SQLite event memory, shallow code repository summarization, five unit tests.
* **Not implemented**: independent autonomous agent loop, multi-tool model calls, reliable code changes with test execution, sandboxed shell execution, full PDF/DOCX/XLSX/Image processing, semantic memory, vision, speech, web UI, MLX and llama.cpp adapters.
* `write` is an explicit CLI action and is **not** a model-controlled tool. Back up your work. The `--overwrite` flag is deliberate authorization. Path-based restrictions are **not** an operating-system sandbox; avoid exposing the CLI to untrusted users.
* Repository analysis uses limited textual samples, not whole-project comprehension. Small models can hallucinate; verify their claims.

## Privacy and license

All application source in this scaffold is intended for use under MIT (`LICENSE`). Model weights and other tools have their **own** independent licenses. Check the exact model's distribution/license and any applicable usage restrictions before redistribution. Inference is local, but installing or updating dependencies requires a download. No telemetry is implemented.

See `docs/ROADMAP.md` for next stages.


## JOSUÉ v0.2: bounded local agent

Run a small, **read-only** tool-using agent from the terminal:

```bash
josue --workspace . agent "Find the program entry point and explain its responsibilities" --steps 8
PYTHONPATH=src python -m unittest discover -s tests -v
```

Agent tools list files, read files, search text and **propose** file contents. A proposal does not change source files. v0.2 cannot execute commands, patch code, run tests autonomously, or process PDF/images. See [docs/AGENT.md](docs/AGENT.md).

The Python tests use mocked model responses; actual Qwen tool-calling reliability on macOS requires separate verification. When updating a local clone with Git, review the diff and run the tests before merging the PR. The SQLite memory database at `~/.josue/memory.sqlite3` is outside the repository and is not changed by this PR.
