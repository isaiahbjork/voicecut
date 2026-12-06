"""The edit, as data: every shot, caption, title and card with its frames and its box on screen.

The Remotion side paints exactly this and decides nothing, so QA can check the boxes and scales here
before a single frame is rendered.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from .align import Word
from .captions import Page, TimedWord, mark_emphasis, paginate, text_width
from .config import Box, Format, Layout, Preset, asset
from .library import Clip, Library, clip_src
from .plan import Pacing, Plan, screen_spans
from .script import Script

FPS = 30
PHONE_BEZEL = 14
WINDOW_BAR = {"9x16": 34, "16x9": 36}
# the browser window desktop footage sits in: left edge, width, and the top (16:9) or bottom (9:16) edge.
# In 9:16 the page is fitted to the window's width, never cropped, and the window sits on the captions.
WINDOW = {"9x16": (24.0, 1032.0, 1234.0), "16x9": (320.0, 1280.0, 64.0)}
END_HOLD = 0.3  # the last shot runs this far past the start of the end card, under its fade


class ShotT(BaseModel):
    clip: str
    src: str  # path inside the render's public folder
    kind: Literal["desktop", "mobile"]
    layout: Layout
    start: int  # frames
    end: int
    clip_from: float  # seconds into the clip at the shot's first frame
    clip_duration: float
    push: tuple[float, float]  # scale at the first and last frame
    frame: Box  # the window or phone, including its chrome
    media: Box  # where the footage is drawn (cover-fit inside this box)
    source: tuple[int, int]
    url: str | None = None
    why: str = ""
    backdrop: bool = False  # the clip again, blurred, behind the frame

    def upscale(self) -> float:
        """How far the source pixels are stretched at the shot's tightest moment."""
        cover = max(self.media.w / self.source[0], self.media.h / self.source[1])
        return cover * max(self.push)


class CapWordT(BaseModel):
    text: str
    x: float
    w: float
    start: int
    end: int
    emphasis: bool


class CapLineT(BaseModel):
    y: float
    words: list[CapWordT]


class CaptionT(BaseModel):
    start: int
    end: int
    box: Box
    lines: list[CapLineT]


class TextT(BaseModel):
    kind: Literal["lower", "headline", "label"]
    start: int
    end: int
    box: Box
    lines: list[str]
    sub: str | None = None
    size: float
    sub_size: float = 0


class TitleT(BaseModel):
    kicker: str | None
    text: str
    out: int  # frame the title card starts to clear


class EndT(BaseModel):
    start: int
    line: str | None
    url: str | None
    logo: str | None
    byline: str | None


class Style(BaseModel):
    bg: str
    text: str
    muted: str
    accent: str
    panel: str
    border: str
    grid: bool
    glow: str
    cap_font: str
    cap_weight: int
    cap_size: float
    cap_line_height: float
    cap_tracking: float
    cap_color: str
    cap_spoken: str
    cap_active: str
    cap_emphasis: str
    cap_plate: str | None
    cap_outline: str | None
    cap_pop: float
    cap_mark: str | None


class Timeline(BaseModel):
    aspect: str
    fps: int
    width: int
    height: int
    duration: int
    preset: str
    style: Style
    safe: Box
    title: TitleT
    shots: list[ShotT]
    captions: list[CaptionT]
    texts: list[TextT]
    end: EndT
    chrome: bool
    progress: list[int]  # frames where a new beat starts (ticks on the progress line)


@dataclass
class Timing:
    beat_start: list[float]
    total: float
    end_card: float
    words: list[TimedWord]


def frames(t: float) -> int:
    return round(t * FPS)


def pacing(timing: Timing, preset: Preset) -> Pacing:
    """What the planner and its checks need to know about time: where beats start and where cuts land."""
    t = preset.timing
    return Pacing(t.min_shot, t.cut_before, tuple(timing.beat_start), timing.end_card + END_HOLD)


def lay_out_time(script: Script, preset: Preset, durations: list[float], words: list[list[Word]]) -> Timing:
    t = preset.timing
    starts: list[float] = []
    cur = t.lead_in
    for i, beat in enumerate(script.beats):
        starts.append(cur)
        gap = beat.pause if beat.pause is not None else t.beat_gap
        cur += durations[i] + gap
    timed = [TimedWord(w.text, starts[b] + w.start, starts[b] + w.end, b) for b, ws in enumerate(words) for w in ws]
    last = max(w.end for w in timed)
    end_card = last + 0.45
    return Timing(starts, end_card + t.tail, end_card, timed)


# --- geometry -----------------------------------------------------------------------------------


def media_geometry(layout: Layout, fmt: Format, clip: Clip) -> tuple[Box, Box]:
    """(frame, media) boxes for a clip in a layout. Footage is cover-fit inside `media`."""
    W, H = fmt.width, fmt.height
    ar = clip.height / clip.width
    tall = fmt.aspect == "9x16"
    if layout == "full":
        b = Box(x=0, y=0, w=W, h=H)
        return b, b
    if layout == "window":
        bar = WINDOW_BAR[fmt.aspect]
        x, w, edge = WINDOW[fmt.aspect]
        h = w * ar
        y = edge - bar - h if tall else edge
        return Box(x=x, y=y, w=w, h=bar + h), Box(x=x, y=y + bar, w=w, h=h)
    if layout == "card":
        x, w = (24.0, 1032.0) if tall else (240.0, 1440.0)
        y = 560.0 if tall else 80.0
        b = Box(x=x, y=y, w=w, h=w * ar)
        return b, b
    screen_h = 836.0 if tall else 720.0
    screen_w = screen_h / ar
    y = 400.0 if tall else 64.0 + PHONE_BEZEL
    media = Box(x=W / 2 - screen_w / 2, y=y, w=screen_w, h=screen_h)
    frame = Box(
        x=media.x - PHONE_BEZEL, y=media.y - PHONE_BEZEL, w=screen_w + 2 * PHONE_BEZEL, h=screen_h + 2 * PHONE_BEZEL
    )
    return frame, media


def wrap(text: str, font: Path, size: float, max_w: float, tracking: float = 0.0) -> list[str]:
    lines: list[str] = []
    for word in text.split():
        trial = f"{lines[-1]} {word}" if lines else word
        if lines and text_width(trial.replace("*", ""), font, size, tracking) <= max_w:
            lines[-1] = trial
        else:
            lines.append(word)
    return lines


# --- the build ----------------------------------------------------------------------------------


def build(
    script: Script,
    preset: Preset,
    fmt: Format,
    plan: Plan,
    lib: Library,
    durations: list[float],
    words: list[list[Word]],
) -> tuple[Timeline, list[Page]]:
    timing = lay_out_time(script, preset, durations, words)
    cap_font = asset(preset.captions.font)

    # shots, timed by the same function the plan checks use. A shot that picks up its clip exactly where the
    # previous one left it is no cut at all, so it is drawn as one shot with one push.
    runs: list[tuple[float, float, float, str, str]] = []  # (start s, end s, clip_from s, clip, why)
    planned = [s for bp in plan.beats for s in bp.shots]
    for s, sp in zip(planned, screen_spans(plan.beats, words, pacing(timing, preset)), strict=True):
        if runs and runs[-1][3] == s.clip and abs(runs[-1][2] + (runs[-1][1] - runs[-1][0]) - sp.clip_from) < 0.05:
            a, _, cf, cid, why = runs[-1]
            runs[-1] = (a, sp.end, cf, cid, why)
            continue
        runs.append((sp.start, sp.end, sp.clip_from, s.clip, s.why))
    shots: list[ShotT] = []
    for i, (a, b, cfrom, cid, why) in enumerate(runs):
        clip = lib.get(cid)
        over = cfrom + (frames(b) - frames(a)) / FPS - clip.duration
        if 0 < over <= 0.05:  # rounding to frames, within what the plan check allows: start that much earlier
            cfrom = max(0.0, cfrom - over)
        layout = preset.layout[fmt.aspect][clip.kind]
        frame, media = media_geometry(layout, fmt, clip)
        push = (1.0, 1.0 + preset.push) if i % 2 == 0 else (1.0 + preset.push * 0.5, 1.0 + preset.push * 1.5)
        shots.append(
            ShotT(
                clip=cid,
                src=clip_src(lib, cid),
                kind=clip.kind,
                layout=layout,
                start=frames(a),
                end=frames(b),
                clip_from=round(cfrom, 3),
                clip_duration=round(clip.duration, 3),
                push=(round(push[0], 4), round(push[1], 4)),
                frame=frame,
                media=media,
                source=(clip.width, clip.height),
                url=clip.info.url,
                why=why,
                backdrop=preset.backdrop[fmt.aspect] == "blur" and layout != "full",
            )
        )

    # captions
    emph = {bp.beat: bp.emphasis for bp in plan.beats}
    pages = paginate(mark_emphasis(timing.words, emph), preset.captions, fmt, cap_font)
    captions = [
        CaptionT(
            start=frames(p.start),
            end=frames(p.end),
            box=p.box,
            lines=[
                CapLineT(
                    y=ln.y,
                    words=[
                        CapWordT(
                            text=w.text, x=w.x, w=w.w, start=frames(w.start), end=frames(w.end), emphasis=w.emphasis
                        )
                        for w in ln.words
                    ],
                )
                for ln in p.lines
            ],
        )
        for p in pages
    ]

    texts = _texts(script, preset, fmt, timing, durations)
    c = preset.captions
    style = Style(
        bg=preset.theme.bg,
        text=preset.theme.text,
        muted=preset.theme.muted,
        accent=preset.theme.accent,
        panel=preset.theme.panel,
        border=preset.theme.border,
        grid=preset.theme.grid,
        glow=preset.theme.glow,
        cap_font=Path(c.font).name,
        cap_weight=c.weight,
        cap_size=c.size[fmt.aspect],
        cap_line_height=c.line_height,
        cap_tracking=c.tracking,
        cap_color=c.color,
        cap_spoken=c.spoken,
        cap_active=c.active,
        cap_emphasis=c.emphasis,
        cap_plate=c.plate or None,
        cap_outline=c.outline,
        cap_pop=c.pop,
        cap_mark=c.mark or None,
    )
    tl = Timeline(
        aspect=fmt.aspect,
        fps=FPS,
        width=fmt.width,
        height=fmt.height,
        duration=frames(timing.total),
        preset=preset.name,
        style=style,
        safe=fmt.safe,
        title=TitleT(kicker=script.kicker, text=script.title, out=max(6, frames(preset.timing.lead_in) - 2)),
        shots=shots,
        captions=captions,
        texts=texts,
        end=EndT(
            start=frames(timing.end_card),
            line=script.end,
            url=script.url,
            logo="signature" if script.signature else None,
            byline=script.byline,
        ),
        chrome=preset.chrome and fmt.aspect == "16x9",
        progress=[frames(s) for s in timing.beat_start],
    )
    return tl, pages


def _texts(script: Script, preset: Preset, fmt: Format, timing: Timing, durations: list[float]) -> list[TextT]:
    out: list[TextT] = []
    head_font = asset("fonts/BjorkGroteskDisplay-Semibold-v3.woff2")
    lower_font = asset("fonts/BjorkGroteskAlpha-Medium-v13.woff2")
    mono = asset("fonts/GeistMono-Variable.woff2")
    safe = fmt.safe
    for beat in script.beats:
        b0 = timing.beat_start[beat.index]
        b1 = b0 + durations[beat.index]
        if beat.lower:
            title, _, sub = beat.lower.partition("|")
            size = 40.0 if fmt.aspect == "9x16" else 32.0
            sub_size = 0.6 * size
            tw = text_width(title.strip(), lower_font, size)
            sw = text_width(sub.strip().upper(), mono, sub_size, 0.12) if sub.strip() else 0.0
            w = max(tw, sw) + 2 * 22 + 14  # padding and the accent tick
            h = size * 1.2 + (sub_size * 1.5 if sub.strip() else 0) + 2 * 16
            x, _, edge = WINDOW[fmt.aspect]
            if fmt.aspect == "9x16" and preset.layout["9x16"]["desktop"] == "window":
                box = Box(x=safe.x, y=edge - 24 - h, w=w, h=h)  # over the footage, bottom left
            elif fmt.aspect == "9x16":
                box = Box(x=safe.x, y=safe.bottom - h, w=w, h=h)
            elif preset.layout["16x9"]["desktop"] == "window":
                bottom = edge + WINDOW_BAR["16x9"] + WINDOW["16x9"][1] * 9 / 16  # a 16:9 page in the window
                box = Box(x=x + 24, y=bottom - 32 - h, w=w, h=h)
            else:
                box = Box(x=safe.x, y=safe.y + 16, w=w, h=h)
            out.append(
                TextT(
                    kind="lower",
                    start=frames(b0),
                    end=frames(min(b1, b0 + 3.6)),
                    box=box,
                    lines=[title.strip()],
                    sub=sub.strip() or None,
                    size=size,
                    sub_size=sub_size,
                )
            )
        if beat.on_screen and fmt.aspect == "9x16":
            size = 60.0
            lines = wrap(beat.on_screen, head_font, size, safe.w - 8, -0.03)
            h = len(lines) * size * 1.05
            w = max(text_width(ln.replace("*", ""), head_font, size, -0.03) for ln in lines)
            out.append(
                TextT(
                    kind="headline",
                    start=frames(b0),
                    end=frames(b1),
                    box=Box(x=safe.x, y=safe.y + 6, w=w, h=h),
                    lines=lines,
                    size=size,
                )
            )
        if preset.chrome and fmt.aspect == "16x9":
            label = (beat.on_screen or beat.title).replace("*", "").upper()
            size = 15.0
            w = text_width(label, mono, size, 0.18)
            end = timing.beat_start[beat.index + 1] if beat.index + 1 < len(script.beats) else timing.end_card
            out.append(
                TextT(
                    kind="label",
                    start=frames(b0),
                    end=frames(end),
                    box=Box(x=fmt.width - 72 - w, y=46, w=w, h=20),
                    lines=[label],
                    size=size,
                )
            )
    return out
