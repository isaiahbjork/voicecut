"""The Fish Audio adapter, against a transport that answers like the documented API (fixtures built from the docs,
docs.fish.audio, not a recording)."""

import io
import json
import wave

import httpx
import numpy as np
import pytest

from voicecut.errors import VoiceError
from voicecut.voice.fish import FishVoice


def wav_bytes(seconds: float = 0.5, sr: int = 44_100) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        t = np.arange(int(seconds * sr)) / sr
        w.writeframes((0.3 * np.sin(2 * np.pi * 200 * t) * 32767).astype("<i2").tobytes())
    return buf.getvalue()


def test_request_shape_and_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FISH_API_KEY", "test-key")
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["model"] = req.headers["model"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, content=wav_bytes(), headers={"content-type": "audio/wav"})

    v = FishVoice("voice-123", 1.1, client=httpx.Client(transport=httpx.MockTransport(handler)))
    out = v.synthesize("Hello there.")
    assert seen["url"] == "https://api.fish.audio/v1/tts"
    assert seen["auth"] == "Bearer test-key"
    assert seen["model"] == "s3-pro"
    assert seen["body"] == {
        "text": "Hello there.",
        "reference_id": "voice-123",
        "format": "wav",
        "sample_rate": 44100,
        "normalize": True,
        "latency": "normal",
        "prosody": {"speed": 1.1, "volume": 0},
    }
    assert out.sr == 44_100 and abs(out.samples.size / out.sr - 0.5) < 0.01


@pytest.mark.parametrize("status, hint", [(401, "key was rejected"), (402, "no balance"), (429, "rate limited")])
def test_errors_are_explained(monkeypatch: pytest.MonkeyPatch, status: int, hint: str) -> None:
    monkeypatch.setenv("FISH_API_KEY", "k")
    body = {"status": status, "message": "nope", "reason": None}
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(status, json=body)))
    with pytest.raises(VoiceError, match=hint):
        FishVoice("v", client=client).synthesize("x")


def test_no_key_says_how_to_continue(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FISH_API_KEY", raising=False)
    with pytest.raises(VoiceError, match="kokoro voice"):
        FishVoice("v").synthesize("x")
