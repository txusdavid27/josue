"""Playback scheduling for TONY's voice (pure Python, unit tested).

XTTS on an M3 synthesizes at roughly the same speed it plays, so a long
fragment that follows a short one would leave a gap. Knowing every fragment of
the answer in advance, we compute how many must be ready before playback
starts so that the rest always arrives in time.
"""
from __future__ import annotations

from typing import List, Tuple


class SpeedEstimate:
    """Running estimate of synthesis seconds per second of audio on this Mac."""

    def __init__(self, rtf: float = 0.95, chars_per_second: float = 14.0):
        self.rtf = rtf
        self.chars_per_second = chars_per_second

    def update(self, synth_s: float, audio_s: float, chars: int = 0, alpha: float = 0.3) -> None:
        if audio_s > 0.5:
            self.rtf = (1 - alpha) * self.rtf + alpha * (synth_s / audio_s)
            if chars:
                self.chars_per_second = ((1 - alpha) * self.chars_per_second
                                         + alpha * (chars / audio_s))


COMMA_PAUSE_S = 0.03     # mid-sentence fragment boundary: barely a breath
SENTENCE_PAUSE_S = 0.12  # after a full stop


def pause_after(fragment: str) -> float:
    """Silence to play after a fragment: almost none if the sentence continues."""
    return COMMA_PAUSE_S if fragment.rstrip().endswith(",") else SENTENCE_PAUSE_S


def shorten_pauses(audio, sample_rate: int = 24000, max_pause_s: float = 0.12,
                   threshold: float = 0.015, frame_s: float = 0.01):
    """Cap silences inside a fragment (XTTS pauses ~0.3-0.5 s at commas)."""
    import numpy as np

    frame = int(frame_s * sample_rate)
    count = len(audio) // frame
    if count == 0:
        return audio
    loud = np.abs(audio[:count * frame]).reshape(count, frame).max(axis=1) > threshold
    keep = np.ones(count, dtype=bool)
    limit = max(1, int(max_pause_s / frame_s))
    run = 0
    for index in range(count):
        run = 0 if loud[index] else run + 1
        if run > limit:
            keep[index] = False
    pieces = audio[:count * frame].reshape(count, frame)[keep].reshape(-1)
    return np.concatenate([pieces, audio[count * frame:]])


def fragments_before_start(fragments: List[Tuple[int, bool]], speed: "SpeedEstimate",
                           pause_s: float = 0.12, safety: float = 0.15) -> int:
    """How many fragments must be ready before playback starts so that the rest
    of the answer is always synthesized before it is needed (no gaps).

    `fragments` lists (characters, already_in_memory) in speaking order. Once
    the first m are ready, fragment j (j >= m) is ready after the synthesis of
    fragments m..j and is needed after fragments 0..j-1 have played.
    """
    durations = [chars / speed.chars_per_second for chars, _ in fragments]
    synth = [0.0 if cached else d * speed.rtf * (1 + safety)
             for d, (_, cached) in zip(durations, fragments)]
    total = len(fragments)
    for m in range(1, total + 1):
        ready_at, needed_at, ok = 0.0, sum(durations[:m]) + pause_s * m, True
        for j in range(m, total):
            ready_at += synth[j]
            if ready_at > needed_at:
                ok = False
                break
            needed_at += durations[j] + pause_s
        if ok:
            return m
    return total
