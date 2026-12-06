from pathlib import Path

import numpy as np

from voicecut import audio


def tone(seconds: float, db: float = -12.0, f: float = 220.0) -> np.ndarray:
    t = np.arange(int(seconds * audio.SR)) / audio.SR
    return (10 ** (db / 20) * np.sin(2 * np.pi * f * t)).astype(np.float32)


def test_normalize_hits_the_target(tmp_path: Path) -> None:
    src = audio.write_wav(tmp_path / "a.wav", tone(3.0, -30))
    out = audio.normalize_file(src, tmp_path / "b.wav", -14.0, -1.0)
    assert abs(out.integrated - -14.0) < 0.3
    assert out.true_peak <= -0.9


def test_trim_reports_what_it_cut() -> None:
    x = np.concatenate([np.zeros(audio.SR // 2, np.float32), tone(1.0), np.zeros(audio.SR, np.float32)])
    y, offset = audio.trim(x)
    assert abs(offset - 0.47) < 0.02
    assert abs(len(y) / audio.SR - 1.06) < 0.03


def test_tighten_closes_long_pauses_only() -> None:
    x = np.concatenate(
        [
            tone(0.5),
            np.zeros(int(0.9 * audio.SR), np.float32),
            tone(0.5),
            np.zeros(int(0.2 * audio.SR), np.float32),
            tone(0.5),
        ]
    )
    y, cuts = audio.tighten(x, 0.45)
    assert len(cuts) == 1
    assert abs(cuts[0][1] - 0.45) < 0.02
    assert abs((len(x) - len(y)) / audio.SR - 0.45) < 0.02


def test_silences_and_loudness_are_measured_by_ffmpeg(tmp_path: Path) -> None:
    x = np.concatenate([tone(1.0), np.zeros(int(1.2 * audio.SR), np.float32), tone(1.0)])
    p = audio.write_wav(tmp_path / "s.wav", x)
    gaps = audio.silences(p, 0.6, -45)
    assert len(gaps) == 1 and abs(gaps[0][0] - 1.0) < 0.05
    assert audio.measure(p).integrated < -10
