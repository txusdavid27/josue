"""Always-on microphone: frames -> energy VAD -> utterances -> Faster-Whisper.

The microphone is muted while TONY speaks, so he never hears (and wakes up
with) his own voice.
"""
from __future__ import annotations

import queue
import time
from contextlib import contextmanager
from typing import Iterator, Optional

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

from .wake import EnergyVAD

SAMPLE_RATE = 16000
FRAME_S = 0.03
FRAME_SAMPLES = int(SAMPLE_RATE * FRAME_S)


class Listener:
    def __init__(self, whisper_size: str = "base", end_silence_s: float = 0.9,
                 hotwords: str = "Tony"):
        self.whisper = WhisperModel(whisper_size, device="cpu", compute_type="int8")
        self.vad = EnergyVAD(frame_s=FRAME_S, end_silence_s=end_silence_s)
        self.hotwords = hotwords
        self.frames: "queue.Queue" = queue.Queue()
        self.muted = False
        self.stream: Optional[sd.InputStream] = None

    # -------------------------------------------------------------- microphone
    def _callback(self, indata, frames, time_info, status) -> None:
        if not self.muted:
            self.frames.put(indata[:, 0].copy())

    def start(self) -> None:
        self.stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                     blocksize=FRAME_SAMPLES, callback=self._callback)
        self.stream.start()

    def stop(self) -> None:
        if self.stream is not None:
            self.stream.stop()
            self.stream.close()
            self.stream = None

    def calibrate(self, seconds: float = 1.5) -> float:
        """Measure room noise so the VAD threshold adapts to this room."""
        levels = []
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            try:
                frame = self.frames.get(timeout=0.2)
            except queue.Empty:
                continue
            levels.append(float(np.sqrt(np.mean(frame * frame))))
        self.vad.calibrate(levels)
        return self.vad.threshold

    @contextmanager
    def muted_while(self, tail_s: float = 0.35) -> Iterator[None]:
        """Stop listening while TONY talks, then drop any echo that slipped in."""
        self.muted = True
        try:
            yield
        finally:
            time.sleep(tail_s)
            self._drain()
            self.vad.reset()
            self.muted = False

    def _drain(self) -> None:
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                return

    # -------------------------------------------------------------- utterances
    def next_utterance(self, timeout_s: Optional[float] = None) -> Optional[np.ndarray]:
        """Block until someone speaks and goes silent. Returns 16 kHz float32 audio.

        With `timeout_s`, returns None if nobody STARTS speaking within that time.
        """
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        while True:
            if deadline is not None and not self.vad.in_speech and time.monotonic() > deadline:
                return None
            try:
                frame = self.frames.get(timeout=0.1)
            except queue.Empty:
                continue
            level = float(np.sqrt(np.mean(frame * frame)))
            frames = self.vad.feed(frame, level)
            if frames:
                return np.concatenate(frames)

    def transcribe(self, audio: np.ndarray) -> str:
        segments, _ = self.whisper.transcribe(
            audio, language="es", beam_size=1, vad_filter=True,
            condition_on_previous_text=False, hotwords=self.hotwords)
        return " ".join(segment.text for segment in segments).strip()
