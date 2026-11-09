"""Automatic offline pronunciation training for TONY's voice.

    scripts/tony-train                 # runs until Ctrl+C (or --hours / --sentences)
    scripts/tony-train --hours 8       # overnight
    scripts/tony-train --review        # re-verify learned spellings, drop the weak ones

Loop, fully local (no cloud, no external tokens):
  1. Take a sentence: built-in corpus (corpus_es.txt) and, if the local model
     server is up, new varied sentences written by the JOSUÉ model itself.
  2. TONY says it (XTTS) and Faster-Whisper listens to it.
  3. Words that are not understood are counted.
  4. Words that fail repeatedly (3+ times) and look foreign (jargon, acronyms,
     English) are tried with alternative spellings, 4 times each. A spelling is
     learned only if Whisper understands it at least 75% of the time and 2+ times
     more often than the original; it is written to tony_pronunciacion.json,
     which TONY reloads on every answer.

  5. TONY's real answers from your conversations (the JOSUÉ journal, converted to
     usted) are practised too, most frequent first. Every fragment Whisper
     understands is saved in TONY's phrase memory, so next time that phrase
     plays instantly instead of being synthesized.

This does NOT retrain XTTS's neural weights: it learns how to WRITE words so
the existing voice says them intelligibly, and records the evidence.
Results live in local_voice/entrenamiento/ (private, ignored by Git).
"""
from __future__ import annotations

import argparse
import collections
import difflib
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

from .brain import ensure_loopback
from .clock import normalize, number_words
from .persona import FIXED_PHRASES, to_usted
from .text import Pronouncer, SentenceSplitter, clean_for_tts, split_long

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VOICE_DIR = os.environ.get("TONY_VOICE_DIR", str(REPO_ROOT / "local_voice"))
CORPUS_FILE = Path(__file__).with_name("corpus_es.txt")
DEFAULT_JOURNAL = "~/.josue/memory.sqlite3"
LOCK_NAME = ".entrenando"

SPANISH_LETTERS = {
    "a": "a", "b": "be", "c": "ce", "d": "de", "e": "e", "f": "efe", "g": "ge", "h": "hache",
    "i": "i", "j": "jota", "k": "ka", "l": "ele", "m": "eme", "n": "ene", "o": "o", "p": "pe",
    "q": "cu", "r": "erre", "s": "ese", "t": "te", "u": "u", "v": "uve", "w": "doble u",
    "x": "equis", "y": "ye", "z": "zeta",
}
# Ordered English-to-Spanish spelling rules (Latin American pronunciation).
_RESPELL_RULES: Sequence[Tuple[str, str]] = (
    (r"tion\b", "shon"), (r"igh", "ai"), (r"ph", "f"), (r"th", "t"), (r"ck", "k"),
    (r"oo", "u"), (r"ee", "i"), (r"ea", "i"), (r"ai", "ei"), (r"ay", "ei"), (r"ou", "au"),
    (r"ow\b", "ou"), (r"qu", "cu"), (r"w", "gu"), (r"j", "y"), (r"c(?=[ei])", "s"),
    (r"y\b", "i"), (r"(?<=[^aeiou])e\b", ""), (r"([a-z])\1", r"\1"),
)
# Letters/clusters rare in Spanish and endings Spanish words almost never have.
_FOREIGN_RE = re.compile(r"k|w|sh|th|ck|oo|ee|ph|ou|[bcfgkmptvx]$|[^aeiou]y$|[aeo]y$")
_SPANISH_Y_ENDINGS = {"hoy", "muy", "ley", "rey", "hay", "estoy", "soy", "voy", "doy", "buey",
                      "convoy", "virrey", "jersey", "guirigay", "uruguay", "paraguay"}


# ------------------------------------------------------------------ pure helpers
def words(text: str) -> List[str]:
    return normalize(text).split()


def word_errors(expected: str, heard: str) -> Tuple[float, List[str]]:
    """Word error rate and the expected words Whisper did not hear."""
    reference, hypothesis = words(expected), words(heard)
    if not reference:
        return 0.0, []
    matcher = difflib.SequenceMatcher(a=reference, b=hypothesis, autojunk=False)
    missing: List[str] = []
    edits = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        edits += max(i2 - i1, j2 - j1)
        if tag in ("replace", "delete"):
            missing += reference[i1:i2]
    return min(1.0, edits / len(reference)), missing


def looks_foreign(word: str) -> bool:
    """Jargon, acronyms and English words: the ones worth a spelling search."""
    if len(word) < 2 or word.isdigit():
        return False
    if word.isupper() and word.isalnum() and len(word) <= 6:
        return True  # acronym
    lower = word.lower()
    if lower in _SPANISH_Y_ENDINGS:
        return False
    return bool(_FOREIGN_RE.search(lower))


def respellings(word: str) -> List[str]:
    """Candidate spellings for a word XTTS says badly (best guesses, verified later)."""
    candidates: List[str] = []
    if word.isalnum() and 2 <= len(word) <= 6 and word.upper() == word:
        # Acronym, possibly with digits: "JWT" -> "jota doble u te", "5G" -> "cinco ge".
        candidates.append(" ".join(number_words(int(ch)) if ch.isdigit()
                                   else SPANISH_LETTERS.get(ch.lower(), ch) for ch in word))
    lower = word.lower()
    spelled = lower
    for pattern, replacement in _RESPELL_RULES:
        spelled = re.sub(pattern, replacement, spelled)
    if spelled and spelled != lower:
        candidates.append(spelled.capitalize())
        vowel = re.search(r"[aeiou]", spelled)
        if vowel:  # stress on the first syllable, as English usually does
            accented = spelled[:vowel.start()] + "áéíóú"["aeiou".index(vowel.group())] + spelled[vowel.end():]
            candidates.append(accented.capitalize())
    if lower != word:
        candidates.append(lower)
    unique: List[str] = []
    for candidate in candidates:
        if candidate and candidate != word and candidate not in unique:
            unique.append(candidate)
    return unique


def keeps_digits(word: str, spelling: str) -> bool:
    """A respelling may spell digits out ("F1" -> "efe uno") but never change them."""
    digits = re.findall(r"\d", spelling)
    return not digits or digits == re.findall(r"\d", word)


def accepted(results: Dict[str, float], word: str, min_score: float = 0.75,
             min_gain: float = 0.5) -> Optional[str]:
    """Best spelling if the evidence is clear, else None."""
    best = max(results, key=results.get)
    baseline = results.get(word, 0.0)
    if (best != word and keeps_digits(word, best) and results[best] >= min_score
            and results[best] >= baseline + min_gain):
        return best
    return None


def heard_word(target: str, transcript: str, threshold: float = 0.75) -> bool:
    """True if the transcript contains the target word (fuzzy, accent-insensitive)."""
    goal = normalize(target).replace(" ", "")
    tokens = words(transcript)
    for size in (1, 2, 3):
        for start in range(0, max(0, len(tokens) - size + 1)):
            window = "".join(tokens[start:start + size])
            if difflib.SequenceMatcher(a=goal, b=window).ratio() >= threshold:
                return True
    return False


def load_corpus(path: Path = CORPUS_FILE) -> List[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [line.strip() for line in lines if line.strip() and not line.startswith("#")]


def answer_sentences(answer: str) -> List[str]:
    """Split an answer exactly as TONY does before speaking it."""
    splitter = SentenceSplitter(soft_split_chars=10 ** 6)
    return list(splitter.feed(to_usted(answer))) + list(splitter.flush())


def conversation_sentences(journal: str) -> List[str]:
    """TONY's own past sentences from the journal, most frequent first."""
    path = os.path.expanduser(journal)
    if not os.path.exists(path):
        return []
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
            rows = db.execute("SELECT detail FROM events WHERE kind = 'voice'").fetchall()
    except sqlite3.Error:
        return []
    counts: "collections.Counter[str]" = collections.Counter()
    for (detail,) in rows:
        if "source=clock" in detail:
            continue  # clock answers change every minute
        answer = detail.split("response=", 1)[-1] if "response=" in detail else ""
        counts.update(sentence for sentence in answer_sentences(answer) if len(sentence) >= 4)
    return [sentence for sentence, _ in counts.most_common()]


def parse_generated(text: str) -> List[str]:
    """Sentences from the model's numbered or bulleted list."""
    sentences = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(?:\d+[.)]|[-*•])\s*", "", line)
        line = line.replace("**", "").strip().strip('"“”«»').strip()
        if 15 <= len(line) <= 160 and re.search(r"[a-záéíóúñ]", line):
            sentences.append(line)
    return sentences


class State:
    """Persistent counters and learned spellings (JSON, human-readable)."""

    def __init__(self, path: Path):
        self.path = path
        self.data: Dict = {"fails": {}, "seen": {}, "tried": {}, "forms": {}, "batches": []}
        if path.exists():
            try:
                self.data.update(json.loads(path.read_text(encoding="utf-8")))
            except ValueError:
                pass

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def count(self, expected: Sequence[str], missing: Sequence[str]) -> None:
        for word in expected:
            self.data["seen"][word] = self.data["seen"].get(word, 0) + 1
        for word in missing:
            self.data["fails"][word] = self.data["fails"].get(word, 0) + 1

    def remember_forms(self, sentence: str) -> None:
        """Keep how each word was written (e.g. 'kubernetes' -> 'Kubernetes')."""
        for raw in re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ0-9][\w-]*", sentence):
            self.data["forms"].setdefault(normalize(raw), raw)

    def words_to_study(self, original_forms: Optional[Dict[str, str]] = None, min_fails: int = 3,
                       min_fail_rate: float = 0.5) -> List[str]:
        original_forms = self.data["forms"] if original_forms is None else original_forms
        chosen = []
        for key, fails in sorted(self.data["fails"].items(), key=lambda kv: -kv[1]):
            seen = max(1, self.data["seen"].get(key, 1))
            form = original_forms.get(key)
            if (form and fails >= min_fails and fails / seen >= min_fail_rate
                    and key not in self.data["tried"] and looks_foreign(form)):
                chosen.append(form)
        return chosen


# ------------------------------------------------------------------ runtime
def acquire_lock(voice_dir: str) -> Path:
    lock = Path(voice_dir) / LOCK_NAME
    if lock.exists():
        try:
            pid = int(lock.read_text().strip())
            os.kill(pid, 0)
            raise SystemExit(f"Ya hay un entrenamiento en curso (pid {pid}).")
        except (ValueError, ProcessLookupError):
            pass
    lock.write_text(str(os.getpid()))
    return lock


def training_running(voice_dir: str) -> bool:
    lock = Path(voice_dir) / LOCK_NAME
    try:
        os.kill(int(lock.read_text().strip()), 0)
        return True
    except (OSError, ValueError):
        return False


def generate_sentences(url: str, count: int = 10, timeout: float = 120.0) -> List[str]:
    """Ask the local model for new practice sentences (no cloud involved)."""
    topic = random.choice([
        "tecnología y programación con anglicismos", "jerga latinoamericana coloquial",
        "fechas, horas, precios y porcentajes", "correos, páginas web y redes sociales",
        "ciencia y medicina con abreviaturas", "deportes y noticias con cifras",
        "finanzas con símbolos de moneda", "mensajes de un asistente personal a su señor",
    ])
    prompt = (f"Escribe {count} frases distintas en español latino sobre {topic}. "
              "Usa números, símbolos, siglas y palabras en inglés cuando sea natural. "
              "Una frase por línea, sin explicaciones.")
    body = json.dumps({"messages": [{"role": "user", "content": prompt}],
                       "max_tokens": 600, "temperature": 0.9}).encode()
    request = urllib.request.Request(ensure_loopback(url) + "/v1/chat/completions", data=body,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return parse_generated(json.load(response)["choices"][0]["message"]["content"])


class Trainer:
    def __init__(self, args: argparse.Namespace):
        from faster_whisper import WhisperModel  # heavy imports only when training
        from .speech import XttsEngine

        self.args = args
        self.voice_dir = args.voice_dir
        self.out_dir = Path(self.voice_dir) / "entrenamiento"
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.out_dir / "registro.jsonl"
        self.state = State(self.out_dir / "estado.json")
        self.pronunciation_file = os.path.join(self.voice_dir, "tony_pronunciacion.json")
        self.pronouncer = Pronouncer(self.pronunciation_file)
        print("Cargando la voz de TONY (XTTS)...", flush=True)
        self.engine = XttsEngine(os.path.join(self.voice_dir, "tony.wav"),
                                 os.path.join(self.voice_dir, "tony_voz.pt"), print)
        print("Cargando Faster-Whisper...", flush=True)
        self.whisper = WhisperModel(args.whisper, device="cpu", compute_type="int8")
        from .speech import PhraseMemory
        self.memory = PhraseMemory(os.path.join(self.voice_dir, "tony_memoria"),
                                   self.engine.voice_key)
        self.conversation = conversation_sentences(args.journal) if args.journal else []
        self.remembered = 0

    def listen(self, audio) -> str:
        import librosa
        audio16 = librosa.resample(audio, orig_sr=24000, target_sr=16000)
        segments, _ = self.whisper.transcribe(audio16, language="es", beam_size=1,
                                              condition_on_previous_text=False)
        return " ".join(segment.text for segment in segments).strip()

    def sentences(self) -> Iterator[Tuple[str, bool]]:
        """(sentence, comes from a real conversation)."""
        for phrase in FIXED_PHRASES:
            yield phrase, True
        corpus = load_corpus()
        mine = iter(self.conversation)
        if self.conversation:
            print(f"{len(self.conversation)} frases de sus conversaciones para practicar.", flush=True)
        while True:
            random.shuffle(corpus)
            for index, sentence in enumerate(corpus):
                yield sentence, False
                # Real answers first (most repeated first), one after every corpus sentence.
                own = next(mine, None)
                if own:
                    yield own, True
                if self.args.generate and index % 5 == 4:
                    try:
                        yield from ((s, False) for s in generate_sentences(self.args.url))
                    except OSError:
                        pass  # Model server not running: keep using the corpus.

    def practice(self, sentence: str, keep: bool = False) -> Tuple[float, float]:
        self.state.remember_forms(sentence)
        spoken = clean_for_tts(self.pronouncer.apply(sentence))
        errors, rates = [], []
        for fragment in split_long(spoken, 80):
            started = time.perf_counter()
            audio = self.engine.synthesize(fragment)
            synth_s = time.perf_counter() - started
            heard = self.listen(audio)
            # Whisper writes "18%" or "YouTube"; read it through the same rules so a
            # correctly spoken "dieciocho por ciento" or "Yutub" is not counted as an error.
            heard_spoken = clean_for_tts(self.pronouncer.apply(heard))
            wer, missing = word_errors(fragment, heard_spoken)
            if keep and wer <= 0.1 and self.memory.get(fragment) is None:
                self.memory.put(fragment, audio)  # replayed instantly in conversation
                self.remembered += 1
            self.state.count(words(fragment), missing)
            errors.append(wer)
            rates.append(synth_s / max(len(audio) / 24000, 0.1))
            with self.log_file.open("a", encoding="utf-8") as log:
                log.write(json.dumps({"utc": datetime.utcnow().isoformat(), "sentence": sentence,
                                      "spoken": fragment, "heard": heard, "wer": round(wer, 3),
                                      "missing": missing, "rtf": round(rates[-1], 2)},
                                     ensure_ascii=False) + "\n")
        return sum(errors) / len(errors), sum(rates) / len(rates)

    def score(self, spelling: str, target: str, trials: int = 4) -> float:
        hits = 0
        for _ in range(trials):
            audio = self.engine.synthesize(f"Le dije {spelling}, señor.")
            hits += heard_word(target, self.listen(audio))
        return hits / trials

    def study(self) -> List[Tuple[str, str]]:
        """Search better spellings for repeatedly misheard foreign-looking words."""
        learned = []
        for word in self.state.words_to_study()[: self.args.words_per_batch]:
            baseline = self.score(word, word)
            results = {word: baseline}
            for candidate in respellings(word):
                results[candidate] = self.score(candidate, word)
            self.state.data["tried"][normalize(word)] = {k: round(v, 2) for k, v in results.items()}
            best = accepted(results, word)
            if best:
                self.learn(word, best)
                learned.append((word, best))
                print(f"   aprendido: {word!r} se dirá {best!r} "
                      f"(entendido {results[best]:.0%} frente a {baseline:.0%})", flush=True)
            else:
                print(f"   sin mejora para {word!r}: {results}", flush=True)
        return learned

    def entries(self) -> Dict[str, str]:
        if os.path.exists(self.pronunciation_file):
            try:
                with open(self.pronunciation_file, encoding="utf-8") as fh:
                    return json.load(fh)
            except ValueError:
                pass
        return {}

    def learn(self, word: str, spelling: str) -> None:
        entries = self.entries()
        entries[word] = spelling
        self.write(entries)

    def forget(self, word: str) -> None:
        entries = self.entries()
        entries.pop(word, None)
        self.write(entries)

    def write(self, entries: Dict[str, str]) -> None:
        tmp = self.pronunciation_file + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(entries, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.pronunciation_file)
        self.pronouncer.reload()

    def review(self) -> None:
        """Re-test every spelling the trainer learned with the current, stricter rule."""
        learned = {word: spelling for batch in self.state.data["batches"]
                   for word, spelling in batch.get("learned", [])}
        current = self.entries()
        backup = self.pronunciation_file.replace(".json", f".antes-de-revisar-{int(time.time())}.json")
        with open(backup, "w", encoding="utf-8") as fh:
            json.dump(current, fh, ensure_ascii=False, indent=2)
        print(f"Revisando {len(learned)} grafías aprendidas (copia en {backup}).", flush=True)
        kept = dropped = 0
        for word, spelling in learned.items():
            if current.get(word) != spelling:
                continue  # edited or removed by hand: leave it alone
            results = {word: self.score(word, word), spelling: self.score(spelling, word)}
            if accepted(results, word) == spelling:
                kept += 1
                print(f"   se queda {word!r} -> {spelling!r}: {results}", flush=True)
            else:
                dropped += 1
                self.forget(word)
                self.state.data["tried"].pop(normalize(word), None)
                print(f"   se quita {word!r} -> {spelling!r}: {results}", flush=True)
        self.state.data["reviewed"] = {"utc": datetime.utcnow().isoformat(), "kept": kept,
                                       "dropped": dropped}
        self.state.save()
        print(f"Revisión terminada: {kept} se quedan, {dropped} se quitan.", flush=True)

    def run(self) -> None:
        deadline = time.monotonic() + self.args.hours * 3600 if self.args.hours else None
        done = 0
        batch_wer, batch_rtf = [], []
        print(f"Entrenando. Registro en {self.out_dir}. Ctrl+C para detener.", flush=True)
        for sentence, keep in self.sentences():
            if (deadline and time.monotonic() > deadline) or (
                    self.args.sentences and done >= self.args.sentences):
                break
            wer, rtf = self.practice(sentence, keep)
            done += 1
            batch_wer.append(wer)
            batch_rtf.append(rtf)
            print(f"[{done}] error {wer:.0%} | {sentence[:70]}", flush=True)
            if done % self.args.batch == 0:
                self.close_batch(done, batch_wer, batch_rtf)
                batch_wer, batch_rtf = [], []
        if batch_wer:
            self.close_batch(done, batch_wer, batch_rtf)

    def close_batch(self, done: int, batch_wer: List[float], batch_rtf: List[float]) -> None:
        learned = self.study()
        summary = {"utc": datetime.utcnow().isoformat(), "sentences": done,
                   "mean_word_error": round(sum(batch_wer) / len(batch_wer), 3),
                   "mean_rtf": round(sum(batch_rtf) / len(batch_rtf), 2),
                   "learned": learned, "remembered_total": self.remembered}
        self.state.data["batches"].append(summary)
        self.state.save()
        print(f"== Lote: error medio {summary['mean_word_error']:.0%}, "
              f"velocidad {summary['mean_rtf']}, aprendidas {len(learned)}, "
              f"frases suyas en memoria {self.remembered}", flush=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tony-train", description="Automatic pronunciation training")
    p.add_argument("--voice-dir", default=DEFAULT_VOICE_DIR)
    p.add_argument("--url", default="http://127.0.0.1:8765", help="Local model server for new sentences")
    p.add_argument("--no-generate", dest="generate", action="store_false",
                   help="Use only the built-in corpus")
    p.add_argument("--hours", type=float, default=0, help="Stop after this many hours (0 = no limit)")
    p.add_argument("--sentences", type=int, default=0, help="Stop after this many sentences")
    p.add_argument("--batch", type=int, default=20, help="Sentences between learning steps")
    p.add_argument("--words-per-batch", type=int, default=5)
    p.add_argument("--whisper", default="base")
    p.add_argument("--journal", default=DEFAULT_JOURNAL,
                   help="JOSUÉ journal with past conversations ('' to skip them)")
    p.add_argument("--review", action="store_true",
                   help="Re-verify learned spellings with the strict rule and drop the weak ones")
    p.add_argument("--backend", default="mlx", help=argparse.SUPPRESS)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    lock = acquire_lock(args.voice_dir)
    try:
        trainer = Trainer(args)
        trainer.review() if args.review else trainer.run()
    except KeyboardInterrupt:
        print("\nEntrenamiento detenido; el progreso quedó guardado.")
    finally:
        lock.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
