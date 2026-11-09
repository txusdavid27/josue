"""TONY's voice: XTTS v2 on Apple Silicon (MPS) with a learned voice profile,
phrase memory and sentence-by-sentence playback.

Each fragment is synthesized whole (not streamed in chunks) while the previous
one plays. Measured on an M3: whole fragments run at ~0.8 s of compute per
second of audio, chunk streaming at ~1.15 s because XTTS re-decodes all audio
generated so far on every chunk. Whole fragments therefore never cut off in
the middle of a sentence.

Heavy dependencies (torch, Coqui TTS, numpy, sounddevice, librosa, soundfile)
are only imported here. Coqui TTS 0.22 requires Python 3.9 to 3.11.
"""
from __future__ import annotations

import os

# Must be set BEFORE importing torch: ops not implemented on MPS fall back to CPU.
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

import hashlib
import queue
import re
import tempfile
import threading
import time
import warnings
from typing import Callable, Iterable, List, Optional, Tuple

import numpy as np
import torch

# PyTorch 2.6+ compatibility patch for XTTS (weights_only now defaults to True).
_original_load = torch.load


def _safe_load(*args, **kwargs):
    if "weights_only" not in kwargs:
        kwargs["weights_only"] = False
    return _original_load(*args, **kwargs)


torch.load = _safe_load

import librosa  # noqa: E402
import sounddevice as sd  # noqa: E402
import soundfile as sf  # noqa: E402
from TTS.api import TTS  # noqa: E402

from .persona import STILL_THINKING  # noqa: E402
from .schedule import (SpeedEstimate, fragments_before_start, pause_after,  # noqa: E402
                       shorten_pauses)
from .text import Pronouncer, clean_for_tts, safe_cut, split_long  # noqa: E402

warnings.filterwarnings("ignore")

XTTS_MODEL = "tts_models/multilingual/multi-dataset/xtts_v2"
LANGUAGE = "es"
SAMPLE_RATE = 24000
TEMPERATURE = 0.65
TOP_P = 0.8
MAX_FRAGMENT_CHARS = 80      # Longer fragments synthesize slower than they play.
FIRST_FRAGMENT_CHARS = 38    # The first fragment of an answer is short so it starts sooner.
MAX_START_WAIT_S = 6.0       # Longest silence accepted before an answer, to avoid later gaps.
FILLER_AFTER_S = 3.5         # If still waiting, say a pre-recorded "Permítame un instante."

VOICE_MODE = "grave"         # "grave": deepest segments only; "fiel": whole recording.
VOICE_CURATED_SECONDS = 12
VOICE_PROFILE_VERSION = 1

MEMORY_MAX_CHARS = 90
MEMORY_MAX_FILES = 1000

Log = Callable[[str], None]


# ------------------------------------------------------------------ voice profile
def _voice_key(reference_wav: str) -> str:
    digest = hashlib.sha1()
    with open(reference_wav, "rb") as fh:
        digest.update(fh.read())
    digest.update(f"{VOICE_MODE}|{VOICE_CURATED_SECONDS}|{VOICE_PROFILE_VERSION}".encode())
    return digest.hexdigest()[:16]


def _deepest_segments(reference_wav: str, seconds: float, out_path: str) -> float:
    """Write a WAV with only the lowest-pitched speech segments of the reference."""
    sr = 22050
    audio, _ = librosa.load(reference_wav, sr=sr)
    pause = np.zeros(int(0.25 * sr), dtype=np.float32)
    segments = []
    for start, end in librosa.effects.split(audio, top_db=35):
        if (end - start) / sr < 0.6:
            continue
        f0, voiced, _ = librosa.pyin(audio[start:end], fmin=50, fmax=300, sr=sr)
        f0 = f0[voiced & ~np.isnan(f0)]
        if f0.size:
            segments.append((float(np.median(f0)), start, end))
    picked: List[np.ndarray] = []
    total = 0.0
    for _pitch, start, end in sorted(segments):
        if total >= seconds:
            break
        picked += [audio[start:end], pause]
        total += (end - start) / sr
    if not picked:
        raise RuntimeError("No usable speech found in the voice reference")
    sf.write(out_path, np.concatenate(picked), sr)
    return total


def learn_voice(model, reference_wav: str, profile_file: str, log: Log):
    """Conditioning latents for the reference voice, cached on disk."""
    key = _voice_key(reference_wav)
    if os.path.exists(profile_file):
        try:
            profile = torch.load(profile_file, map_location="cpu")
            if profile.get("key") == key:
                return profile["gpt_latent"], profile["speaker_emb"], key
        except Exception:
            pass
    log(f"Aprendiendo la voz de {os.path.basename(reference_wav)} (solo la primera vez)...")
    with torch.inference_mode():
        if VOICE_MODE == "grave":
            with tempfile.TemporaryDirectory() as tmp:
                curated = os.path.join(tmp, "grave.wav")
                used = _deepest_segments(reference_wav, VOICE_CURATED_SECONDS, curated)
                gpt_latent, speaker_emb = model.get_conditioning_latents(
                    audio_path=[curated], gpt_cond_len=int(round(used)),
                    max_ref_length=30, sound_norm_refs=True)
        else:
            gpt_latent, speaker_emb = model.get_conditioning_latents(
                audio_path=[reference_wav], gpt_cond_len=30, max_ref_length=60,
                sound_norm_refs=True)
    torch.save({"key": key, "gpt_latent": gpt_latent, "speaker_emb": speaker_emb}, profile_file)
    return gpt_latent, speaker_emb, key


# ------------------------------------------------------------------ phrase memory
class PhraseMemory:
    """Audio of short phrases already spoken, replayed instantly next time."""

    def __init__(self, directory: str, voice_key: str):
        self.directory = directory
        self.voice_key = voice_key
        self._writes = 0
        os.makedirs(directory, exist_ok=True)

    def _path(self, text: str) -> str:
        normalized = re.sub(r"\s+", " ", text.lower()).strip()
        digest = hashlib.sha1(f"{self.voice_key}|{normalized}".encode()).hexdigest()
        return os.path.join(self.directory, digest[:24] + ".npy")

    def get(self, text: str) -> Optional[np.ndarray]:
        path = self._path(text)
        if not os.path.exists(path):
            return None
        try:
            audio = np.load(path).astype(np.float32) / 32767.0
            os.utime(path)
            return audio
        except Exception:
            return None

    def put(self, text: str, audio: np.ndarray) -> None:
        if len(text) > MEMORY_MAX_CHARS or not self._looks_valid(text, audio):
            return
        path = self._path(text)
        tmp_path = path + ".tmp.npy"
        np.save(tmp_path, (np.clip(audio, -1.0, 1.0) * 32767).astype(np.int16))
        os.replace(tmp_path, path)
        self._writes += 1
        if self._writes % 25 == 0:
            self._prune()

    @staticmethod
    def _looks_valid(text: str, audio: np.ndarray) -> bool:
        """Never memorize glitches (silence or hallucinated long tails)."""
        seconds = len(audio) / SAMPLE_RATE
        letters = len(re.sub(r"\W", "", text))
        if seconds < 0.3 or float(np.sqrt(np.mean(audio ** 2))) < 0.01:
            return False
        return 5.0 <= letters / seconds <= 25.0

    def _prune(self) -> None:
        files = [os.path.join(self.directory, f) for f in os.listdir(self.directory)
                 if f.endswith(".npy")]
        if len(files) <= MEMORY_MAX_FILES:
            return
        files.sort(key=os.path.getmtime)
        for path in files[: len(files) - MEMORY_MAX_FILES]:
            try:
                os.remove(path)
            except OSError:
                pass


# ------------------------------------------------------------------ XTTS engine
MIN_LETTERS_PER_SECOND = 7.0  # Below this the output contains babble or a long pause.


def speaking_rate(text: str, audio: np.ndarray) -> float:
    seconds = max(len(audio) / SAMPLE_RATE, 1e-3)
    return len(re.sub(r"\W", "", text)) / seconds


def trim_silence(audio: np.ndarray, threshold: float = 0.015, keep_s: float = 0.06) -> np.ndarray:
    """Cut leading/trailing silence so fragments join without dead air."""
    loud = np.flatnonzero(np.abs(audio) > threshold)
    if loud.size == 0:
        return audio
    keep = int(keep_s * SAMPLE_RATE)
    return audio[max(0, loud[0] - keep): min(len(audio), loud[-1] + keep)]



def _pick_device() -> str:
    if torch.backends.mps.is_available() and torch.backends.mps.is_built():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


class XttsEngine:
    def __init__(self, reference_wav: str, profile_file: str, log: Log):
        if not os.path.exists(reference_wav):
            raise FileNotFoundError(f"Voice reference not found: {reference_wav}")
        self.log = log
        api = TTS(XTTS_MODEL, progress_bar=False, gpu=False)  # Coqui only knows CUDA.
        self.model = api.synthesizer.tts_model
        self.model.eval()
        self.lock = threading.Lock()
        self.speed = SpeedEstimate()
        self.gpt_latent, self.speaker_emb, self.voice_key = learn_voice(
            self.model, reference_wav, profile_file, log)
        self.device = "cpu"
        target = _pick_device()
        if target != "cpu":
            try:
                self._move_to(target)
                self.warmup()
            except Exception as exc:
                log(f"[Aviso] {target.upper()} no disponible para la voz ({exc}). Usando CPU.")
                self._move_to("cpu")
        if self.device == "cpu":
            self.warmup(runs=1)

    def _move_to(self, device: str) -> None:
        self.model.to(device)
        self.gpt_latent = self.gpt_latent.to(device)
        self.speaker_emb = self.speaker_emb.to(device)
        self.device = device

    def warmup(self, runs: int = 2) -> None:
        """The first MPS passes compile kernels and are slow; pay that at startup."""
        for _ in range(runs):
            self.synthesize("Sistemas en línea, señor.")

    def _infer(self, text: str) -> np.ndarray:
        with torch.inference_mode():
            out = self.model.inference(
                text, LANGUAGE, self.gpt_latent, self.speaker_emb,
                temperature=TEMPERATURE, top_p=TOP_P, enable_text_splitting=False)
        wav = out["wav"]
        wav = wav.detach().float().cpu().numpy() if hasattr(wav, "detach") else np.asarray(wav)
        return trim_silence(wav.astype(np.float32).reshape(-1))

    def _infer_checked(self, text: str) -> np.ndarray:
        """XTTS sometimes produces far more audio than the text needs (babble or a
        long pause). Detect it by speaking rate and synthesize once more."""
        audio = self._infer(text)
        if speaking_rate(text, audio) >= MIN_LETTERS_PER_SECOND:
            return audio
        retry = self._infer(text)
        return retry if speaking_rate(text, retry) > speaking_rate(text, audio) else audio

    def synthesize(self, text: str) -> np.ndarray:
        """Whole-fragment synthesis, serialized; if the GPU fails, retry on CPU."""
        with self.lock:
            started = time.perf_counter()
            try:
                audio = self._infer_checked(text)
            except Exception as exc:
                if self.device == "cpu":
                    raise
                self.log(f"[Aviso] Fallo en {self.device.upper()} ({exc}). Cambiando la voz a CPU.")
                self._move_to("cpu")
                audio = self._infer_checked(text)
            finally:
                self.release_cache()
            self.speed.update(time.perf_counter() - started, len(audio) / SAMPLE_RATE, len(text))
            return audio

    def release_cache(self) -> None:
        """Without this the MPS allocator grows to ~10 GB and pushes the LLM into swap."""
        if self.device == "mps":
            torch.mps.empty_cache()


# ------------------------------------------------------------------ playback
_STOP = object()
_END = object()


def split_first(text: str, limit: int = FIRST_FRAGMENT_CHARS) -> List[str]:
    """Cut the first fragment of an answer short (at a comma if possible)."""
    if len(text) <= limit:
        return [text]
    cut = safe_cut(text, limit)
    if cut <= 0:
        return [text]
    return [text[:cut].strip(), text[cut:].strip()]


class Utterance:
    """One spoken answer: a synthesis thread and a playback thread working in parallel.

    Fragment N+1 is synthesized while fragment N plays, and each fragment plays
    only when complete, so words are never cut. Before the answer's content
    starts, playback waits until enough audio is ready for the rest of the
    answer to keep up (see SpeedEstimate); the opener plays meanwhile.
    """

    def __init__(self, voice: "Voice"):
        self.voice = voice
        self.text_q: "queue.Queue" = queue.Queue()
        self.ready: "queue.Queue" = queue.Queue()
        self.first_audio_at: Optional[float] = None
        self.memory_hits = 0
        self.gaps: List[float] = []
        self._spoken_content = False
        self._content: List[Tuple[int, bool]] = []  # (chars, in memory) of answer fragments
        self._ready_content = 0
        self._lock = threading.Lock()
        self._synth_done = threading.Event()
        self._threads = [threading.Thread(target=self._synthesize, daemon=True),
                         threading.Thread(target=self._play, daemon=True)]
        for thread in self._threads:
            thread.start()

    def say(self, sentence: str, short_start: bool = True) -> None:
        text = clean_for_tts(self.voice.pronouncer.apply(sentence))
        if not re.search(r"\w", text):
            return
        parts = split_long(text, MAX_FRAGMENT_CHARS)
        if short_start:
            if not self._spoken_content and self.voice.memory.get(parts[0]) is None:
                parts = split_first(parts[0]) + parts[1:]
            self._spoken_content = True
        for part in parts:
            if short_start:
                with self._lock:
                    self._content.append((len(part), self.voice.memory.get(part) is not None))
            self.text_q.put((part, not short_start))

    def finish(self) -> None:
        self.text_q.put(_STOP)
        for thread in self._threads:
            thread.join()

    def _synthesize(self) -> None:
        voice = self.voice
        try:
            while True:
                item = self.text_q.get()
                if item is _STOP:
                    break
                text, is_opener = item
                audio = voice.memory.get(text)
                if audio is not None:
                    self.memory_hits += 1
                else:
                    try:
                        audio = voice.engine.synthesize(text)
                        voice.memory.put(text, audio)
                    except Exception as exc:
                        voice.log(f"[Error de síntesis]: {exc}")
                        audio = None
                if audio is not None:
                    self.ready.put((shorten_pauses(audio, SAMPLE_RATE), is_opener,
                                    pause_after(text)))
                if not is_opener:
                    with self._lock:
                        self._ready_content += 1
        finally:
            self._synth_done.set()
            self.ready.put(_STOP)

    def _can_start(self) -> bool:
        with self._lock:
            needed = fragments_before_start(self._content, self.voice.engine.speed)
            return self._ready_content >= needed

    def _play(self) -> None:
        buffered: List = []
        content_started = False
        last_end: Optional[float] = None
        with sd.OutputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32") as out:
            while True:
                if not buffered:
                    item = self.ready.get()
                    if item is _STOP:
                        break
                    buffered.append(item)
                audio, is_opener, pause_s = buffered[0]
                pause = np.zeros(int(pause_s * SAMPLE_RATE), dtype=np.float32)
                if not is_opener and not content_started:
                    # Wait until enough fragments are ready for the rest to keep up, so the
                    # only pause is here (after the opener), not in the middle of the answer.
                    waiting_since = time.perf_counter()
                    filler_said = False
                    while not self._synth_done.is_set():
                        waited = time.perf_counter() - waiting_since
                        if self._can_start() or waited > MAX_START_WAIT_S:
                            break
                        if not filler_said and waited > FILLER_AFTER_S:
                            filler_said = True
                            filler = self.voice.remembered(STILL_THINKING)
                            if filler is not None:
                                out.write(filler.reshape(-1, 1))
                                waiting_since += len(filler) / SAMPLE_RATE
                        try:
                            item = self.ready.get(timeout=0.05)
                        except queue.Empty:
                            continue
                        if item is _STOP:
                            self.ready.put(_STOP)
                            break
                        buffered.append(item)
                    content_started = True
                buffered.pop(0)
                now = time.perf_counter()
                if self.first_audio_at is None:
                    self.first_audio_at = now
                elif last_end is not None and now > last_end + 0.05:
                    self.gaps.append(now - last_end)
                out.write(np.concatenate([np.clip(audio, -1.0, 1.0), pause]).reshape(-1, 1))
                last_end = time.perf_counter()


def _drain(tokens: Iterable[str], on_token: Callable[[str], None]) -> Iterable[str]:
    for token in tokens:
        on_token(token)
        yield token


def _ignore(_token: str) -> None:
    pass


class Voice:
    """Public facade used by the voice app."""

    def __init__(self, voice_dir: str, log: Log):
        self.log = log
        self.engine = XttsEngine(os.path.join(voice_dir, "tony.wav"),
                                 os.path.join(voice_dir, "tony_voz.pt"), log)
        self.memory = PhraseMemory(os.path.join(voice_dir, "tony_memoria"), self.engine.voice_key)
        self.pronouncer = Pronouncer(os.path.join(voice_dir, "tony_pronunciacion.json"))
        self.busy = threading.Event()  # Set while speaking; pauses pre-recording.

    @property
    def device(self) -> str:
        return self.engine.device

    def remembered(self, phrase: str) -> Optional[np.ndarray]:
        """Audio of a fixed phrase if it is already in memory (never synthesizes)."""
        return self.memory.get(clean_for_tts(self.pronouncer.apply(phrase)))

    def say(self, text: str) -> Utterance:
        """Speak a fixed phrase and wait until it has been played."""
        self.busy.set()
        try:
            utterance = Utterance(self)
            utterance.say(text)
            utterance.finish()
            return utterance
        finally:
            self.busy.clear()

    def speak_stream(self, tokens: Iterable[str], splitter, on_token: Callable[[str], None],
                     opener: Optional[str] = None,
                     skip_first: Optional[Callable[[str], bool]] = None,
                     gpu_exclusive: bool = True) -> Utterance:
        """Speak the model's answer sentence by sentence.

        `opener` (a pre-recorded confirmation) plays immediately, before the
        model's first sentence exists. If the model also starts with a
        confirmation, `skip_first` drops it so it is not said twice.

        With `gpu_exclusive` the whole answer is generated before synthesis
        starts: the language model and XTTS share the Apple GPU, and running
        them at the same time stalled single fragments for up to 13 s in tests.
        The small model writes a full answer in 1 to 3 s, mostly hidden by the
        opener.
        """
        self.busy.set()
        utterance = Utterance(self)
        first = True

        def speak(sentence: str) -> None:
            nonlocal first
            if first and skip_first is not None and skip_first(sentence):
                first = False
                return
            first = False
            utterance.say(sentence)

        try:
            if opener:
                utterance.say(opener, short_start=False)  # plays while the model writes
            if gpu_exclusive:
                tokens = ["".join(_drain(tokens, on_token))]
                on_token = _ignore
            for token in tokens:
                on_token(token)
                for sentence in splitter.feed(token):
                    speak(sentence)
            for sentence in splitter.flush():
                speak(sentence)
        finally:
            utterance.finish()
            self.busy.clear()
        return utterance

    def prerecord(self, phrases: Iterable[str]) -> None:
        """Record frequent phrases into memory in the background (first run only)."""
        pending = []
        for phrase in phrases:
            for part in split_long(clean_for_tts(self.pronouncer.apply(phrase)), MAX_FRAGMENT_CHARS):
                if self.memory.get(part) is None:
                    pending.append(part)
        if not pending:
            return
        self.log(f"[Memoria de voz] Pregrabando {len(pending)} frases frecuentes...")
        for text in pending:
            while self.busy.is_set():
                time.sleep(0.2)
            try:
                self.memory.put(text, self.engine.synthesize(text))
            except Exception as exc:
                self.log(f"[Memoria de voz] No se pudo pregrabar '{text}': {exc}")
        self.log("[Memoria de voz] Frases frecuentes listas.")
