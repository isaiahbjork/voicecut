"""Kokoro-82M (Apache-2.0) through kokoro-onnx, on the CPU. The default voice: no key, no account.

The model (325 MB) and voice pack (28 MB) download once to ~/.cache/voicecut/kokoro, checked by SHA-256.
"""

from __future__ import annotations

import hashlib
import os
import sys
from functools import cache
from pathlib import Path
from typing import Any

import httpx

from ..errors import VoiceError
from .base import Synth

RELEASE = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"
FILES = {
    "kokoro-v1.0.onnx": "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}
LANGS = {"a": "en-us", "b": "en-gb"}


def cache_dir() -> Path:
    return Path(os.environ.get("VOICECUT_MODELS", Path.home() / ".cache" / "voicecut"))


def _fetch(name: str, sha: str) -> Path:
    path = cache_dir() / "kokoro" / name
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".part")
    print(f"voicecut: downloading {name} (once) to {path.parent}", file=sys.stderr)
    h = hashlib.sha256()
    with httpx.stream("GET", f"{RELEASE}/{name}", follow_redirects=True, timeout=60) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
                h.update(chunk)
    if h.hexdigest() != sha:
        tmp.unlink(missing_ok=True)
        raise VoiceError(f"{name}: checksum mismatch after download; try again")
    tmp.replace(path)
    return path


@cache
def _model() -> Any:
    from kokoro_onnx import Kokoro

    return Kokoro(
        str(_fetch("kokoro-v1.0.onnx", FILES["kokoro-v1.0.onnx"])),
        str(_fetch("voices-v1.0.bin", FILES["voices-v1.0.bin"])),
    )


class KokoroVoice:
    def __init__(self, name: str, speed: float = 1.0) -> None:
        if name[:1] not in LANGS:
            raise VoiceError(f"kokoro voice {name!r}: voicecut uses the English voices (af_*, am_*, bf_*, bm_*)")
        self.name = name
        self.speed = speed

    @property
    def spec(self) -> str:
        return f"kokoro:{self.name}" + (f"@{self.speed:g}" if self.speed != 1.0 else "")

    def identity(self) -> dict[str, object]:
        return {"engine": "kokoro", "model": "kokoro-v1.0.onnx", "voice": self.name, "speed": self.speed}

    def synthesize(self, text: str) -> Synth:
        model = _model()
        if self.name not in model.get_voices():
            raise VoiceError(f"kokoro has no voice {self.name!r}; try af_heart, am_michael, bf_emma, bm_george")
        samples, sr = model.create(text, voice=self.name, speed=self.speed, lang=LANGS[self.name[0]])
        return Synth(samples=samples, sr=int(sr))
