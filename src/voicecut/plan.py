"""The visual plan: for every beat, the b-roll search terms, the words to emphasise, and the shots, each
cut on a word.

Planners:
- `claude`: the Claude Messages API (your ANTHROPIC_API_KEY), structured output against PLAN_SCHEMA.
  Every exchange is written to a cassette (request, response, usage, cost) so it can be audited and
  replayed without a key.
- `replay`: re-sends nothing. It rebuilds the request from the job's inputs, checks it is byte-for-byte
  the recorded one, and returns the recorded answer.
- `rules`: a deterministic stand-in for tests and keyless runs. It matches words to clip tags. It is not
  a model, and the storyboard says so.

Whatever the planner returns, `check_plan` validates it against the library and the real word timings.
Claude gets one chance to repair a plan that fails; anything still wrong is corrected by code, and every
correction is listed on the storyboard.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, NamedTuple, cast

from pydantic import BaseModel, ConfigDict, Field

from .align import Word
from .errors import PlanError
from .library import Library
from .script import Script, norm_word

MODEL = os.environ.get("VOICECUT_PLAN_MODEL", "claude-sonnet-5-5")
PROMPT_VERSION = 4
# $ per million tokens: input, output, cache write, cache read
PRICES = {
    "claude-sonnet-5-5": (2.00, 10.00, 2.50, 0.10),
    "claude-opus-5-5": (4.00, 20.00, 5.00, 0.20),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
}


class Shot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    clip: str
    at_word: int = Field(ge=0)
    clip_from: float = Field(ge=0)
    why: str = ""


class BeatPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    beat: int = Field(ge=0)
    search: list[str]
    emphasis: list[str]
    shots: list[Shot] = Field(min_length=1)


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    planner: Literal["claude", "rules"]
    model: str | None = None
    script_sha256: str
    library_sha256: str
    beats: list[BeatPlan]
    fixes: list[str] = []  # corrections made by code after the planner answered

    def sha256(self) -> str:
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "beats": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "beat": {"type": "integer"},
                    "search": {"type": "array", "items": {"type": "string"}},
                    "emphasis": {"type": "array", "items": {"type": "string"}},
                    "shots": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "clip": {"type": "string"},
                                "at_word": {"type": "integer"},
                                "clip_from": {"type": "number"},
                                "why": {"type": "string"},
                            },
                            "required": ["clip", "at_word", "clip_from", "why"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["beat", "search", "emphasis", "shots"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["beats"],
    "additionalProperties": False,
}

SYSTEM = """You plan the b-roll for a short narrated video. The narration is already recorded; you see every word with the second it is spoken. You do not write or change narration.

For each beat, return:
- search: 2 to 4 short b-roll search terms for what the beat is about (what an editor would type into a stock library). They are stored with the plan even when the footage comes from the local library.
- emphasis: 1 to 3 single words from that beat (one word per item, copied as written) that carry its meaning: a number, a product feature, the key noun. They are highlighted in the captions. At most one per sentence unless the sentence lists numbers.
- shots: the clips that play under the beat, in order. Each shot starts on a word: at_word is that word's index in the beat (the first shot is at_word 0). Cut where the narration moves to something new that a different clip shows better; otherwise hold one clip. Every shot must last at least 1.2 seconds. A shot stays on screen until the next cut; the last shot of a beat also covers the pause after the beat (given with each beat), and the last shot of the video runs under the end card. clip_from is the second in the clip to start from: choose it so the moment the library describes is on screen while the words about it are spoken, and so clip_from plus the time the shot is on screen is no more than the clip's duration. why: one short line saying what the viewer sees and why it fits.

Rules:
- Use only clip ids from the library. Pick footage that shows what the words say at that moment, using the library's descriptions and timed moments.
- Prefer a phone clip when the narration is about mobile, and a desktop clip otherwise.
- Do not show the same seconds of the same clip twice. Reusing a clip from a different point is fine.
- Two shots in a row from the same clip must either continue exactly where the first one left off (the cut is then invisible) or jump at least a second; a small jump reads as a stutter.
- Plan every beat, in order, once."""


@dataclass(frozen=True)
class Pacing:
    """Where the edit puts each beat in time (from the preset and the voice): what a shot's real length depends on."""

    min_shot: float
    lead: float  # every cut lands this far ahead of its word
    beat_start: tuple[float, ...]  # each beat's start on the video's clock
    end: float  # the last shot runs to here, under the end card

    def after(self, beat: int, words: list[list[Word]]) -> float:
        """Seconds from a beat's last word to the next beat's first word (or to the end of the last shot)."""
        last = self.beat_start[beat] + words[beat][-1].end
        nxt = self.beat_start[beat + 1] + words[beat + 1][0].start if beat + 1 < len(words) else self.end
        return max(0.0, nxt - last)


class Span(NamedTuple):
    start: float  # seconds on the video's clock
    end: float
    clip_from: float  # second in the clip at the shot's first frame
    lead: float  # the shot starts this long before its word, so the clip starts that much before the planned point


def screen_spans(beats: list[BeatPlan], words: list[list[Word]], pace: Pacing) -> list[Span]:
    """Every shot as the edit plays it: (first second, end second, second in the clip at the first frame).

    A cut lands `pace.lead` ahead of its word, the first shot starts at 0 under the title card, and each shot
    runs until the next cut (the last one to `pace.end`). The timeline, the plan checks and QA all use this,
    so they agree on how long a shot is on screen and how much footage it needs.
    """
    cuts: list[tuple[float, float, float]] = []  # (start, word time, planned clip_from)
    for bp, ws in zip(beats, words, strict=True):
        b0 = pace.beat_start[bp.beat]
        for s in bp.shots:
            wt = b0 + ws[s.at_word].start
            cuts.append((max(0.0, wt - pace.lead), wt, s.clip_from))
    if cuts:
        cuts[0] = (0.0, cuts[0][1], cuts[0][2])
    return [
        Span(a, cuts[i + 1][0] if i + 1 < len(cuts) else pace.end, max(0.0, cfrom - (wt - a)), wt - a)
        for i, (a, wt, cfrom) in enumerate(cuts)
    ]


STUTTER = 1.0  # a cut back into the same clip must jump at least this far (or continue exactly)


def library_sha(lib: Library) -> str:
    blob = json.dumps([c.info.model_dump() | {"duration": round(c.duration, 2)} for c in lib.clips], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()


def beat_spans(words: list[list[Word]]) -> list[float]:
    """Each beat's spoken length (first word start to last word end)."""
    return [ws[-1].end - ws[0].start if ws else 0.0 for ws in words]


def describe_inputs(script: Script, lib: Library, words: list[list[Word]], pace: Pacing, style: str = "") -> str:
    """The user message: the timed narration and the library. Deterministic, so a replay can match it."""
    out = [f"Video: {script.title.replace('*', '')}"]
    if style:
        out.append(f"Style: {style}")
    out += ["", "NARRATION (index:word@seconds from the beat's start)"]
    for beat, ws in zip(script.beats, words, strict=True):
        t0 = ws[0].start if ws else 0.0
        hints = f" | editor's hints: {', '.join(beat.broll)}" if beat.broll else ""
        after = pace.after(beat.index, words)
        gap = (
            f"then {after:.1f}s before the next beat"
            if beat.index + 1 < len(words)
            else f"then {after:.1f}s to the end"
        )
        out.append(f'\nBeat {beat.index} "{beat.title}" ({beat_spans(words)[beat.index]:.1f}s, {gap}){hints}')
        if beat.on_screen:
            out.append(f"on-screen headline: {beat.on_screen}")
        out.append(" ".join(f"{i}:{w.text}@{w.start - t0:.1f}" for i, w in enumerate(ws)))
    out += ["", "LIBRARY"]
    for c in lib.clips:
        out.append(f"\n{c.id} ({c.kind}, {c.width}x{c.height}, {c.duration:.1f}s) {c.info.about}")
        if c.info.tags:
            out.append(f"tags: {', '.join(c.info.tags)}")
        for m in c.info.moments:
            out.append(f"  @{m.at:.1f}s {m.note}")
    return "\n".join(out)


# --- validation ---------------------------------------------------------------------------------


def check_plan(
    beats: list[BeatPlan], script: Script, lib: Library, words: list[list[Word]], pace: Pacing, strict: bool = True
) -> list[str]:
    """Problems with a plan, in words a planner can act on. Empty means valid.

    `strict=False` skips the style rules (repeated footage, stutter cuts, emphasis words) and keeps only what
    would break a render; that is what an approved plan is re-checked against when the voice is re-timed.
    """
    problems: list[str] = []
    if [b.beat for b in beats] != [b.index for b in script.beats]:
        problems.append(
            f"beats must be exactly {[b.index for b in script.beats]} in order; got {[b.beat for b in beats]}"
        )
        return problems
    placed: list[BeatPlan] = []  # the shots whose clip and cut are valid, to time the footage checks with
    index: list[tuple[int, int, Shot, bool]] = []  # (beat, shot number as planned, shot, last in its beat)
    for bp, ws in zip(beats, words, strict=True):
        n = len(ws)
        known = {norm_word(w.text) for w in ws}
        for e in bp.emphasis if strict else []:
            if norm_word(e) not in known:
                problems.append(f"beat {bp.beat}: emphasis {e!r} is not a word in that beat")
        last = -1
        good: list[tuple[int, Shot]] = []
        for k, s in enumerate(bp.shots):
            where = f"beat {bp.beat} shot {k + 1}"
            if s.clip not in lib.ids:
                problems.append(f"{where}: clip {s.clip!r} is not in the library")
                continue
            if k == 0 and s.at_word != 0:
                problems.append(f"{where}: the first shot must start at word 0")
            if s.at_word <= last or s.at_word >= n:
                problems.append(f"{where}: at_word {s.at_word} must be after the previous cut and below {n}")
                continue
            last = s.at_word
            good.append((k, s))
            length = shot_length(bp, k, ws)
            if length < pace.min_shot - 1e-6:
                problems.append(f"{where}: lasts {length:.2f}s; shots must be at least {pace.min_shot}s")
        if not bp.shots:
            problems.append(f"beat {bp.beat}: has no shots")
        if not good:  # time the rest of the edit as if this beat had a cut on its first word (not reported on)
            good = [(-1, Shot(clip=lib.clips[0].id, at_word=0, clip_from=0, why=""))]
        shots = [s.model_copy(update={"at_word": 0}) if i == 0 else s for i, (_, s) in enumerate(good)]
        placed.append(bp.model_copy(update={"shots": shots}))
        index += [(bp.beat, k, s, i == len(good) - 1) for i, (k, s) in enumerate(good)]

    # footage, in the order the edit plays it, with each shot's real time on screen
    used: list[tuple[str, float, float, int]] = []
    prev: tuple[str, float] | None = None  # (clip, second in it where the previous shot ended)
    for (beat, k, s, last_in_beat), sp in zip(index, screen_spans(placed, words, pace), strict=True):
        if k < 0:
            prev = None
            continue
        where = f"beat {beat} shot {k + 1}"
        clip = lib.get(s.clip)
        held = sp.end - sp.start
        if sp.clip_from + held > clip.duration + 0.05:
            through = " (through the pause after the beat)" if last_in_beat else ""
            problems.append(
                f"{where}: {s.clip} is {clip.duration:.1f}s long and this shot is on screen {held:.1f}s{through}, "
                f"so it cannot start at {s.clip_from:.1f}s (latest start {max(0, clip.duration - held + sp.lead):.1f}s)"
            )
        if strict and prev and prev[0] == s.clip and 0.05 <= abs(sp.clip_from - prev[1]) < STUTTER:
            problems.append(
                f"{where}: cuts back into {s.clip} {sp.clip_from - prev[1]:+.1f}s from where the previous shot left "
                f"it, which reads as a stutter; continue from {prev[1] + sp.lead:.1f}s or jump at least {STUTTER:.0f}s"
            )
        elif strict:
            for c, a, b, b2 in used:
                if c == s.clip and sp.clip_from < b - 0.25 and a < sp.clip_from + held - 0.25:
                    problems.append(
                        f"{where}: shows {c} {sp.clip_from:.1f}-{sp.clip_from + held:.1f}s, "
                        f"which beat {b2} already showed ({a:.1f}-{b:.1f}s)"
                    )
                    break
        used.append((s.clip, sp.clip_from, sp.clip_from + held, beat))
        prev = (s.clip, sp.clip_from + held)
    return problems


def _flat(beats: list[BeatPlan]) -> list[tuple[int, int, Shot, bool]]:
    """(beat, index in the beat, shot, is the beat's last shot) in the order the edit plays them."""
    return [(bp.beat, k, s, k == len(bp.shots) - 1) for bp in beats for k, s in enumerate(bp.shots)]


def shot_length(bp: BeatPlan, k: int, ws: list[Word]) -> float:
    """Seconds from this shot's word to the next shot's word (or the end of the beat)."""
    a = ws[bp.shots[k].at_word].start
    b = ws[bp.shots[k + 1].at_word].start if k + 1 < len(bp.shots) else ws[-1].end
    return b - a


def repair(beats: list[BeatPlan], script: Script, lib: Library, words: list[list[Word]], pace: Pacing) -> list[str]:
    """Correct what is still wrong after the planner's last answer. Returns what was changed."""
    fixes: list[str] = []
    for bp, ws in zip(beats, words, strict=True):
        known = {norm_word(w.text): w.text for w in ws}
        keep = [e for e in bp.emphasis if norm_word(e) in known]
        for e in [e for e in bp.emphasis if e not in keep]:
            fixes.append(f"beat {bp.beat}: dropped emphasis {e!r} (not in the beat)")
        bp.emphasis = keep
        shots = [s for s in bp.shots if s.clip in lib.ids and 0 <= s.at_word < len(ws)]
        shots.sort(key=lambda s: s.at_word)
        if not shots:
            shots = [Shot(clip=lib.clips[0].id, at_word=0, clip_from=0, why="fallback: no valid shot")]
            fixes.append(f"beat {bp.beat}: no valid shot; used {lib.clips[0].id}")
        shots[0].at_word = 0
        merged: list[Shot] = []
        for s in shots:
            if merged and s.at_word <= merged[-1].at_word:
                continue
            merged.append(s)
        bp.shots = merged
        k = 0
        while k < len(bp.shots):  # merge shots that are too short into the previous one
            if len(bp.shots) > 1 and shot_length(bp, k, ws) < pace.min_shot:
                gone = bp.shots.pop(k if k > 0 else 1)
                fixes.append(f"beat {bp.beat}: merged a {gone.clip} shot shorter than {pace.min_shot}s")
                k = 0
                continue
            k += 1

    # footage, in play order: no stutter cuts, enough clip for the time on screen, no seconds shown twice
    used: list[tuple[str, float, float]] = []
    prev: tuple[str, float] | None = None
    for i, (beat, _, s, _) in enumerate(_flat(beats)):
        sp = screen_spans(beats, words, pace)[i]
        clip, held = lib.get(s.clip), sp.end - sp.start
        latest = max(0.0, clip.duration - held)  # latest second in the clip the shot can start on screen
        if prev and prev[0] == s.clip and 0.05 <= abs(sp.clip_from - prev[1]) < STUTTER and prev[1] <= latest:
            fixes.append(f"beat {beat}: {s.clip} continues from {prev[1]:.1f}s instead of cutting back into it")
            s.clip_from = round(prev[1] + sp.lead, 3)
        elif sp.clip_from > latest + 0.05:
            fixes.append(
                f"beat {beat}: {s.clip} start moved {s.clip_from:.1f}s -> {latest + sp.lead:.1f}s to fit the shot"
            )
            s.clip_from = round(latest + sp.lead, 3)
        else:
            for c, a, b in used:  # the same seconds shown twice: move to free footage if the clip has any
                if c == s.clip and sp.clip_from < b - 0.25 and a < sp.clip_from + held - 0.25:
                    spots = [
                        t
                        for t in (b, a - held)
                        if 0 <= t <= latest + 1e-6
                        and not any(c2 == s.clip and t < b2 - 0.25 and a2 < t + held - 0.25 for c2, a2, b2 in used)
                        and not (prev and prev[0] == s.clip and 0.05 <= abs(t - prev[1]) < STUTTER)
                    ]
                    if spots:
                        fixes.append(f"beat {beat}: {s.clip} moved to {spots[0]:.1f}s so no seconds repeat")
                        s.clip_from = round(spots[0] + sp.lead, 3)
                    break
        sp = screen_spans(beats, words, pace)[i]
        used.append((s.clip, sp.clip_from, sp.clip_from + held))
        prev = (s.clip, sp.clip_from + held)
    return fixes


# --- planners -----------------------------------------------------------------------------------


def plan_rules(script: Script, lib: Library, words: list[list[Word]], pace: Pacing, max_shot: float = 5.5) -> Plan:
    """Deterministic stand-in: one clip per sentence (long sentences split), picked by word overlap with the
    clip's tags and notes, each clip played forward from where it was last left so no seconds repeat."""

    def toks(s: str) -> set[str]:
        return {norm_word(t) for t in re.split(r"[\s,/|]+", s) if len(norm_word(t)) > 2}

    clip_toks = {
        c.id: toks(" ".join([c.info.about, *c.info.tags, *(m.note for m in c.info.moments)])) for c in lib.clips
    }
    cursor = {c.id: 0.0 for c in lib.clips}
    out: list[BeatPlan] = []
    for beat, ws in zip(script.beats, words, strict=True):
        spans = _sentences(ws, max_shot)
        shots: list[Shot] = []
        for k, (a, b) in enumerate(spans):
            end = ws[spans[k + 1][0]].start if k + 1 < len(spans) else ws[-1].end
            length = end - ws[a].start
            want = toks(" ".join(w.text for w in ws[a:b]) + " " + " ".join(beat.broll))
            ranked = sorted(lib.clips, key=lambda c: (-len(want & clip_toks[c.id]), lib.clips.index(c)))
            fits = [c for c in ranked if c.duration - cursor[c.id] >= length]
            clip = fits[0] if fits else max(ranked, key=lambda c: c.duration - cursor[c.id])
            start = cursor[clip.id] if fits else max(0.0, clip.duration - length)
            if shots and shots[-1].clip == clip.id and abs(start - cursor[clip.id]) < 1e-6 and fits:
                cursor[clip.id] += length  # the same clip simply keeps playing
                continue
            shots.append(Shot(clip=clip.id, at_word=a, clip_from=round(start, 2), why="most tag words in common"))
            cursor[clip.id] = start + length + 0.3
        nums = [w.text for w in ws if any(ch.isdigit() for ch in w.text)]
        longest = max(ws, key=lambda w: len(norm_word(w.text))).text if ws else ""
        out.append(
            BeatPlan(
                beat=beat.index,
                search=list(beat.broll) or [beat.title.lower()],
                emphasis=(nums or [longest])[:2],
                shots=shots,
            )
        )
    fixes = repair(out, script, lib, words, pace)
    return Plan(planner="rules", script_sha256=script.sha256, library_sha256=library_sha(lib), beats=out, fixes=fixes)


def _sentences(ws: list[Word], max_shot: float) -> list[tuple[int, int]]:
    """Word ranges per sentence, with any range longer than `max_shot` seconds split at its middle word."""
    cuts = [0] + [i + 1 for i, w in enumerate(ws[:-1]) if w.text.endswith((".", "?", "!"))] + [len(ws)]
    spans = list(zip(cuts, cuts[1:], strict=False))
    out: list[tuple[int, int]] = []
    while spans:
        a, b = spans.pop(0)
        t0, t1 = ws[a].start, ws[b - 1].end
        if t1 - t0 > max_shot and b - a > 3:
            mid = min(range(a + 1, b), key=lambda i: abs(ws[i].start - (t0 + t1) / 2))
            spans[:0] = [(a, mid), (mid, b)]
        else:
            out.append((a, b))
    return out


class Cassette:
    """Recorded exchanges with the Messages API, in order. Auth headers are never part of a request."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.exchanges: list[dict[str, Any]] = json.loads(path.read_text())["exchanges"] if path.exists() else []

    @staticmethod
    def key(request: dict[str, Any]) -> str:
        return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()

    def save(self) -> None:
        total = sum(e["cost_usd"] for e in self.exchanges)
        self.path.write_text(
            json.dumps({"exchanges": self.exchanges, "total_cost_usd": round(total, 6)}, indent=1) + "\n"
        )


def worst_case(model: str, request: dict[str, Any]) -> float:
    """An upper bound on what a request can cost: a token per 3 characters of prompt, and all of max_tokens out."""
    pi, po, _, _ = PRICES.get(model, PRICES["claude-sonnet-5-5"])
    chars = len(json.dumps(request["messages"])) + len(request["system"]) + len(json.dumps(request["output_config"]))
    return float(chars / 3 * pi + int(request["max_tokens"]) * po) / 1e6


def cost(model: str, usage: dict[str, Any]) -> float:
    pi, po, pw, pr = PRICES.get(model, PRICES["claude-sonnet-5-5"])
    return (
        float(
            usage.get("input_tokens", 0) * pi
            + usage.get("output_tokens", 0) * po
            + (usage.get("cache_creation_input_tokens") or 0) * pw
            + (usage.get("cache_read_input_tokens") or 0) * pr
        )
        / 1e6
    )


Sender = Callable[[dict[str, Any]], dict[str, Any]]


def live_sender() -> Sender:
    """Send a request with the Anthropic SDK and return the response as a plain dict."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        raise PlanError("ANTHROPIC_API_KEY is not set. Put it in .env, or plan without a key: --planner rules")
    import anthropic

    client = anthropic.Anthropic()

    def send(request: dict[str, Any]) -> dict[str, Any]:
        try:
            msg = client.messages.create(**request)
        except anthropic.AuthenticationError as e:
            raise PlanError("ANTHROPIC_API_KEY was rejected") from e
        except anthropic.RateLimitError as e:
            raise PlanError("rate limited by the Claude API; run again in a minute") from e
        except anthropic.APIStatusError as e:
            raise PlanError(f"Claude API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise PlanError(f"could not reach the Claude API: {e}") from e
        return cast(dict[str, Any], msg.to_dict())

    return send


def plan_claude(
    script: Script,
    lib: Library,
    words: list[list[Word]],
    pace: Pacing,
    cassette: Cassette,
    mode: Literal["live", "replay"],
    max_usd: float = 1.0,
    style: str = "",
) -> Plan:
    send = live_sender() if mode == "live" else None
    if mode == "live":
        cassette.exchanges = []
    messages: list[dict[str, Any]] = [{"role": "user", "content": describe_inputs(script, lib, words, pace, style)}]
    spent = 0.0
    beats: list[BeatPlan] = []
    for attempt in range(2):
        request = {
            "model": MODEL,
            "max_tokens": 16000,
            "system": SYSTEM,
            "messages": messages,
            "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": PLAN_SCHEMA}},
        }
        if mode == "replay":
            if attempt >= len(cassette.exchanges):
                raise PlanError(f"{cassette.path}: the recording ends before exchange {attempt + 1}")
            rec = cassette.exchanges[attempt]
            if rec["request_sha256"] != Cassette.key(request):
                raise PlanError(
                    f"{cassette.path}: exchange {attempt + 1} no longer matches; "
                    + _what_changed(rec["request"], request)
                    + ". Record again with --planner claude"
                )
            response = rec["response"]
        else:
            assert send is not None
            if spent + worst_case(MODEL, request) > max_usd:
                raise PlanError(
                    f"this call could cost up to ${worst_case(MODEL, request):.2f}, which with ${spent:.2f} spent "
                    f"could pass the ${max_usd:.2f} cap (--max-usd); nothing was sent"
                )
            response = send(request)
            usd = cost(MODEL, response.get("usage", {}))
            spent += usd
            cassette.exchanges.append(
                {
                    "request_sha256": Cassette.key(request),
                    "request": request,
                    "response": response,
                    "cost_usd": round(usd, 6),
                }
            )
            cassette.save()
        if response.get("stop_reason") == "refusal":
            raise PlanError("Claude declined to plan this script (stop_reason refusal)")
        if response.get("stop_reason") == "max_tokens":
            raise PlanError("the plan was cut off at max_tokens; shorten the script or split it")
        text = next((b["text"] for b in response["content"] if b["type"] == "text"), "")
        try:
            beats = [BeatPlan.model_validate(b) for b in json.loads(text)["beats"]]
        except (ValueError, KeyError) as e:
            raise PlanError(f"the plan did not match the schema: {e}") from e
        problems = check_plan(beats, script, lib, words, pace)
        if not problems or attempt == 1:
            break
        messages = messages + [
            {"role": "assistant", "content": text},
            {
                "role": "user",
                "content": "These problems were found by checking your plan against the library "
                "and the timings. Fix them and return the whole plan again:\n- " + "\n- ".join(problems),
            },
        ]
    fixes = repair(beats, script, lib, words, pace)
    return Plan(
        planner="claude",
        model=MODEL,
        script_sha256=script.sha256,
        library_sha256=library_sha(lib),
        beats=beats,
        fixes=fixes,
    )


def _what_changed(old: dict[str, Any], new: dict[str, Any]) -> str:
    for k in ("model", "system", "output_config", "max_tokens"):
        if old.get(k) != new.get(k):
            return f"the {k.replace('_', ' ')} changed"
    for i, (a, b) in enumerate(zip(old["messages"], new["messages"], strict=False)):
        if a != b:
            return f"message {i + 1} ({a['role']}) changed: the script, its timings or the library differ"
    return "the number of messages changed"
