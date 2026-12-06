"""Shared fixtures: a tiny project with generated clips (ffmpeg test patterns) and the test voice."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SCRIPT = """---
title: A *tiny* test
preset: studio
voice: test
library: library.yaml
---

## One
Hearthwood roasts twelve kilos at a time. The first bag rises out of the drum.
> lower: Hearthwood | Test

## Two
Every coffee gets a code, a colour and a skyline.
> text: Every mark *means* something

## Three
On a phone it still scores well.
"""

LIBRARY = """clips:
  - id: desk-a
    file: clips/desk-a.mp4
    url: example.com
    about: A desktop page with a roaster and a bag rising.
    tags: [roaster, bag, drum]
  - id: desk-b
    file: clips/desk-b.mp4
    about: Coffee labels with codes and colours.
    tags: [labels, code, colour, skyline]
  - id: phone
    file: clips/phone.mp4
    about: The site on a phone.
    tags: [phone, mobile]
"""


def make_clip(path: Path, w: int, h: int, seconds: float = 8.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc2=size={w}x{h}:rate=30",
            "-t",
            str(seconds),
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            "15",
            str(path),
        ],
        check=True,
    )
    return path


@pytest.fixture(scope="session")
def clips(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("clips")
    make_clip(root / "desk-a.mp4", 1920, 1080, 14.0)
    make_clip(root / "desk-b.mp4", 1920, 1080, 14.0)
    make_clip(root / "phone.mp4", 780, 1688)
    make_clip(root / "tiny.mp4", 640, 360)
    return root


@pytest.fixture
def project(tmp_path: Path, clips: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "clips").symlink_to(clips, target_is_directory=True)
    (tmp_path / "library.yaml").write_text(LIBRARY)
    (tmp_path / "script.md").write_text(SCRIPT)
    monkeypatch.setenv("VOICECUT_CACHE", str(tmp_path / "cache"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    return tmp_path / "script.md"
