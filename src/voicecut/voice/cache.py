"""Per-beat synthesis with a content-addressed cache.

A beat's audio is keyed by the voice's identity and the exact narration, so editing one beat re-voices
only that beat, and a re-run after a failed render costs nothing. Each cached beat is trimmed of edge
silence and normalised to the target loudness (default -14 LUFS) before it is stored.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from .. import audio
from ..script import Script
from .base import Voice

PIPELINE = 3  # bump when trimming or normalising changes, so old cache entries are not reused


@dataclass(frozen=True)
class BeatAudio:
    index: int
    path: Path
    duration: float
    loudness: float
    cached: bool
    words: tuple[tuple[str, float, float], ...] | None


def beat_key(voice: Voice, text: str, target_lufs: float, max_pause: float) -> str:
    blob = json.dumps(
        {"voice": voice.identity(), "text": text, "lufs": target_lufs, "pause": max_pause, "p": PIPELINE},
        sort_keys=True,
    )
    return hashlib.sha256(blob.encode()).hexdigest()[:24]


def synthesize_beats(
    script: Script,
    voice: Voice,
    cache_root: Path,
    target_lufs: float = -14.0,
    true_peak: float = -1.0,
    max_pause: float = 0.45,
) -> list[BeatAudio]:
    out: list[BeatAudio] = []
    cache_root.mkdir(parents=True, exist_ok=True)
    for beat in script.beats:
        key = beat_key(voice, beat.text, target_lufs, max_pause)
        wav, meta_path = cache_root / f"{key}.wav", cache_root / f"{key}.json"
        if wav.exists() and meta_path.exists():
            meta = json.loads(meta_path.read_text())
            words = tuple(tuple(w) for w in meta["words"]) if meta.get("words") else None
            out.append(BeatAudio(beat.index, wav, meta["duration"], meta["loudness"], True, words))
            continue
        print(f"  voice  beat {beat.index + 1}/{len(script.beats)}: {beat.title}", file=sys.stderr)
        synth = voice.synthesize(beat.text)
        x = audio.resample(synth.samples, synth.sr)
        x, offset = audio.trim(x)
        x, cuts = audio.tighten(x, max_pause)
        raw = wav.with_suffix(".raw.wav")
        audio.write_wav(raw, x)
        loud = audio.normalize_file(raw, wav, target_lufs, true_peak)
        raw.unlink()
        dur = len(x) / audio.SR
        words = None
        if synth.words is not None:

            def shift(t: float, offset: float = offset, cuts: list[tuple[float, float]] = cuts) -> float:
                t -= offset
                return t - sum(d for at, d in cuts if at < t)

            words = tuple((w, round(max(0.0, shift(a)), 4), round(min(dur, shift(b)), 4)) for w, a, b in synth.words)
        meta_path.write_text(
            json.dumps(
                {"duration": dur, "loudness": loud.integrated, "voice": voice.spec, "text": beat.text, "words": words},
                indent=1,
            )
        )
        out.append(BeatAudio(beat.index, wav, dur, loud.integrated, False, words))
    return out
