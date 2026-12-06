"""A deterministic stand-in voice for tests. It is not speech.

Each word becomes a short tone burst whose length follows the word's letters, with gaps between words
and a longer one after a full stop. Because it knows exactly when each word starts and ends, unit tests
can exercise captions, the mix and QA without a model or an aligner.
"""

from __future__ import annotations

import numpy as np

from .base import Synth

SR = 24_000


class TestVoice:
    __test__ = False  # not a pytest class

    def __init__(self, speed: float = 1.0) -> None:
        self.speed = speed

    @property
    def spec(self) -> str:
        return "test" if self.speed == 1.0 else f"test:@{self.speed}"

    def identity(self) -> dict[str, object]:
        return {"engine": "test", "speed": self.speed, "v": 1}

    def synthesize(self, text: str) -> Synth:
        t = 0.0
        parts: list[np.ndarray] = []
        words: list[tuple[str, float, float]] = []
        for i, w in enumerate(text.split()):
            d = (0.12 + 0.055 * len(w)) / self.speed
            n = int(d * SR)
            tt = np.arange(n) / SR
            f = 180 + 40 * (i % 5)
            env = np.minimum(1.0, np.minimum(tt / 0.015, (d - tt) / 0.03))
            parts.append((0.3 * np.sin(2 * np.pi * f * tt) * env).astype(np.float32))
            words.append((w, round(t, 4), round(t + d, 4)))
            t += d
            gap = 0.32 if w.endswith((".", "?", "!")) else 0.06
            parts.append(np.zeros(int(gap / self.speed * SR), dtype=np.float32))
            t += int(gap / self.speed * SR) / SR
        samples = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
        return Synth(samples=samples, sr=SR, words=tuple(words))
