"""The b-roll library: a folder of clips plus a YAML file a person writes about them.

    clips:
      - id: hw-reel
        file: hearthwood/reel.mp4
        url: hearthwood-coffee.com          # shown in the browser-window frame
        about: Home page. The brand film plays behind the headline, then a slow scroll to the roast calendar.
        moments:                            # optional, seconds into the clip
          - {at: 0.0, note: hero headline over the film}
          - {at: 5.5, note: roast calendar with this week's beans}
        tags: [hero, storefront, brand film]

Width, height, frame rate and duration are read from the file with ffprobe, never typed in.
"""

from __future__ import annotations

import json
import subprocess
from functools import cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .errors import LibraryError, ToolMissing


class Moment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    at: float = Field(ge=0)
    note: str


class ClipInfo(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    file: str
    about: str
    url: str | None = None
    moments: tuple[Moment, ...] = ()
    tags: tuple[str, ...] = ()


class Clip(BaseModel):
    """A library entry with what ffprobe measured."""

    model_config = ConfigDict(frozen=True)
    info: ClipInfo
    path: Path
    width: int
    height: int
    fps: float
    duration: float

    @property
    def id(self) -> str:
        return self.info.id

    @property
    def kind(self) -> Literal["desktop", "mobile"]:
        """Portrait footage is a phone screen; landscape is a desktop page."""
        return "mobile" if self.height > self.width else "desktop"


class Library(BaseModel):
    model_config = ConfigDict(frozen=True)
    root: Path
    clips: tuple[Clip, ...]

    def get(self, clip_id: str) -> Clip:
        for c in self.clips:
            if c.id == clip_id:
                return c
        raise LibraryError(f"clip {clip_id!r} is not in the library ({self.root}); known: {', '.join(self.ids)}")

    @property
    def ids(self) -> list[str]:
        return [c.id for c in self.clips]


@cache
def probe(path: Path) -> tuple[int, int, float, float]:
    """(width, height, fps, duration) of the first video stream."""
    try:
        out = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "stream=width,height,avg_frame_rate:format=duration",
                "-of",
                "json",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except FileNotFoundError as e:
        raise ToolMissing("ffprobe not found; install ffmpeg (brew install ffmpeg / apt install ffmpeg)") from e
    except subprocess.CalledProcessError as e:
        raise LibraryError(f"ffprobe could not read {path}: {e.stderr.strip()}") from e
    data = json.loads(out)
    if not data.get("streams"):
        raise LibraryError(f"{path} has no video stream")
    s = data["streams"][0]
    num, _, den = s.get("avg_frame_rate", "30/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    return int(s["width"]), int(s["height"]), fps, float(data["format"]["duration"])


def load_library(path: Path) -> Library:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except FileNotFoundError as e:
        raise LibraryError(f"library file not found: {path}") from e
    entries = raw.get("clips") if isinstance(raw, dict) else None
    if not isinstance(entries, list) or not entries:
        raise LibraryError(f"{path}: expected a top-level 'clips:' list")
    clips: list[Clip] = []
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        try:
            info = ClipInfo.model_validate(entry)
        except ValidationError as e:
            first = e.errors()[0]
            loc = ".".join(str(p) for p in first["loc"])
            raise LibraryError(f"{path}: clip #{i + 1} {loc}: {first['msg']}") from e
        if info.id in seen:
            raise LibraryError(f"{path}: clip id {info.id!r} appears twice")
        seen.add(info.id)
        file = (path.parent / info.file).resolve()
        if not file.exists():
            raise LibraryError(f"{path}: clip {info.id!r} points at {info.file}, which does not exist")
        w, h, fps, dur = probe(file)
        for m in info.moments:
            if m.at > dur:
                raise LibraryError(f"{path}: clip {info.id!r} has a moment at {m.at}s but is only {dur:.1f}s long")
        clips.append(Clip(info=info, path=file, width=w, height=h, fps=fps, duration=dur))
    return Library(root=path.parent.resolve(), clips=tuple(clips))


def clip_dirs(lib: Library) -> dict[Path, str]:
    """Each folder that holds clips gets a short name inside the renderer's public folder."""
    return {d: f"d{i}" for i, d in enumerate(sorted({c.path.parent for c in lib.clips}))}


def clip_src(lib: Library, clip_id: str) -> str:
    """Where the renderer finds a clip: public/clips/<folder name>/<file>."""
    c = lib.get(clip_id)
    return f"clips/{clip_dirs(lib)[c.path.parent]}/{c.path.name}"
