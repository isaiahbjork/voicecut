"""Typed settings: output formats with their safe zones, and style presets (TOML files in presets/)."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .errors import VoicecutError

PACKAGE = Path(__file__).parent
ASSETS = PACKAGE / "assets"
PRESETS = PACKAGE / "presets"

Aspect = Literal["9x16", "16x9"]
Layout = Literal["window", "phone", "full", "card"]


class Box(BaseModel):
    """A rectangle in output pixels."""

    model_config = ConfigDict(frozen=True)
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    def overlaps(self, o: Box) -> bool:
        return self.x < o.right and o.x < self.right and self.y < o.bottom and o.y < self.bottom

    def inside(self, o: Box) -> bool:
        return (
            self.x >= o.x - 0.5
            and self.y >= o.y - 0.5
            and self.right <= o.right + 0.5
            and self.bottom <= o.bottom + 0.5
        )


class Format(BaseModel):
    """An output shape. `safe` is where text may go: clear of the platform's buttons, tabs and captions."""

    model_config = ConfigDict(frozen=True)
    aspect: Aspect
    width: int
    height: int
    safe: Box


FORMATS: dict[str, Format] = {
    # TikTok, Reels and Shorts draw their UI over the top ~240 px, the bottom ~460 px and a right-hand
    # column of buttons; text kept inside this box stays readable on all three.
    "9x16": Format(
        aspect="9x16", width=1080, height=1920, safe=Box(x=64, y=240, w=1080 - 64 - 168, h=1920 - 240 - 460)
    ),
    # 16:9: title-safe (5% each side) plus room for a player's control bar at the bottom.
    "16x9": Format(aspect="16x9", width=1920, height=1080, safe=Box(x=96, y=54, w=1920 - 192, h=1080 - 54 - 96)),
}


class Theme(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    bg: str = "#111111"
    text: str = "#ededed"
    muted: str = "rgba(237,237,237,0.56)"
    accent: str = "#ec5c13"
    panel: str = "#141414"
    border: str = "#232323"
    grid: bool = True
    glow: str = "rgba(236,92,19,0.10)"


class Captions(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    font: str = "fonts/BjorkGroteskDisplay-Semibold-v3.woff2"
    weight: int = 600
    size: dict[str, int] = Field(default_factory=lambda: {"9x16": 66, "16x9": 50})
    line_height: float = 1.16
    max_lines: int = Field(default=2, ge=1, le=3)
    max_words: int = Field(default=7, ge=1, le=14)
    uppercase: bool = False
    tracking: float = -0.01  # em
    color: str = "rgba(255,255,255,0.62)"  # words not spoken yet
    spoken: str = "#ffffff"  # words already spoken
    active: str = "#ffffff"
    emphasis: str = "#ec5c13"
    plate: str | None = "rgba(10,10,10,0.78)"  # a backing plate behind the lines, or None for outlined text
    outline: str | None = None
    pad_x: int = 26
    pad_y: int = 16
    pop: float = 1.0  # scale of the active word (1.0 = no pop)
    mark: str | None = None  # emphasised words get a highlighter box in this colour (text turns dark)
    # where the caption block sits, as a fraction of the safe zone's height (0 top, 1 bottom)
    anchor: dict[str, float] = Field(default_factory=lambda: {"9x16": 0.80, "16x9": 1.0})


class AudioCfg(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    lufs: float = -14.0
    true_peak: float = -1.0
    bed: str | None = "beds/soft-96.m4a"
    duck_db: float = 16.0  # bed sits this far under the voice while it speaks
    open_db: float = 8.0  # and this far under it in the gaps, the title and the end card


class Timing(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    lead_in: float = 0.4  # title card before the first word (the grid cover is frame 0)
    beat_gap: float = 0.3
    sentence_gap: float = 0.0
    tail: float = 2.6  # end card after the last word
    max_pause: float = 0.45  # pauses inside a beat are closed up to this
    cut_before: float = 0.08  # cuts land this long before the word they belong to
    min_shot: float = 1.2


class QaCfg(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    lufs_tolerance: float = 1.0
    max_true_peak: float = -1.0
    max_silence: float = 0.6
    silence_floor_db: float = -45.0
    max_upscale: float = 1.5
    duck_tolerance_db: float = 2.5
    min_heard: float = 0.85  # share of script words the aligner heard exactly; below this is a warning


Backdrop = Literal["stage", "blur"]
_STAGE: Backdrop = "stage"


def _default_layout() -> dict[str, dict[str, Layout]]:
    return {"9x16": {"desktop": "window", "mobile": "phone"}, "16x9": {"desktop": "window", "mobile": "phone"}}


class Preset(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str
    description: str
    pace: str = ""  # told to the planner, e.g. how long to hold a shot
    theme: Theme = Theme()
    captions: Captions = Captions()
    audio: AudioCfg = AudioCfg()
    timing: Timing = Timing()
    qa: QaCfg = QaCfg()
    # how each kind of clip is framed, per format
    layout: dict[str, dict[str, Layout]] = Field(default_factory=lambda: _default_layout())
    push: float = Field(default=0.05, ge=0, le=0.3)  # slow push-in over each shot
    # behind framed footage: the dark stage, or the clip itself, blurred. One value, or one per format.
    backdrop: dict[str, Backdrop] = Field(default_factory=lambda: dict.fromkeys(("9x16", "16x9"), _STAGE))
    chrome: bool = True  # section label and progress line (16:9), and the signature when the script asks for it

    @field_validator("backdrop", mode="before")
    @classmethod
    def _one_for_both(cls, v: object) -> object:
        return {"9x16": v, "16x9": v} if isinstance(v, str) else v


def load_preset(name_or_path: str) -> Preset:
    path = Path(name_or_path)
    if not path.suffix:
        path = PRESETS / f"{name_or_path}.toml"
    if not path.exists():
        known = ", ".join(sorted(p.stem for p in PRESETS.glob("*.toml")))
        raise VoicecutError(f"preset {name_or_path!r} not found; built in: {known}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise VoicecutError(f"{path}: {e}") from e
    try:
        return Preset.model_validate(data)
    except ValidationError as e:
        first = e.errors()[0]
        raise VoicecutError(f"{path}: {'.'.join(str(p) for p in first['loc'])}: {first['msg']}") from e


def asset(rel: str) -> Path:
    p = ASSETS / rel
    if not p.exists():
        raise VoicecutError(f"asset {rel} is missing from {ASSETS}")
    return p
