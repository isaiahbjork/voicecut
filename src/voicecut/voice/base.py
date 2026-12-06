from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from ..errors import VoiceError

ENGINES = ("kokoro", "fish", "test")


@dataclass(frozen=True)
class Synth:
    """One beat of speech: mono float32 samples at `sr`.

    `words` is filled only by voices that know their own timing (the test voice); real voices are
    timed afterwards by the aligner.
    """

    samples: np.ndarray
    sr: int
    words: tuple[tuple[str, float, float], ...] | None = field(default=None)


class Voice(Protocol):
    @property
    def spec(self) -> str:
        """The spec string, e.g. `kokoro:am_michael@1.05`."""

    def identity(self) -> dict[str, object]:
        """Everything that changes the audio. It is hashed into the per-beat cache key."""

    def synthesize(self, text: str) -> Synth: ...


def parse_voice_spec(spec: str) -> tuple[str, str, float]:
    engine, _, rest = spec.strip().partition(":")
    engine = engine.lower()
    if engine not in ENGINES:
        raise VoiceError(f"unknown voice {spec!r}; use kokoro:<voice>, fish:<voice id> or test")
    name, _, speed_s = rest.partition("@")
    try:
        speed = float(speed_s) if speed_s else 1.0
    except ValueError as e:
        raise VoiceError(f"voice {spec!r}: speed after '@' must be a number") from e
    if not 0.5 <= speed <= 2.0:
        raise VoiceError(f"voice {spec!r}: speed {speed} is outside 0.5 to 2.0")
    if engine == "fish" and not name:
        raise VoiceError("fish voice needs a voice id: fish:<reference_id> (from fish.audio, or your own clone)")
    return engine, name, speed
