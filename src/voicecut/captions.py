"""Caption layout, done once, here, from the font file's own advance widths.

The renderer does not wrap text. It places every word at the x and y computed here, with kerning and
ligatures off, so the word boxes QA checks are the boxes that end up on screen. Pages break at sentence
ends, at pauses, at the beat boundary, and when the lines are full.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from PIL import ImageFont

from .config import Box, Captions, Format
from .script import norm_word

REF = 1000  # measure at a large size, then scale: hinting rounds advances at small sizes


@dataclass(frozen=True)
class TimedWord:
    text: str
    start: float  # seconds in the final video
    end: float
    beat: int
    emphasis: bool = False


@dataclass
class PlacedWord:
    text: str  # as drawn (uppercased if the preset says so)
    start: float
    end: float
    x: float  # left edge, relative to the page box
    w: float
    emphasis: bool


@dataclass
class Line:
    y: float  # top, relative to the page box
    width: float
    words: list[PlacedWord] = field(default_factory=list)


@dataclass
class Page:
    start: float
    end: float
    box: Box
    lines: list[Line]

    @property
    def text(self) -> str:
        return "\n".join(" ".join(w.text for w in ln.words) for ln in self.lines)


@cache
def _font(path: str) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, REF, layout_engine=ImageFont.Layout.BASIC)


def text_width(text: str, font: Path, size: float, tracking: float = 0.0) -> float:
    """Advance width in px, as Chrome draws it with font-kerning: none and letter-spacing `tracking` em."""
    f = _font(str(font))
    return f.getlength(text) * size / REF + tracking * size * len(text)


def paginate(words: list[TimedWord], style: Captions, fmt: Format, font: Path) -> list[Page]:
    size = style.size[fmt.aspect]
    space = text_width(" ", font, size, style.tracking)
    max_line = fmt.safe.w - 2 * style.pad_x
    if style.pop > 1:
        max_line /= style.pop  # the active word grows; leave it room
    line_h = size * style.line_height

    def shown(w: TimedWord) -> str:
        return w.text.upper() if style.uppercase else w.text

    groups: list[list[TimedWord]] = []
    cur: list[TimedWord] = []
    for i, w in enumerate(words):
        if cur and (w.beat != cur[-1].beat or w.start - cur[-1].end > 0.35):
            groups.append(cur)
            cur = []
        cur.append(w)
        nxt = words[i + 1] if i + 1 < len(words) else None
        ends_sentence = w.text.endswith((".", "?", "!", ":"))
        soft_break = w.text.endswith((",", ";", "—")) and len(cur) >= max(2, style.max_words - 2)
        if ends_sentence or soft_break or len(cur) >= style.max_words or nxt is None:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)

    pages: list[Page] = []
    for g in groups:
        pending = list(g)
        while pending:
            lines: list[Line] = [Line(y=0.0, width=0.0)]
            taken = 0
            for w in pending:
                ww = text_width(shown(w), font, size, style.tracking)
                ln = lines[-1]
                x = ln.width + (space if ln.words else 0.0)
                if ln.words and x + ww > max_line:
                    if len(lines) == style.max_lines:
                        break
                    lines.append(Line(y=len(lines) * line_h, width=0.0))
                    ln, x = lines[-1], 0.0
                ln.words.append(PlacedWord(shown(w), w.start, w.end, x, ww, w.emphasis))
                ln.width = x + ww
                taken += 1
            if taken == 0:  # a single word wider than the line: it gets its own page, QA will flag it
                w = pending[0]
                ww = text_width(shown(w), font, size, style.tracking)
                lines = [Line(y=0.0, width=ww, words=[PlacedWord(shown(w), w.start, w.end, 0.0, ww, w.emphasis)])]
                taken = 1
            pages.append(_page(lines, style, fmt, size, line_h))
            pending = pending[taken:]

    for i, p in enumerate(pages):  # hold each page until the next one starts, unless the gap is long
        nxt_start = pages[i + 1].start if i + 1 < len(pages) else None
        last_end = p.lines[-1].words[-1].end
        p.end = min(nxt_start, last_end + 0.6) if nxt_start is not None else last_end + 0.5
        if nxt_start is not None and nxt_start - last_end < 0.6:
            p.end = nxt_start
    return pages


def _page(lines: list[Line], style: Captions, fmt: Format, size: float, line_h: float) -> Page:
    inner_w = max(ln.width for ln in lines)
    for ln in lines:  # centre each line inside the block
        off = (inner_w - ln.width) / 2
        for w in ln.words:
            w.x += off + style.pad_x
        ln.y += style.pad_y
    w = inner_w + 2 * style.pad_x
    h = len(lines) * line_h + 2 * style.pad_y
    safe = fmt.safe
    cx = safe.x + safe.w / 2
    cy = safe.y + style.anchor[fmt.aspect] * safe.h
    y = min(max(cy - h / 2, safe.y), safe.bottom - h)
    start = lines[0].words[0].start
    return Page(start=start, end=start, box=Box(x=cx - w / 2, y=y, w=w, h=h), lines=lines)


def mark_emphasis(words: list[TimedWord], emphasis_by_beat: dict[int, list[str]]) -> list[TimedWord]:
    out = []
    for w in words:
        want = {norm_word(e) for e in emphasis_by_beat.get(w.beat, [])}
        out.append(TimedWord(w.text, w.start, w.end, w.beat, norm_word(w.text) in want))
    return out


def srt(pages: list[Page], words_as_written: bool = True) -> str:
    def ts(t: float) -> str:
        ms = max(0, round(t * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"

    blocks = []
    for i, p in enumerate(pages, 1):
        blocks.append(f"{i}\n{ts(p.start)} --> {ts(p.end)}\n{p.text}\n")
    return "\n".join(blocks)
