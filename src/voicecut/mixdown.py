"""The soundtrack: beats laid on the timeline, a music bed ducked under the voice, one loudness pass.

Stems are kept (narration.wav, bed.wav) so QA can measure the voice and the bed separately.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import audio
from .captions import TimedWord
from .config import AudioCfg, asset
from .voice.cache import BeatAudio

SR = audio.SR


@dataclass(frozen=True)
class Mix:
    narration: Path
    bed: Path | None
    mix: Path
    loudness: audio.Loudness
    speech: list[tuple[float, float]]
    bed_gain_db: tuple[float, float] | None  # (under the voice, in the open)


def speech_spans(words: list[TimedWord], bridge: float = 0.35) -> list[tuple[float, float]]:
    """Where the voice is speaking; gaps shorter than `bridge` count as speech."""
    spans: list[tuple[float, float]] = []
    for w in words:
        a, b = w.start - 0.05, w.end + 0.05
        if spans and a - spans[-1][1] < bridge:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    return spans


def envelope(
    n: int,
    spans: list[tuple[float, float]],
    under_db: float,
    open_db: float,
    attack: float = 0.08,
    release: float = 0.35,
) -> np.ndarray:
    """Gain in dB per sample: `under_db` while speaking, `open_db` otherwise, with ramps either side."""
    g = np.full(n, open_db, dtype=np.float32)
    for a, b in spans:
        ia, ib = max(0, int((a - attack) * SR)), min(n, int((b + release) * SR))
        g[ia:ib] = under_db
        ra = np.arange(max(0, ia), min(n, int(a * SR)))  # duck in before the word
        if ra.size:
            g[ra] = np.minimum(g[ra], open_db + (under_db - open_db) * (ra - ia) / max(1, ra.size))
        rb = np.arange(max(0, int(b * SR)), ib)  # recover after it
        if rb.size:
            g[rb] = np.minimum(g[rb], under_db + (open_db - under_db) * (rb - rb[0]) / max(1, rb.size))
    return g


def loop_to(x: np.ndarray, n: int, xfade: float = 0.5) -> np.ndarray:
    """Repeat a stereo bed to `n` samples with a crossfade at each seam."""
    if len(x) >= n:
        return x[:n]
    k = int(xfade * SR)
    out = x.copy()
    ramp = np.linspace(0, 1, k, dtype=np.float32)[:, None]
    while len(out) < n:
        head = x[:k] * ramp
        out[-k:] = out[-k:] * (1 - ramp) + head
        out = np.concatenate([out, x[k:]])
    return out[:n]


def build_mix(
    out_dir: Path,
    beats: list[BeatAudio],
    beat_start: list[float],
    total: float,
    words: list[TimedWord],
    cfg: AudioCfg,
    bed_path: Path | None = None,
) -> Mix:
    n = int(total * SR)
    voice = np.zeros(n, dtype=np.float32)
    for ba, t0 in zip(beats, beat_start, strict=True):
        x = audio.read_audio(ba.path)
        i = int(t0 * SR)
        voice[i : i + len(x)] += x[: max(0, n - i)]
    narration = audio.write_wav(out_dir / "narration.wav", voice)
    spans = speech_spans(words)

    bed_file = bed_path or (asset(cfg.bed) if cfg.bed else None)
    bed_out: Path | None = None
    gains: tuple[float, float] | None = None
    if bed_file:
        bed = loop_to(audio.read_audio(bed_file, channels=2), n)
        fade = int(1.5 * SR)
        bed[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
        raw = audio.write_wav(out_dir / "bed.raw.wav", bed)
        vo_lufs = audio.measure(narration).integrated
        bed_lufs = audio.measure(raw).integrated
        raw.unlink()
        under = (vo_lufs - cfg.duck_db) - bed_lufs
        opened = (vo_lufs - cfg.open_db) - bed_lufs
        gains = (round(under, 2), round(opened, 2))
        env = 10 ** (envelope(n, spans, under, opened) / 20)
        bed = bed * env[:, None]
        bed_out = audio.write_wav(out_dir / "bed.wav", bed)
        mixed = np.stack([voice, voice], axis=1) + bed
    else:
        mixed = np.stack([voice, voice], axis=1)
    peak = float(np.max(np.abs(mixed))) or 1.0
    raw_mix = audio.write_wav(out_dir / "mix.raw.wav", mixed / max(1.0, peak))  # keep headroom before the meter
    final = out_dir / "mix.wav"
    loud = audio.normalize_file(raw_mix, final, cfg.lufs, cfg.true_peak)
    raw_mix.unlink()
    return Mix(narration, bed_out, final, loud, spans, gains)
