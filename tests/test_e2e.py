"""The whole chain through the CLI: plan, approve, render with Remotion, QA the finished file.

Needs ffmpeg, Node and `npm ci --prefix render`. Run with: uv run pytest -m e2e
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from voicecut.cli import app

pytestmark = pytest.mark.e2e
runner = CliRunner()


def cli(*args: str) -> Result:
    return runner.invoke(app, list(args), catch_exceptions=False)


def test_script_to_video(project: Path) -> None:
    s = str(project)
    r = cli("render", s)
    assert r.exit_code == 2 and "no plan" in r.output
    assert cli("plan", s, "--planner", "rules").exit_code == 0
    assert (project.parent / "storyboard.html").exists()
    assert cli("approve", s, "--by", "tester").exit_code == 0
    r = cli("render", s, "--formats", "9x16")
    assert r.exit_code == 0, r.output
    video = project.parent / "out" / f"{project.parent.name}-9x16.mp4"
    assert video.exists()
    report = json.loads((project.parent / "qa-9x16.json").read_text())
    assert report["ok"] and any(c["name"] == "file" and c["status"] == "pass" for c in report["checks"])
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "json", str(video)],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(probe.stdout)["streams"]
    assert {s["codec_type"] for s in streams} == {"video", "audio"}
    assert (project.parent / "out" / "thumb-9x16.jpg").exists()
    assert (project.parent / "out" / "captions-9x16.srt").read_text().startswith("1\n")


def test_a_render_that_fails_qa_publishes_nothing(project: Path) -> None:
    lib = project.parent / "library.yaml"
    lib.write_text("clips:\n  - id: tiny\n    file: clips/tiny.mp4\n    about: a 640x360 clip\n")
    script = project.read_text().replace("preset: studio", "preset: bold")
    project.write_text(script)
    s = str(project)
    assert cli("plan", s, "--planner", "rules").exit_code == 0
    assert cli("approve", s, "--by", "tester").exit_code == 0
    r = cli("render", s, "--formats", "9x16")
    assert r.exit_code == 1
    assert "resolution" in r.output and "stretched" in r.output
    assert not list((project.parent / "out").glob("*.mp4"))
