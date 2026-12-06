"""Fish Audio text-to-speech, on your own key (FISH_API_KEY).

Written against Fish's documented REST API (POST /v1/tts, docs.fish.audio). It has not been run against
the live service from this repo: the sample videos use Kokoro. Use library voices that are cleared for
commercial use, or your own clone.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import httpx

from ..audio import read_audio
from ..errors import VoiceError
from .base import Synth

API = "https://api.fish.audio/v1/tts"
DEFAULT_MODEL = "s3-pro"
SR = 44_100


class FishVoice:
    def __init__(self, reference_id: str, speed: float = 1.0, *, client: httpx.Client | None = None) -> None:
        self.reference_id = reference_id
        self.speed = speed
        self.model = os.environ.get("FISH_MODEL", DEFAULT_MODEL)
        self._client = client

    @property
    def spec(self) -> str:
        return f"fish:{self.reference_id}" + (f"@{self.speed:g}" if self.speed != 1.0 else "")

    def identity(self) -> dict[str, object]:
        return {"engine": "fish", "model": self.model, "voice": self.reference_id, "speed": self.speed}

    def request(self, text: str) -> dict[str, object]:
        """The JSON body sent to /v1/tts."""
        return {
            "text": text,
            "reference_id": self.reference_id,
            "format": "wav",
            "sample_rate": SR,
            "normalize": True,
            "latency": "normal",
            "prosody": {"speed": self.speed, "volume": 0},
        }

    def synthesize(self, text: str) -> Synth:
        key = os.environ.get("FISH_API_KEY")
        if not key:
            raise VoiceError("FISH_API_KEY is not set; put it in .env or use a kokoro voice (no key needed)")
        client = self._client or httpx.Client(timeout=httpx.Timeout(120, connect=10))
        try:
            r = client.post(
                API,
                json=self.request(text),
                headers={"Authorization": f"Bearer {key}", "model": self.model},
            )
        except httpx.HTTPError as e:
            raise VoiceError(f"Fish Audio request failed: {e}") from e
        finally:
            if client is not self._client:  # ours, not one the caller passed in
                client.close()
        if r.status_code != 200:
            raise VoiceError(_explain(r))
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "fish.wav"
            p.write_bytes(r.content)
            samples = read_audio(p, sr=SR)
        if samples.size == 0:
            raise VoiceError("Fish Audio returned no audio")
        return Synth(samples=samples, sr=SR)


def _explain(r: httpx.Response) -> str:
    try:
        body = r.json()
        msg = body.get("message") or body.get("detail") or r.text
    except ValueError:
        msg = r.text[:200]
    hint = {
        401: "the key was rejected; check FISH_API_KEY",
        402: "the Fish account has no balance left",
        403: "this key cannot use that voice or model",
        422: "Fish rejected the request body",
        429: "rate limited; wait and run again (finished beats are cached)",
        503: "Fish is overloaded; run again (finished beats are cached)",
    }.get(r.status_code, "unexpected response")
    return f"Fish Audio {r.status_code}: {hint} ({msg})"
