"""Voices: Kokoro-82M on the CPU (default, no key), Fish Audio on your key, and a test voice for unit tests."""

from __future__ import annotations

from .base import Synth, Voice, parse_voice_spec
from .cache import synthesize_beats


def get_voice(spec: str) -> Voice:
    """`kokoro:am_michael`, `kokoro:af_heart@1.1` (speed), `fish:<voice id>`, or `test`."""
    engine, name, speed = parse_voice_spec(spec)
    if engine == "kokoro":
        from .kokoro import KokoroVoice

        return KokoroVoice(name or "af_heart", speed)
    if engine == "fish":
        from .fish import FishVoice

        return FishVoice(name, speed)
    from .testvoice import TestVoice

    return TestVoice(speed)


__all__ = ["Synth", "Voice", "get_voice", "synthesize_beats"]
