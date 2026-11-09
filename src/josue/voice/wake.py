"""Wake word detection on transcripts and an energy-based voice activity detector.

Both are pure Python so they can be unit tested without a microphone.
"""
from __future__ import annotations

import re
from collections import deque
from typing import Deque, List, Optional, Sequence, Tuple

# Whisper writes the name in several ways: Tony, Toni, Tonny, Tóni...
DEFAULT_WAKE_PATTERN = r"t[oó]n{1,2}[iíyý]"


class WakeWord:
    def __init__(self, pattern: str = DEFAULT_WAKE_PATTERN):
        self.regex = re.compile(r"(?<!\w)(?:" + pattern + r")(?!\w)", re.IGNORECASE)
        self._with_punctuation = re.compile(
            r"[\s,]*(?<!\w)(?:" + pattern + r")(?!\w)[\s,.;:!¡?¿…]*", re.IGNORECASE)

    def split(self, transcript: str) -> Tuple[bool, str]:
        """Return (heard_wake_word, request_after_it).

        "Oye Tony, ¿qué hora es?" -> (True, "¿qué hora es?")
        "¡Tony!"                  -> (True, "")
        "Hablaba con mi hermano"  -> (False, "")
        """
        matches = list(self.regex.finditer(transcript))
        if not matches:
            return False, ""
        rest = transcript[matches[-1].end():]
        rest = re.sub(r"^[\s,.;:!¡?¿…-]+", "", rest).strip()
        if re.fullmatch(r"[\s,.;:!¡?¿…-]*", rest):
            rest = ""
        return True, rest

    def strip(self, transcript: str) -> str:
        """Remove every occurrence of the wake word (for follow-up turns)."""
        text = self._with_punctuation.sub(" ", transcript)
        text = re.sub(r"^[\s,.;:!¡…-]+", "", text)
        return re.sub(r"\s{2,}", " ", text).strip()


class EnergyVAD:
    """Frame-by-frame speech segmentation with an adaptive noise floor.

    feed() receives one audio frame plus its RMS level and returns the list of
    frames of a finished utterance (with a short pre-roll) once the speaker has
    been silent for `end_silence_s`.
    """

    def __init__(self, frame_s: float = 0.03, start_s: float = 0.09, end_silence_s: float = 0.9,
                 min_speech_s: float = 0.25, max_utterance_s: float = 20.0,
                 preroll_s: float = 0.3, threshold_ratio: float = 3.0,
                 min_threshold: float = 0.006, noise_alpha: float = 0.05):
        self.frame_s = frame_s
        self.start_frames = max(1, round(start_s / frame_s))
        self.end_frames = max(1, round(end_silence_s / frame_s))
        self.min_frames = max(1, round(min_speech_s / frame_s))
        self.max_frames = max(1, round(max_utterance_s / frame_s))
        self.threshold_ratio = threshold_ratio
        self.min_threshold = min_threshold
        self.noise_alpha = noise_alpha
        self.noise = min_threshold / threshold_ratio
        self._preroll: Deque = deque(maxlen=max(1, round(preroll_s / frame_s)))
        self.reset()

    @property
    def threshold(self) -> float:
        return max(self.min_threshold, self.noise * self.threshold_ratio)

    def calibrate(self, levels: Sequence[float], max_noise: float = 0.02) -> None:
        """Set the noise floor from a few seconds of room audio.

        Uses a low percentile, so someone talking during calibration does not
        raise the threshold, and caps it so TONY can still hear normal speech.
        """
        if levels:
            ordered = sorted(levels)
            self.noise = min(max_noise, ordered[len(ordered) // 5])

    def reset(self) -> None:
        self.in_speech = False
        self._loud = 0
        self._silence = 0
        self._frames: List = []
        self._preroll.clear()

    def feed(self, frame, level: float) -> Optional[List]:
        threshold = self.threshold
        if not self.in_speech:
            self._preroll.append(frame)
            if level > threshold:
                self._loud += 1
            else:
                self._loud = 0
                self.noise = (1 - self.noise_alpha) * self.noise + self.noise_alpha * level
            if self._loud >= self.start_frames:
                self.in_speech = True
                self._frames = list(self._preroll)
                self._silence = 0
            return None

        self._frames.append(frame)
        # Hysteresis: once speaking, softer sounds still count as speech.
        self._silence = 0 if level > threshold * 0.6 else self._silence + 1
        if self._silence >= self.end_frames or len(self._frames) >= self.max_frames:
            frames = self._frames
            voiced = len(frames) - self._silence
            self.reset()
            return frames if voiced >= self.min_frames else None
        return None
