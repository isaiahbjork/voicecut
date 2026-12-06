"""Remotion, driven from Python: one bundle per run, every format rendered from it, then deleted.

The bundle's public folder is a folder of symlinks (the clips this edit uses, the fonts, the logo), so
nothing is copied. Remotion renders silent video; the soundtrack is muxed afterwards by ffmpeg, so the
loudness QA measured is the loudness that ships.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from .audio import run_ffmpeg
from .config import ASSETS
from .errors import RenderError, ToolMissing
from .library import Library, clip_dirs
from .timeline import Timeline

REPO = Path(__file__).resolve().parents[2]
RENDERER = REPO / "render"


def node_bin() -> str:
    exe = os.environ.get("VOICECUT_NODE") or shutil.which("node")
    if not exe:
        raise ToolMissing("node not found; install Node 20+ and run: npm ci --prefix render")
    return exe


def public_dir(pub: Path, lib: Library) -> Path:
    """Folder symlinks only: Remotion's file server follows a linked folder but not a linked file."""
    if pub.exists():
        shutil.rmtree(pub)
    (pub / "clips").mkdir(parents=True)
    (pub / "fonts").symlink_to(ASSETS / "fonts", target_is_directory=True)
    (pub / "brand").symlink_to(ASSETS, target_is_directory=True)
    for folder, name in clip_dirs(lib).items():
        (pub / "clips" / name).symlink_to(folder, target_is_directory=True)
    return pub


def render_video(work: Path, lib: Library, timelines: list[Timeline], crf: int = 20) -> dict[str, tuple[Path, Path]]:
    """Silent MP4 and frame-0 thumbnail per format: {aspect: (video, thumb)}."""
    if not (RENDERER / "node_modules").exists():
        raise ToolMissing(f"the renderer is not installed; run: npm ci --prefix {RENDERER}")
    pub = public_dir(work / "pub", lib)
    shutil.rmtree(work / "bundle", ignore_errors=True)  # a bundle left by a crashed run
    jobs = []
    for tl in timelines:
        props = work / f"timeline-{tl.aspect}.json"
        props.write_text(tl.model_dump_json())
        jobs.append(
            {
                "props": str(props),
                "out": str(work / f"video-{tl.aspect}.silent.mp4"),
                "thumb": str(work / f"thumb-{tl.aspect}.jpg"),
            }
        )
    spec = work / "render-jobs.json"
    spec.write_text(json.dumps({"publicDir": str(pub), "bundleDir": str(work / "bundle"), "crf": crf, "jobs": jobs}))
    p = subprocess.run([node_bin(), str(RENDERER / "render.mjs"), str(spec)], cwd=RENDERER)
    shutil.rmtree(work / "bundle", ignore_errors=True)
    if p.returncode != 0:
        raise RenderError("Remotion render failed (see the output above)")
    return {tl.aspect: (Path(j["out"]), Path(j["thumb"])) for tl, j in zip(timelines, jobs, strict=True)}


def mux(video: Path, mix: Path, out: Path) -> Path:
    """Silent video + the mastered mix -> the deliverable (H.264 copied, AAC 192k, faststart)."""
    run_ffmpeg(
        [
            "-y",
            "-i",
            str(video),
            "-i",
            str(mix),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-ar",
            "48000",
            "-shortest",
            "-movflags",
            "+faststart",
            str(out),
        ]
    )
    return out
