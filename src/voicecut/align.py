"""Word timings: faster-whisper listens to each voiced beat, and its timings are laid onto the script's words.

Whisper's text is never shown. Captions always use the script's spelling ("Hearthwood", "$4,000"), and
Whisper only says when each word was spoken. Words are matched with a diff; where the two disagree
("four thousand dollars" for "$4,000"), the heard span's time is shared out over the script words by
length. The share of words heard exactly is reported, because a low number means the voice skipped or
garbled part of the script.
"""

from __future__ import annotations

import difflib
import json
import os
from dataclasses import asdict, dataclass
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np

from . import audio
from .script import Beat, norm_word
from .voice.cache import BeatAudio


@dataclass(frozen=True)
class Word:
    beat: int
    text: str  # as written in the script
    start: float  # seconds from the start of the beat audio
    end: float
    heard: bool  # whisper heard this exact word


@cache
def _whisper() -> Any:
    from faster_whisper import WhisperModel

    root = Path(os.environ.get("VOICECUT_MODELS", Path.home() / ".cache" / "voicecut")) / "whisper"
    name = os.environ.get("VOICECUT_WHISPER", "base.en")
    return WhisperModel(name, device="cpu", compute_type="int8", download_root=str(root))


def hear(path: Path, prompt: str) -> list[tuple[str, float, float]]:
    """Whisper's words with start and end seconds. The script is the prompt, so names come back closer."""
    x = audio.read_audio(path, sr=16_000)
    segments, _ = _whisper().transcribe(
        x.astype(np.float32),
        language="en",
        word_timestamps=True,
        beam_size=5,
        vad_filter=False,
        condition_on_previous_text=False,
        initial_prompt=prompt[:400],
    )
    return [(w.word.strip(), float(w.start), float(w.end)) for s in segments for w in (s.words or [])]


def lay_onto_script(beat: Beat, heard: list[tuple[str, float, float]], duration: float) -> list[Word]:
    """Give every script word a start and end from what was heard."""
    script = beat.words
    a = [norm_word(w) for w in script]
    b = [norm_word(w) for w, _, _ in heard]
    times: list[tuple[float, float] | None] = [None] * len(script)
    exact = [False] * len(script)
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                times[i1 + k] = (heard[j1 + k][1], heard[j1 + k][2])
                exact[i1 + k] = True
        elif op == "replace":
            lo, hi = heard[j1][1], heard[j2 - 1][2]
            _share(script, times, i1, i2, lo, hi)
    # words Whisper did not hear at all: share the gap between their neighbours
    i = 0
    while i < len(script):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(script) and times[j] is None:
            j += 1
        lo = times[i - 1][1] if i > 0 and times[i - 1] else 0.0  # type: ignore[index]
        hi = times[j][0] if j < len(script) and times[j] else duration  # type: ignore[index]
        _share(script, times, i, j, lo, max(lo, hi))
        i = j
    words: list[Word] = []
    prev_end = 0.0
    for k, w in enumerate(script):
        s, e = times[k] or (prev_end, prev_end)
        s = min(max(s, prev_end), max(0.0, duration - 0.06))
        e = min(max(e, s + 0.06), duration)
        words.append(Word(beat.index, w, round(s, 3), round(e, 3), exact[k]))
        prev_end = e
    return words


def _share(script: list[str], times: list[tuple[float, float] | None], i1: int, i2: int, lo: float, hi: float) -> None:
    weights = [max(1, len(norm_word(w))) for w in script[i1:i2]]
    total = sum(weights)
    t = lo
    for k, wgt in enumerate(weights):
        d = (hi - lo) * wgt / total
        times[i1 + k] = (t, t + d)
        t += d


def align_beats(beats: list[Beat], audios: list[BeatAudio]) -> list[list[Word]]:
    """Word timings per beat, relative to each beat's own audio."""
    out = []
    for beat, ba in zip(beats, audios, strict=True):
        if ba.words is not None:  # the test voice knows its own timing
            out.append([Word(beat.index, w, s, e, True) for (w, s, e) in ba.words])
            continue
        cached = ba.path.with_suffix(".words.json")  # next to the cached beat audio, same key
        if cached.exists():
            out.append([Word(**w) for w in json.loads(cached.read_text())])
            continue
        words = lay_onto_script(beat, hear(ba.path, beat.text), ba.duration)
        cached.write_text(json.dumps([asdict(w) for w in words]))
        out.append(words)
    return out
