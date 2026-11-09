# JOSUÉ Local — v0.1 (SOVEREIGN prototype)

Ensayo experimental MLX supervisado: [comandos, límites y recuperación](docs/NULLABILITY_SMOKE.md). Solo se inicia explícitamente con `python -m josue.autopilot.smoke run` tras comprobar el perfil fijo.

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

* **Implemented**: CLI, basic machine diagnostic, local inference via loopback Ollama, authorized workspace file listing/read/atomic write, size limits, SQLite event memory, shallow code repository summarization, a bounded read/search/proposal agent, ten unit tests.
* **Not implemented**: reliable autonomous code edits with test execution, sandboxed shell execution, full PDF/DOCX/XLSX/Image processing, semantic memory, vision, speech, web UI, MLX and llama.cpp adapters.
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

## JOSUÉ Autopilot v0.9

Orquestación local, offline y de solo lectura de fuentes: auditoría de Teacher y
holdouts, análisis de evaluaciones existentes, journals y recuperación. Uso,
política, límites comprobados y pendientes en [docs/AUTOPILOT.md](docs/AUTOPILOT.md).

```sh
source .venv/bin/activate
python -m josue.autopilot audit
python -m josue.autopilot run
python -m josue.autopilot report
```

La tarea explícita `verify --evidence local_mlx_compare_v2_20iters.jsonl` añade
verificación Docker de respuestas guardadas. Requisitos y estado de validación
en [docs/AUTOPILOT_SANDBOX.md](docs/AUTOPILOT_SANDBOX.md).

Los [casos independientes de None/NULL](docs/NULLABILITY_DEVELOPMENT.md) se
comprueban con `python -m josue.autopilot verify-dev`: seis referencias y doce
mutaciones intencionales, separadas de Teacher y sin entrenamiento.

La [propuesta Teacher de nulabilidad](docs/NULLABILITY_TEACHER_PROPOSAL.md) contiene
seis referencias con evidencia real, en un formato separado que los lectores
Teacher/SFT actuales rechazan. Se revisa sin combinar ni entrenar con:

```sh
.venv/bin/python -m josue.autopilot.proposal check --id nullability-teacher-v1
```

El [corpus candidato separado de 56 referencias](docs/NULLABILITY_CORPUS.md) se
comprueba con `python -m josue.autopilot verify-corpus --corpus nullability-corpus-v1`.
No reemplaza el Teacher activo ni habilita entrenamiento.

La [exportación SFT experimental](docs/NULLABILITY_SFT.md) está en
`local_sft_nullability_v1/` (privada y excluida de Git): 45 ejemplos train y 11 valid,
con auditoría por fila. Se comprueba sin entrenar con:

```sh
.venv/bin/python -m josue.autopilot.sft check --id nullability_v1
```

La [auditoría de tokenización](docs/NULLABILITY_TOKEN_AUDIT.md) confirmó un máximo
de 325 tokens en los 56 ejemplos: 512 no corta ninguna respuesta. Se ejecuta sin
pesos ni entrenamiento con `python -m josue.autopilot audit-tokens --export nullability_v1`.

La [revisión de padding/loss](docs/MLX_PADDING_REVIEW.md) usa casos mínimos sin
pesos ni entrenamiento: `python -m josue.autopilot audit-padding`. Distingue
explícitamente el backend NumPy del nativo MLX; el parche candidato no se aplica.

La [corrección local MLX aplicada](docs/MLX_PADDING_APPLIED.md) excluye padding de
la pérdida y rechaza supervisión vacía, con copia original y recibo. Se comprueba
con `python -m josue.autopilot.mlx_patch check`; aún requiere validación nativa.

## JOSUÉ voz: TONY

Modo de voz local: escucha continuamente, despierta al oír **"Tony"**, toma la
petición hasta el silencio y responde con el modelo JOSUÉ entrenado y la voz de
TONY. La hora y la fecha salen del reloj del sistema, y el modelo sabe que
funciona sin internet. Uso, requisitos y límites en [docs/VOICE.md](docs/VOICE.md).

```sh
scripts/tony          # siempre escuchando; di "Tony"
scripts/tony --text   # chat de texto con el mismo modelo, reloj y prompt
scripts/tony-train    # entrenamiento automático de pronunciación, sin conexión
scripts/tony-train --review   # revisa lo aprendido y quita lo que no se sostiene
```
