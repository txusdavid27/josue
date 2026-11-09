# JOSUÉ voice mode (nickname TONY)

Keyboard-only `--text` now uses the project Python without importing audio dependencies. `--text --speak` checks synthesis dependencies; microphone mode checks the complete audio stack. An explicit `TONY_PYTHON` is respected. When the default Python lacks audio dependencies, the launcher tries `/usr/bin/python3`, whose existing Python 3.9 environment was verified on this Mac. `--help` never starts a model server.

For the optional installed OpenJarvis backend use `scripts/tony-openjarvis --text`. No reinstall is needed for the launcher fix. See [native API and launcher QA](OPENJARVIS_TEXT_FIX_QA.md).

TONY is JOSUÉ's voice interface: an always-on microphone that wakes up when it
hears **"Tony"**, captures the request until you stop talking, answers with the
trained JOSUÉ model and speaks with TONY's voice. Everything runs locally.

TONY stands for *Technically Overqualified, Naturally Yours*.

## Start

```sh
scripts/tony                 # always listening; say "Tony"
scripts/tony --text          # keyboard chat with the same model, clock and prompt
scripts/tony --text --speak  # keyboard chat, answers spoken aloud
scripts/tony --verbose       # also show speech that did not contain "Tony"
scripts/tony --backend ollama --model qwen2.5-coder:3b   # use Ollama instead of MLX
```

`scripts/tony` starts `mlx_lm.server` from `.venv-training` on `127.0.0.1:8765`
with `local_models/qwen2.5-coder-3b-4bit` and the adapter
`local_adapters/josue-v08-20iters`, then stops it on exit. Overrides:
`TONY_ADAPTER`, `TONY_MODEL`, `TONY_MLX_PORT`, `TONY_PYTHON`, `TONY_VOICE_DIR`.

## How a conversation works

| You say | TONY does |
| --- | --- |
| Anything without "Tony" | Ignores it. Nothing is answered or stored. |
| "Tony, ¿qué hora es?" | Answers right away from the system clock. |
| "¡Tony!" and a pause | Says "¿Sí, señor?" and listens until you go silent. |
| A new question within 6 s of his answer | Answers it without needing "Tony". |
| "Gracias" / "Eso es todo" | Says "Quedo atento." and goes back to sleep. |
| Silence for 6 s after an answer | Goes back to sleep and forgets that conversation. |
| "Tony, una pregunta" / "Tony, oye" | Says "Dígame." and listens. |
| "Tony, apágate" | Says goodbye and exits. |

The microphone is muted while TONY speaks, so he cannot wake himself up.
`--silence` sets how long a pause ends a request (default 0.9 s), and
`--follow-up 0` disables listening without the wake word.

## How TONY speaks without cutting off

Measured on an M3 (16 GB), XTTS needs about 0.8 to 1.0 s of compute per second
of audio, and much more when the language model uses the GPU at the same time.
Streaming XTTS in chunks was slower still (about 1.15) and cut words in half.
Voice mode therefore:

1. Plays a pre-recorded confirmation ("Entendido, señor.") the moment the
   request is understood.
2. Lets the model write the whole answer first (1 to 3 s), so the model and
   XTTS never share the GPU.
3. Splits the answer at natural points (sentences, commas, never inside a word
   or after "de", "la"...) and synthesizes each fragment whole.
4. Computes how many fragments must be ready before playback so the rest always
   arrives in time (`josue/voice/schedule.py`). The only pause is after the
   confirmation; if it passes 3.5 s TONY says "Permítame un instante."
5. Trims silence and re-synthesizes fragments where XTTS produced babble.

Measured in simulation with real models: no pauses inside answers; silence after
the confirmation from about 1 s (short answers) to 4.5 s (long explanations).

## Pronunciation: symbols, jargon and automatic training

Text is rewritten before speaking: numbers, times, dates (28/10/2026), "5pm",
percentages, currencies, ordinals (1º), Roman centuries (siglo XIX), units
(km/h), e-mails, web addresses, hashtags, abbreviations (p. ej., EE. UU., Dr.)
and the editable dictionary `local_voice/tony_pronunciacion.json`.

`scripts/tony-train` improves that dictionary automatically, offline:

```sh
scripts/tony-train --hours 8     # overnight; Ctrl+C stops it safely
scripts/tony-train --no-generate # only the built-in corpus, no model server
scripts/tony-train --review      # re-test learned spellings, drop the weak ones
```

It makes TONY say sentences from `src/josue/voice/corpus_es.txt` plus new ones
written by the local JOSUÉ model, transcribes them with Whisper and counts the
misheard words. Foreign-looking words (jargon, English, acronyms) that fail 3 or
more times are tried with alternative spellings, 4 times each; a spelling is
saved only if Whisper understands it at least 75% of the time and at least 50
points better than the original. Respellings never change digits.

The first overnight run (8 h, 6,275 fragments) used a weaker rule (1 failure,
2 tries) and saved about 90 spellings, many of them noise ("100m" -> "10m",
invented words from generated sentences). Its overall word error rate did not
move (19.0% -> 18.7% on the built-in corpus): most errors are short Spanish
words, numbers and symbols, which a spelling dictionary cannot fix.
`--review` re-tests those entries with the strict rule (backup saved first).

It also practises TONY's real answers from your conversations (the JOSUÉ
journal, `--journal`, converted to usted), most repeated first. Each fragment
Whisper understands is saved to the phrase memory, so in conversation that
phrase plays instantly instead of being synthesized. Tú forms the model slips
into ("ayudarte", "quieres", "tu") are turned into usted before speaking.
Progress and evidence: `local_voice/entrenamiento/estado.json` (per-batch error
rate, words tried and their scores) and `registro.jsonl` (every sentence).

This does not retrain XTTS's neural weights; it learns how to write words so
the existing voice says them intelligibly. Do not run it while talking to TONY:
both use the GPU (TONY warns at startup if training is running).

## Why the date and "internet" answers are now correct

The trained model has no clock and, without instructions, claims to have
internet access. In voice mode:

* Plain time and date questions are answered by `josue/voice/clock.py` from the
  operating system, never by the model.
* Every turn rebuilds the system prompt with the current date and time, the
  JOSUÉ/TONY identity, the offline rule, "usted" and the rule never to pretend
  an action (it cannot shut down the Mac, open apps or play music).
* Four example exchanges precede the conversation: the 3B model follows
  demonstrated style much better than written rules (before them it claimed to
  shut down the computer; after them it says it cannot).

This does not change `mlx_lm.chat`, which sends no system prompt; use
`scripts/tony --text` for a text chat with these fixes.

## Requirements

Voice runs with the Python that has the voice stack installed (Coqui TTS 0.22
needs Python 3.9 to 3.11): `TTS`, `torch`, `faster-whisper`, `sounddevice`,
`numpy`, `librosa`, `soundfile`. The core JOSUÉ package is still standard-library
only; `tests/test_voice.py` only covers the pure modules (clock, wake word,
voice activity detection, text, prompt, model streaming).

The private folder `local_voice/` (ignored by Git) holds `tony.wav` (voice
reference), `tony_voz.pt` (learned voice profile), `tony_memoria/` (audio of
phrases already spoken), `tony_pronunciacion.json` (editable pronunciation
dictionary) and `mlx_server.log`.

## Modules

| File | Role |
| --- | --- |
| `src/josue/voice/__main__.py` | CLI, wake-word state machine, follow-up, journal |
| `src/josue/voice/listener.py` | Microphone, mute while speaking, Faster-Whisper |
| `src/josue/voice/wake.py` | Wake word on transcripts, energy voice activity detection |
| `src/josue/voice/brain.py` | Streaming chat with MLX server or Ollama (loopback only) |
| `src/josue/voice/persona.py` | Identity, system prompt, fixed phrases |
| `src/josue/voice/clock.py` | Spanish date/time words and local clock answers |
| `src/josue/voice/text.py` | Pronunciation, symbols and numbers as words, safe splitting |
| `src/josue/voice/schedule.py` | Speed estimate and gap-free playback start |
| `src/josue/voice/speech.py` | XTTS on MPS, voice profile, phrase memory, playback |
| `src/josue/voice/train.py` | Automatic pronunciation training (`scripts/tony-train`) |

Voice turns are recorded as `voice` events in `~/.josue/memory.sqlite3`, like
`josue ask`. Use `--no-journal` to disable it.

## Limits

* Wake-word detection transcribes every utterance with Whisper; it is not a
  dedicated keyword model. Background speech costs about 0.5 s of CPU per phrase.
* Energy-based voice detection can be triggered by loud noise; such audio is
  transcribed and ignored if it does not contain "Tony".
* TONY cannot be interrupted while he speaks.
* The 3B model can still be wrong about facts (in one test it named Sydney as
  Australia's capital) and sometimes slips into "tú"; the clock is the only
  grounded tool.
* XTTS speed is the physical limit: long answers need a few seconds before
  they start. `MAX_START_WAIT_S` in `speech.py` trades that wait against
  possible pauses later.
