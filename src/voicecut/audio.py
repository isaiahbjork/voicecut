"""Audio plumbing: WAV in and out, loudness measured by ffmpeg's EBU R128 meter, silence, and the mix.

Everything is mono or stereo float32 numpy at 48 kHz once it enters the pipeline. Loudness is always
measured by ffmpeg (`ebur128`), never estimated, so the number QA reports is the number a platform sees.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .errors import RenderError, ToolMissing

SR = 48_000


def ffmpeg_bin() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise ToolMissing("ffmpeg not found; install it (brew install ffmpeg / apt install ffmpeg)")
    return exe


def run_ffmpeg(args: list[str]) -> str:
    """Run ffmpeg and return stderr (where its meters print)."""
    p = subprocess.run([ffmpeg_bin(), "-hide_banner", "-nostats", *args], capture_output=True, text=True)
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-6:])
        raise RenderError(f"ffmpeg failed ({' '.join(args[:6])} ...):\n{tail}")
    return p.stderr


def read_audio(path: Path, sr: int = SR, channels: int = 1) -> np.ndarray:
    """Decode any audio file to float32 at `sr`, shape (n,) for mono or (n, 2) for stereo."""
    raw = subprocess.run(
        [ffmpeg_bin(), "-v", "error", "-i", str(path), "-f", "f32le", "-ac", str(channels), "-ar", str(sr), "-"],
        capture_output=True,
        check=False,
    )
    if raw.returncode != 0:
        raise RenderError(f"could not decode {path}: {raw.stderr.decode(errors='replace').strip()}")
    x = np.frombuffer(raw.stdout, dtype=np.float32).copy()
    return x.reshape(-1, channels) if channels > 1 else x


def write_wav(path: Path, x: np.ndarray, sr: int = SR) -> Path:
    """16-bit PCM WAV. Clips at full scale; callers normalise first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ch = 1 if x.ndim == 1 else x.shape[1]
    pcm = (np.clip(x, -1.0, 1.0) * 32767.0).round().astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    return path


def resample(x: np.ndarray, sr_from: int, sr_to: int = SR) -> np.ndarray:
    """Band-limited resample through ffmpeg (swr, long filter), mono."""
    if sr_from == sr_to:
        return x.astype(np.float32)
    p = subprocess.run(
        [
            ffmpeg_bin(),
            "-v",
            "error",
            "-f",
            "f32le",
            "-ar",
            str(sr_from),
            "-ac",
            "1",
            "-i",
            "-",
            "-af",
            "aresample=filter_size=64",
            "-f",
            "f32le",
            "-ar",
            str(sr_to),
            "-ac",
            "1",
            "-",
        ],
        input=x.astype(np.float32).tobytes(),
        capture_output=True,
        check=True,
    )
    return np.frombuffer(p.stdout, dtype=np.float32).copy()


@dataclass(frozen=True)
class Loudness:
    integrated: float  # LUFS
    true_peak: float  # dBTP
    lra: float  # LU


def measure(path: Path) -> Loudness:
    """Integrated loudness, true peak and loudness range, from ffmpeg's EBU R128 meter."""
    err = run_ffmpeg(["-i", str(path), "-map", "0:a:0", "-af", "ebur128=peak=true", "-f", "null", "-"])
    summary = err[err.rfind("Summary:") :]
    i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", summary)
    lra = re.search(r"LRA:\s+(-?[\d.]+) LU", summary)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", summary)
    if not i or not tp:
        raise RenderError(f"could not read loudness of {path}")

    def num(s: str) -> float:
        return float("-inf") if s == "-inf" else float(s)

    return Loudness(num(i.group(1)), num(tp.group(1)), float(lra.group(1)) if lra else 0.0)


def momentary(path: Path) -> list[tuple[float, float]]:
    """(time s, momentary loudness LUFS) every 100 ms: the meter QA uses to check the bed under the voice."""
    err = run_ffmpeg(
        ["-i", str(path), "-af", "ebur128=metadata=1,ametadata=mode=print:key=lavfi.r128.M", "-f", "null", "-"]
    )
    times = [float(t) for t in re.findall(r"pts_time:([\d.]+)", err)]
    values = [float(v) for v in re.findall(r"lavfi\.r128\.M=(-?[\d.]+|-inf)", err.replace("=-inf", "=-120"))]
    return list(zip(times, values, strict=False))


def silences(path: Path, min_len: float, floor_db: float) -> list[tuple[float, float]]:
    """Stretches quieter than `floor_db` for at least `min_len` seconds (ffmpeg silencedetect)."""
    err = run_ffmpeg(["-i", str(path), "-af", f"silencedetect=noise={floor_db}dB:d={min_len}", "-f", "null", "-"])
    starts = [float(s) for s in re.findall(r"silence_start: (-?[\d.]+)", err)]
    ends = [float(s) for s in re.findall(r"silence_end: (-?[\d.]+)", err)]
    if len(ends) < len(starts):  # silence runs to the end of the file
        ends.append(duration(path))
    return [(max(0.0, a), b) for a, b in zip(starts, ends, strict=True)]


def duration(path: Path) -> float:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(p.stdout.strip())


def trim(x: np.ndarray, sr: int = SR, floor_db: float = -50.0, pad: float = 0.03) -> tuple[np.ndarray, float]:
    """Cut leading and trailing silence, keeping `pad` seconds, so gaps between beats are ours to set.

    Returns the trimmed samples and how many seconds were cut from the front.
    """
    win = max(1, int(sr * 0.01))
    n = x.size // win
    if n == 0:
        return x, 0.0
    rms = np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    loud = np.nonzero(20 * np.log10(rms) > floor_db)[0]
    if loud.size == 0:
        return x[:0], 0.0
    a = max(0, int(loud[0]) * win - int(pad * sr))
    b = min(x.size, (int(loud[-1]) + 1) * win + int(pad * sr))
    return x[a:b], a / sr


def tighten(
    x: np.ndarray, max_pause: float, sr: int = SR, floor_db: float = -45.0
) -> tuple[np.ndarray, list[tuple[float, float]]]:
    """Shorten pauses inside a beat to `max_pause` seconds, the way an editor closes up a read.

    Returns the samples and the cuts made, as (time in the input, seconds removed).
    """
    win = int(sr * 0.01)
    n = x.size // win
    if n == 0:
        return x, []
    rms = np.sqrt(np.mean(x[: n * win].reshape(n, win) ** 2, axis=1) + 1e-12)
    quiet = 20 * np.log10(rms) < floor_db
    keep = int(max_pause / 0.01)
    pieces, cuts, i, last = [], [], 0, 0
    while i < n:
        if not quiet[i]:
            i += 1
            continue
        j = i
        while j < n and quiet[j]:
            j += 1
        if j - i > keep and i > 0 and j < n:  # interior pauses only; edges are trimmed elsewhere
            a = (i + keep // 2) * win
            b = (j - (keep - keep // 2)) * win
            fade = min(win, a - last)
            seg = x[last:a].copy()
            if fade > 0:
                seg[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
            pieces.append(seg)
            cuts.append((a / sr, (b - a) / sr))
            last = b
        i = j
    pieces.append(x[last:])
    return (np.concatenate(pieces) if cuts else x), cuts


def gain_db(x: np.ndarray, db: float) -> np.ndarray:
    return (x * (10 ** (db / 20))).astype(np.float32)


def normalize_file(src: Path, dst: Path, target: float, true_peak: float) -> Loudness:
    """Linear gain to `target` LUFS, then a true-peak limiter if the gain pushed peaks over the ceiling.

    Linear gain keeps the voice's dynamics; ffmpeg's one-pass loudnorm would ride the level instead.
    """
    before = measure(src)
    if before.integrated == float("-inf"):
        raise RenderError(f"{src} is silent; nothing to normalise")
    g = target - before.integrated
    ceiling = 10 ** ((true_peak - 0.3) / 20)
    filters = [f"volume={g:.3f}dB"]
    if before.true_peak + g > true_peak:
        filters.append(f"alimiter=limit={ceiling:.4f}:attack=1:release=60:level=disabled")
    run_ffmpeg(["-y", "-i", str(src), "-af", ",".join(filters), "-ar", str(SR), "-c:a", "pcm_s16le", str(dst)])
    after = measure(dst)
    # the limiter can shave a little loudness; one correction pass brings it back on target
    if abs(after.integrated - target) > 0.3:
        tmp = dst.with_suffix(".tmp.wav")
        g2 = target - after.integrated
        run_ffmpeg(
            [
                "-y",
                "-i",
                str(dst),
                "-af",
                f"volume={g2:.3f}dB,alimiter=limit={ceiling:.4f}:level=disabled",
                "-ar",
                str(SR),
                "-c:a",
                "pcm_s16le",
                str(tmp),
            ]
        )
        tmp.replace(dst)
        after = measure(dst)
    return after
