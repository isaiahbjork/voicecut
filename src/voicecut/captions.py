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
FUNCTION_WORDS = {
    "a",
    "an",
    "the",
    "of",
    "to",
    "and",
    "or",
    "with",
    "its",
    "in",
    "on",
    "at",
    "for",
    "from",
    "by",
    "into",
    "out",
    "up",
    "is",
    "are",
    "it",
    "that",
    "so",
    "but",
    "as",
    "then",
    "this",
    "your",
    "our",
}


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


MARK_PAD = 6  # px the highlighter extends past a marked word on each side (render/src/parts/captions.tsx)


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

    def gap(a: PlacedWord, w: TimedWord, ww: float) -> float:
        """The space between two words, plus room for what the renderer draws outside a word's advance: the
        active word's pop (it scales about its centre) and the highlighter's 6 px pad around a marked word."""
        g = space + (style.pop - 1) / 2 * max(a.w, ww)
        if style.mark and (a.emphasis or w.emphasis):
            g += MARK_PAD + 2
        return g

    widths = [text_width(shown(w), font, size, style.tracking) for w in words]
    groups = [g for chunk in _chunks(words) for g in _break(chunk, widths, words, style, space, max_line)]

    pages: list[Page] = []
    for g in groups:
        pending = list(g)
        while pending:
            lines: list[Line] = [Line(y=0.0, width=0.0)]
            taken = 0
            for w in pending:
                ww = text_width(shown(w), font, size, style.tracking)
                ln = lines[-1]
                x = ln.width + (gap(ln.words[-1], w, ww) if ln.words else 0.0)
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
            if len(lines) == 2:
                lines = _balance([w for ln in lines for w in ln.words], space, max_line, line_h) or lines
            pages.append(_page(lines, style, fmt, size, line_h))
            pending = pending[taken:]

    for i, p in enumerate(pages):  # hold each page until the next one starts, unless the gap is long
        nxt_start = pages[i + 1].start if i + 1 < len(pages) else None
        last_end = p.lines[-1].words[-1].end
        p.end = min(nxt_start, last_end + 0.6) if nxt_start is not None else last_end + 0.5
        if nxt_start is not None and nxt_start - last_end < 0.6:
            p.end = nxt_start
    return pages


def _chunks(words: list[TimedWord]) -> list[list[int]]:
    """Word indexes split where a page must end: a sentence end, a new beat, or a long pause."""
    out: list[list[int]] = [[]]
    for i, w in enumerate(words):
        if out[-1] and (w.beat != words[i - 1].beat or w.start - words[i - 1].end > 0.8):
            out.append([])
        out[-1].append(i)
        if w.text.endswith((".", "?", "!", ":")) and i + 1 < len(words):
            out.append([])
    return [c for c in out if c]


def _break(
    chunk: list[int], widths: list[float], words: list[TimedWord], style: Captions, space: float, max_line: float
) -> list[list[TimedWord]]:
    """Choose page breaks inside one sentence by cost: pages near a comfortable length, ending on punctuation
    rather than on "the" or "of", and not running across a pause."""
    n = len(chunk)
    target = max(1.0, style.max_words * 0.7)
    best = [0.0] + [float("inf")] * n
    back = [0] * (n + 1)
    for i in range(1, n + 1):
        for j in range(max(0, i - style.max_words), i):
            ids = chunk[j:i]
            if sum(widths[k] for k in ids) + space * (len(ids) - 1) > max_line * style.max_lines * 0.92:
                continue
            last = words[ids[-1]].text
            cost = 1.0 + 0.12 * (target - len(ids)) ** 2
            if norm_word(last) in FUNCTION_WORDS:
                cost += 6.0
            if last.endswith((",", ";", "—")):
                cost -= 1.5
            if len(ids) == 1 and n > 1:
                cost += 3.0
            cost += sum(4.0 for a, b in zip(ids, ids[1:], strict=False) if words[b].start - words[a].end > 0.45)
            if best[j] + cost < best[i]:
                best[i], back[i] = best[j] + cost, j
    cuts, i = [], n
    while i > 0:
        cuts.append((back[i], i))
        i = back[i]
    return [[words[k] for k in chunk[a:b]] for a, b in reversed(cuts)]


def _balance(words: list[PlacedWord], space: float, max_line: float, line_h: float) -> list[Line] | None:
    """Split one page's words into two lines of similar width (no one-word second line)."""

    def width(ws: list[PlacedWord]) -> float:
        return sum(w.w for w in ws) + space * (len(ws) - 1)

    best, best_k = None, 0
    for k in range(1, len(words)):
        a, b = width(words[:k]), width(words[k:])
        if a > max_line or b > max_line:
            continue
        score = max(a, b) + (40.0 if norm_word(words[k - 1].text) in FUNCTION_WORDS else 0.0)
        if best is None or score < best:
            best, best_k = score, k
    if best is None:
        return None
    out = []
    for i, ws in enumerate((words[:best_k], words[best_k:])):
        x, ln = 0.0, Line(y=i * line_h, width=0.0)
        for w in ws:
            ln.words.append(PlacedWord(w.text, w.start, w.end, x, w.w, w.emphasis))
            x += w.w + space
        ln.width = x - space
        out.append(ln)
    return out


def _page(lines: list[Line], style: Captions, fmt: Format, size: float, line_h: float) -> Page:
    inner_w = max(ln.width for ln in lines)
    for ln in lines:  # centre each line inside the block
        off = (inner_w - ln.width) / 2
        for w in ln.words:
            w.x += off + style.pad_x
        ln.y += style.pad_y
    box_w = inner_w + 2 * style.pad_x
    box_h = len(lines) * line_h + 2 * style.pad_y
    safe = fmt.safe
    cx = safe.x + safe.w / 2
    cy = safe.y + style.anchor[fmt.aspect] * safe.h
    y = min(max(cy - box_h / 2, safe.y), safe.bottom - box_h)
    start = lines[0].words[0].start
    return Page(start=start, end=start, box=Box(x=cx - box_w / 2, y=y, w=box_w, h=box_h), lines=lines)


def mark_emphasis(words: list[TimedWord], emphasis_by_beat: dict[int, list[str]]) -> list[TimedWord]:
    out = []
    for w in words:
        want = {norm_word(e) for e in emphasis_by_beat.get(w.beat, [])}
        out.append(TimedWord(w.text, w.start, w.end, w.beat, norm_word(w.text) in want))
    return out


def srt(words: list[TimedWord], line: int = 42) -> str:
    """SubRip captions in the script's own spelling: one cue per sentence, split when a sentence would need
    more than two lines of `line` characters. The on-screen pages can be uppercase or three words long;
    a player's captions should read like the script."""

    def ts(t: float) -> str:
        ms = max(0, round(t * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02}:{m:02}:{s:02},{ms:03}"

    def two_lines(text: str) -> str:
        if len(text) <= line:
            return text
        spaces = [i for i, ch in enumerate(text) if ch == " "]
        mid = min(spaces, key=lambda i: abs(i - len(text) / 2))
        return text[:mid] + "\n" + text[mid + 1 :]

    cues: list[list[TimedWord]] = []
    cur: list[TimedWord] = []
    for w in words:
        if cur and (w.beat != cur[-1].beat or len(" ".join(x.text for x in [*cur, w])) > 2 * line):
            cues.append(cur)
            cur = []
        cur.append(w)
        if w.text.endswith((".", "?", "!", '."', '?"', '!"')):
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    return "\n".join(
        f"{i}\n{ts(c[0].start)} --> {ts(c[-1].end)}\n{two_lines(' '.join(x.text for x in c))}\n"
        for i, c in enumerate(cues, 1)
    )
