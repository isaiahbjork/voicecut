"""The script format: a markdown file of beats.

    ---
    title: How the Hearthwood store was built
    preset: studio
    voice: kokoro:am_michael
    library: footage/library.yaml
    ---

    ## The brief
    Hearthwood roasts coffee in small batches.
    > text: A store that feels like *the shop*
    > broll: storefront hero, coffee bags
    > lower: Hearthwood Coffee | Shopify theme

Each `##` heading starts a beat. Plain lines are narration. `> key: value` lines are directions:
`text` (an on-screen headline), `broll` (hints for the planner), `lower` (a lower third), and
`pause` (seconds of silence after the beat).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .errors import ScriptError

DIRECTIVES = {"text", "broll", "lower", "pause"}


class Beat(BaseModel):
    model_config = ConfigDict(frozen=True)

    index: int
    title: str
    text: str
    on_screen: str | None = None
    broll: tuple[str, ...] = ()
    lower: str | None = None
    pause: float | None = None

    @property
    def words(self) -> list[str]:
        """The narration split into the words captions show, punctuation attached."""
        return self.text.split()


class Script(BaseModel):
    model_config = ConfigDict(frozen=True)

    title: str
    preset: str = "studio"
    voice: str = "kokoro:af_heart"
    library: str | None = None
    kicker: str | None = None
    end: str | None = None  # closing line on the end card
    url: str | None = None  # shown on the end card
    byline: str | None = None  # a credit line on the end card
    signature: bool = False  # the author's drawn signature in the corner and on the end card (see the README)
    beats: tuple[Beat, ...] = Field(min_length=1)
    path: str | None = None
    sha256: str = ""

    @property
    def word_count(self) -> int:
        return sum(len(b.words) for b in self.beats)


def _front_matter(src: str, where: str) -> tuple[dict[str, object], str]:
    if not src.startswith("---"):
        return {}, src
    parts = src.split("\n---", 1)
    if len(parts) != 2:
        raise ScriptError(f"{where}: front matter starts with '---' but never closes")
    head = parts[0].removeprefix("---")
    try:
        meta = yaml.safe_load(head) or {}
    except yaml.YAMLError as e:
        raise ScriptError(f"{where}: front matter is not valid YAML: {e}") from e
    if not isinstance(meta, dict):
        raise ScriptError(f"{where}: front matter must be a mapping")
    return meta, parts[1].lstrip("-\n")


def parse_script(src: str, path: str | None = None) -> Script:
    where = path or "<script>"
    meta, body = _front_matter(src, where)
    beats: list[Beat] = []
    title: str | None = None
    lines: list[str] = []
    directives: dict[str, str] = {}
    start_line = 0

    def flush(lineno: int) -> None:
        if title is None and not lines and not directives:
            return
        text = " ".join(" ".join(lines).split())
        if not text:
            raise ScriptError(f"{where}:{start_line}: beat {title or len(beats) + 1!r} has no narration")
        pause = None
        if "pause" in directives:
            try:
                pause = float(directives["pause"].rstrip("s"))
            except ValueError as e:
                raise ScriptError(f"{where}:{start_line}: pause must be seconds, got {directives['pause']!r}") from e
        beats.append(
            Beat(
                index=len(beats),
                title=title or f"Beat {len(beats) + 1}",
                text=text,
                on_screen=directives.get("text"),
                broll=tuple(h.strip() for h in directives.get("broll", "").split(",") if h.strip()),
                lower=directives.get("lower"),
                pause=pause,
            )
        )

    for n, raw in enumerate(body.splitlines(), start=1):
        line = raw.strip()
        if line.startswith("## ") or line.startswith("# "):
            flush(n)
            title, lines, directives, start_line = line.lstrip("#").strip(), [], {}, n
        elif line.startswith(">"):
            m = re.match(r">\s*(\w+)\s*:\s*(.*)$", line)
            if not m or m.group(1).lower() not in DIRECTIVES:
                raise ScriptError(
                    f"{where}:{n}: unknown direction {line!r}; use one of: "
                    + ", ".join(f"'> {d}: ...'" for d in sorted(DIRECTIVES))
                )
            directives[m.group(1).lower()] = m.group(2).strip()
        elif line:
            if not lines and title is None:
                start_line = n
            lines.append(_strip_inline_markdown(line))
    flush(len(body.splitlines()))

    if not beats:
        raise ScriptError(f"{where}: no beats found; start each beat with a '## Heading' line")
    doc_title = str(meta.get("title") or beats[0].title)
    return Script(
        title=doc_title,
        preset=str(meta.get("preset", "studio")),
        voice=str(meta.get("voice", "kokoro:af_heart")),
        library=str(meta["library"]) if meta.get("library") else None,
        kicker=str(meta["kicker"]) if meta.get("kicker") else None,
        end=str(meta["end"]) if meta.get("end") else None,
        url=str(meta["url"]) if meta.get("url") else None,
        byline=str(meta["byline"]) if meta.get("byline") else None,
        signature=bool(meta.get("signature", False)),
        beats=tuple(beats),
        path=path,
        sha256=hashlib.sha256(src.encode()).hexdigest(),
    )


def load_script(path: Path) -> Script:
    try:
        src = path.read_text(encoding="utf-8")
    except FileNotFoundError as e:
        raise ScriptError(f"script not found: {path}") from e
    return parse_script(src, str(path))


def _strip_inline_markdown(line: str) -> str:
    line = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line)  # links keep their text
    return line.replace("**", "").replace("__", "").replace("`", "")


def norm_word(w: str) -> str:
    """Lowercase, no punctuation: the form words are matched in (alignment, emphasis)."""
    return re.sub(r"[^a-z0-9%$]", "", w.lower().replace("’", "'").replace("'", ""))
