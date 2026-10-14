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

## Model output recovery

The agent now requests Ollama's `format: "json"` response mode with temperature 0. If a model still returns invalid action JSON, the agent makes one corrective retry within the configured step budget. After two consecutive invalid outputs it returns `model_format_error` rather than crashing or inventing an answer. Invalid raw model responses are not saved in the task trace. Tool results and prompts still require trusted-workspace precautions.

The unit tests mock model output. Run the real local Qwen smoke test on macOS:

```bash
git pull --ff-only
python -m unittest discover -s tests -v
josue --workspace . agent "Find the function that sends requests to Ollama. Read the source code before answering and cite the file and function name." --steps 10
```

Expected source: `src/josue/core.py`, function `ollama_chat`. Verify the trace includes a successful read or search result, and do not accept an unverified response as a passing test.

## Search recovery and repetition guard

A `search_text` query is an exact substring search, so multiword phrases can miss valid code. When there are no hits, the tool now searches distinct individual query tokens and returns their paths/lines as fallback evidence. After two identical `list_files`, `read_file`, or `search_text` requests, a third is rejected with `status=stalled`, preserving the trace rather than wasting all configured steps. This is loop protection, not proof of task completion.

Test with a locally installed model:
```bash
git pull --ff-only
python -m unittest discover -s tests -v
josue --workspace . agent "Find where Ollama inference is implemented" --steps 10
```
A correct answer should reference `src/josue/core.py` and `ollama_chat`, with actual supporting search/read results. A `stalled` result is an honest failure, not success. Models can still hallucinate; further grounding checks are needed.
