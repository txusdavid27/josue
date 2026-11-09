"""TONY voice mode for JOSUÉ.

    python -m josue.voice                # always listening; wakes up on "Tony"
    python -m josue.voice --text         # keyboard chat with the same brain and clock
    python -m josue.voice --text --speak # keyboard chat, answers spoken aloud

Normally started with scripts/tony, which also starts the local MLX server
with the trained JOSUÉ adapter.
"""
from __future__ import annotations

import argparse
import os
import random
import sys
import threading
import time
from pathlib import Path
from typing import Iterable, Iterator, Optional

from . import persona
from .brain import DEFAULT_URLS, Brain
from .clock import clock_answer, normalize
from .text import SentenceSplitter
from .wake import DEFAULT_WAKE_PATTERN, WakeWord

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VOICE_DIR = os.environ.get("TONY_VOICE_DIR", str(REPO_ROOT / "local_voice"))

EXIT_REQUESTS = {"apagate", "apaga", "apagate por favor", "salir", "terminar", "desconectate"}
DISMISS_REQUESTS = {"gracias", "muchas gracias", "eso es todo", "nada", "nada mas",
                    "ya esta", "listo", "listo gracias", "es todo", "gracias eso es todo"}


def log(message: str) -> None:
    print(message, flush=True)


def formal(tokens: Iterable[str]) -> Iterator[str]:
    """The whole answer in usted (synthesis waits for the full answer anyway)."""
    yield persona.to_usted("".join(tokens))


class Journal:
    """Optional record of voice turns in JOSUÉ's local SQLite event memory."""

    def __init__(self, path: Optional[str]):
        self.memory = None
        if path:
            try:
                from josue.core import Memory
                self.memory = Memory(path)
            except Exception as exc:  # The journal must never break the conversation.
                log(f"[Aviso] Memoria de JOSUÉ no disponible ({exc}).")

    def record(self, user: str, answer: str, source: str) -> None:
        if self.memory is not None:
            try:
                self.memory.record("voice", f"source={source}; user={user[:600]}; response={answer[:1000]}")
            except Exception:
                pass


class Tony:
    def __init__(self, args: argparse.Namespace, speak: bool):
        self.args = args
        self.brain = Brain(args.backend, url=args.url, model=args.model, max_tokens=args.max_tokens)
        self.use_openers = speak and not args.no_openers
        self._last_opener = ""
        self.journal = Journal(None if args.no_journal else args.memory)
        self.voice = None
        if speak:
            from .speech import Voice  # Heavy imports only when audio is used.
            log("Cargando la voz de TONY (XTTS) y calentando la GPU...")
            self.voice = Voice(args.voice_dir, log)
            log(f"Voz lista en {self.voice.device.upper()}.")

    # -------------------------------------------------------------- answering
    def pick_opener(self) -> Optional[str]:
        if not self.use_openers:
            return None
        choices = [o for o in persona.OPENERS if o != self._last_opener]
        self._last_opener = random.choice(choices)
        return self._last_opener

    def say(self, text: str, listener=None) -> None:
        log(f"[TONY]: {text}")
        if self.voice is None:
            return
        if listener is None:
            self.voice.say(text)
        else:
            with listener.muted_while():
                self.voice.say(text)

    def answer(self, request: str, listener=None) -> None:
        started = time.perf_counter()
        local = clock_answer(request)
        if local:
            self.say(local, listener)
            self.brain.remember(request, local)
            self.journal.record(request, local, "clock")
            return

        print("[TONY]: ", end="", flush=True)
        parts = []

        def on_token(token: str) -> None:
            parts.append(token)
            print(token, end="", flush=True)

        try:
            if self.voice is None:
                for token in self.brain.stream(request):
                    on_token(token)
                print()
            else:
                # The whole answer is known before synthesis (GPU exclusive), so split by
                # sentences only; split_long then cuts long ones at natural points.
                splitter = SentenceSplitter(soft_split_chars=10 ** 6)
                opener = self.pick_opener()
                if opener:
                    print(f"({opener}) ", end="", flush=True)
                speak = lambda: self.voice.speak_stream(  # noqa: E731
                    formal(self.brain.stream(request)), splitter, on_token,
                    opener=opener, skip_first=persona.is_opener)
                if listener is None:
                    utterance = speak()
                else:
                    with listener.muted_while():
                        utterance = speak()
                print()
                if utterance.first_audio_at is not None:
                    log(f"[primera palabra {utterance.first_audio_at - started:.2f}s | "
                        f"total {time.perf_counter() - started:.2f}s | "
                        f"frases desde memoria {utterance.memory_hits}]")
        except OSError as exc:
            print()
            log(f"[Aviso] El modelo no respondió en {self.brain.url} ({exc}).")
            self.say(persona.NO_BRAIN, listener)
            return
        self.journal.record(request, "".join(parts), self.brain.backend)

    # -------------------------------------------------------------- modes
    def run_text(self) -> None:
        log("Modo texto. Escribe 'salir' para terminar.")
        while True:
            try:
                request = input("\n› ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not request:
                continue
            if normalize(request) in EXIT_REQUESTS:
                self.say(persona.FAREWELL)
                return
            self.answer(request)

    def hear(self, listener, audio) -> str:
        """Transcribe one utterance; with --verbose, show how long it took."""
        started = time.perf_counter()
        text = listener.transcribe(audio)
        if self.args.verbose:
            log(f"   ({len(audio) / 16000:.1f}s de audio, transcrito en "
                f"{time.perf_counter() - started:.2f}s: {text!r})")
        return text

    def run_listen(self) -> None:
        from .listener import Listener

        args = self.args
        wake = WakeWord(args.wake_pattern)
        log("Cargando reconocimiento de voz (Faster-Whisper)...")
        listener = Listener(args.whisper, end_silence_s=args.silence)
        listener.start()
        threading.Thread(target=self.voice.prerecord, args=(persona.FIXED_PHRASES,),
                         daemon=True).start()
        threshold = listener.calibrate()  # before the greeting: nobody is talking yet
        self.say(persona.GREETING, listener)
        log(f"[Micrófono calibrado: umbral {threshold:.4f}] Di 'Tony' para hablarme. Ctrl+C para salir.")

        try:
            while True:
                text = self.hear(listener, listener.next_utterance())
                heard, request = wake.split(text)
                if not heard:
                    continue
                log(f"\n[Usted]: {text}")
                if not request:
                    self.say(persona.ACKNOWLEDGE, listener)
                    audio = listener.next_utterance(timeout_s=args.wait)
                    if audio is None:
                        continue
                    request = wake.strip(self.hear(listener, audio))
                    if not request:
                        self.say(persona.NOT_UNDERSTOOD, listener)
                        continue
                    log(f"[Usted]: {request}")
                if not self.conversation(request, listener, wake):
                    return
                self.brain.reset()
                log("[En espera. Di 'Tony' para hablarme.]")
        except KeyboardInterrupt:
            print()
        finally:
            listener.stop()

    def conversation(self, request: str, listener, wake: WakeWord) -> bool:
        """Answer, then keep listening without the wake word until the user is silent.

        Returns False when the user asked TONY to shut down.
        """
        while request:
            normalized = normalize(wake.strip(request))
            if normalized in EXIT_REQUESTS:
                self.say(persona.FAREWELL, listener)
                return False
            if normalized in DISMISS_REQUESTS:
                self.say(persona.GOING_IDLE, listener)
                return True
            if normalized in persona.ATTENTION_REQUESTS:
                self.say(persona.LISTENING, listener)
                audio = listener.next_utterance(timeout_s=self.args.wait)
                if audio is None:
                    return True
                request = wake.strip(self.hear(listener, audio))
                if request:
                    log(f"[Usted]: {request}")
                continue
            self.voice.pronouncer.reload()  # Picks up edits and learned pronunciations.
            self.answer(request, listener)
            if self.args.follow_up <= 0:
                return True
            audio = listener.next_utterance(timeout_s=self.args.follow_up)
            if audio is None:
                return True
            request = wake.strip(self.hear(listener, audio))
            if request:
                log(f"\n[Usted]: {request}")
        return True


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="tony", description="JOSUÉ voice mode (nickname TONY)")
    p.add_argument("--text", action="store_true", help="Keyboard chat instead of the microphone")
    p.add_argument("--speak", action="store_true", help="In --text mode, also speak the answers")
    p.add_argument("--backend", choices=sorted(DEFAULT_URLS), default="mlx")
    p.add_argument("--url", help="Local model server URL (loopback only)")
    p.add_argument("--model", default="", help="Model name (required for --backend ollama)")
    p.add_argument("--max-tokens", type=int, default=120)
    p.add_argument("--no-openers", action="store_true",
                   help="Do not play a pre-recorded confirmation while the model thinks")
    p.add_argument("--voice-dir", default=DEFAULT_VOICE_DIR, help="Folder with tony.wav (private, not in Git)")
    p.add_argument("--whisper", default="base", help="Faster-Whisper model size")
    p.add_argument("--wake-pattern", default=DEFAULT_WAKE_PATTERN, help="Regex for the wake word")
    p.add_argument("--silence", type=float, default=0.9, help="Seconds of silence that end a request")
    p.add_argument("--wait", type=float, default=6.0, help="Seconds to wait for the request after '¿Sí, señor?'")
    p.add_argument("--follow-up", type=float, default=6.0,
                   help="Seconds TONY keeps listening without the wake word after answering (0 = off)")
    p.add_argument("--memory", default="~/.josue/memory.sqlite3", help="JOSUÉ event journal")
    p.add_argument("--no-journal", action="store_true", help="Do not record voice turns")
    p.add_argument("--verbose", action="store_true", help="Show speech that did not contain the wake word")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    speak = (not args.text) or args.speak
    log("==================================================")
    log("  JOSUÉ · TONY — Technically Overqualified, Naturally Yours")
    log("==================================================")
    if speak:
        from .train import training_running
        if training_running(args.voice_dir):
            log("[Aviso] El entrenamiento de voz está en curso y comparte la GPU: "
                "TONY responderá más lento. Deténgalo con Ctrl+C en su terminal.")
    tony = Tony(args, speak)
    if not tony.brain.available():
        log(f"[Error] No hay modelo escuchando en {tony.brain.url}. Inícialo con scripts/tony "
            "o usa --backend ollama --model <modelo>.")
        return 2
    tony.brain.warmup()
    if args.text:
        tony.run_text()
    else:
        tony.run_listen()
    return 0


if __name__ == "__main__":
    sys.exit(main())
