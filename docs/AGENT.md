# JOSUÉ v0.2 — Bounded local agent

The `agent` command implements a bounded local model/tool loop using the downloaded Ollama model. It is **read-only for source files**; `propose_file` returns a reviewable proposal in JSON, and never writes source files.

Tools: `list_files`, `read_file`, `search_text`, `propose_file`. Model instructions and tool results are processed iteratively with a configurable limit of 1–15 steps (default 8). The model is prompted to emit JSON; small models may fail to follow the format.

## Run

```bash
josue --workspace . agent "Find the Python CLI entry point" --steps 8
josue --workspace . agent "Explain the Ollama integration" --steps 8
PYTHONPATH=src python -m unittest discover -s tests -v
```

To save proposals, select a fresh path **outside** the authorized workspace:

```bash
josue --workspace . agent "Propose a README improvement" --save-proposals "$HOME/josue-proposals.json"
```

## Security and known limitations

This is **not** an OS-level sandbox. Path checks and denied filename patterns do not protect against every secret exposure or prompt injection. Only run on trusted, non-confidential workspaces at this stage. The agent does not execute shell commands, apply patches, run tests, commit changes, or push to GitHub. Its proposed edits must be reviewed independently.

The tests use a mocked language model; they do **not** establish that Qwen 2.5 Coder 3B reliably performs multi-step tool calls or works offline on the user's Mac. The model must already be downloaded locally.
