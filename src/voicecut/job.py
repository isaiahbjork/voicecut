"""One video job, step by step. Each step writes its result next to the script, so any step can be re-run.

<script dir>/
  script.md
  words.json          word timings from the voice that will be rendered
  plan.json           the visual plan            \\  kept in git: what a person
  plan.cassette.json  the Claude exchange(s)      |  reviewed and approved,
  storyboard.html     what the person approves    |  and why
  approval.json       who approved which plan    /
  qa-9x16.json ...    the QA reports
  run.json            how long each step took
  out/                narration, stems, mix, renders, SRT, thumbnails (not kept in git)
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from . import qa
from .align import Word, align_beats
from .captions import Page, srt
from .config import FORMATS, load_preset
from .errors import ApprovalError, PlanError
from .library import load_library
from .mixdown import build_mix
from .plan import Cassette, Pacing, Plan, check_plan, library_sha, plan_claude, plan_rules
from .render import mux, render_video
from .script import load_script
from .storyboard import write_storyboard
from .timeline import Timeline, Timing, build, lay_out_time, pacing
from .voice import get_voice, synthesize_beats
from .voice.cache import BeatAudio

Planner = Literal["auto", "claude", "replay", "rules"]


def say(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class Job:
    def __init__(self, script_path: Path, voice: str | None = None) -> None:
        self.script_path = script_path.resolve()
        self.script = load_script(self.script_path)
        self.dir = self.script_path.parent
        self.out = self.dir / "out"
        self.preset = load_preset(self.script.preset)
        lib_path = self.dir / (self.script.library or "library.yaml")
        self.library = load_library(lib_path)
        self.voice = get_voice(voice or self.script.voice)
        self.cache = Path(os.environ.get("VOICECUT_CACHE", Path.home() / ".cache" / "voicecut" / "beats"))
        self._audio: list[BeatAudio] | None = None
        self.timings: dict[str, float] = {}
        self._words: list[list[Word]] | None = None

    # --- paths ---
    @property
    def plan_path(self) -> Path:
        return self.dir / "plan.json"

    @property
    def cassette_path(self) -> Path:
        return self.dir / "plan.cassette.json"

    @property
    def approval_path(self) -> Path:
        return self.dir / "approval.json"

    # --- steps ---
    def voiced(self) -> list[BeatAudio]:
        if self._audio is None:
            t = time.time()
            self._audio = synthesize_beats(
                self.script,
                self.voice,
                self.cache,
                self.preset.audio.lufs,
                self.preset.audio.true_peak,
                self.preset.timing.max_pause,
            )
            fresh = sum(not a.cached for a in self._audio)
            self.note("voice_s", time.time() - t, cached=fresh == 0, fresh=fresh)
            say(
                f"voice   {len(self._audio)} beats ({fresh} synthesized, {len(self._audio) - fresh} cached) "
                f"with {self.voice.spec} in {time.time() - t:.1f}s"
            )
        return self._audio

    def words(self) -> list[list[Word]]:
        if self._words is None:
            audios = self.voiced()
            pending = sum(not a.path.with_suffix(".words.json").exists() for a in audios)
            t = time.time()
            self._words = align_beats(list(self.script.beats), audios)
            heard = self.heard_share()
            self.note("align_s", time.time() - t, cached=pending == 0)
            (self.dir / "words.json").write_text(
                json.dumps(
                    {
                        "voice": self.voice.spec,
                        "beats": [
                            {"duration": round(a.duration, 3), "words": [asdict(w) for w in ws]}
                            for a, ws in zip(self.voiced(), self._words, strict=True)
                        ],
                    },
                    indent=1,
                )
                + "\n"
            )
            say(
                f"align   {sum(len(w) for w in self._words)} words timed, {heard:.0%} heard exactly, "
                f"in {time.time() - t:.1f}s"
            )
        return self._words

    def note(self, key: str, seconds: float, *, cached: bool = False, **extra: object) -> None:
        """Step timings, kept in run.json (the numbers the README and site quote). A step that only
        read its cache keeps the timing of the last run that did the work."""
        path = self.dir / "run.json"
        data = json.loads(path.read_text()) if path.exists() else {}
        if cached and key in data:
            return
        data[key] = round(seconds, 2)
        for k, v in extra.items():
            data[f"{key.removesuffix('_s')}_{k}"] = v
        path.write_text(json.dumps(data, indent=1) + "\n")

    def heard_share(self) -> float:
        ws = [w for b in self.words() for w in b]
        return sum(w.heard for w in ws) / max(1, len(ws))

    def durations(self) -> list[float]:
        return [a.duration for a in self.voiced()]

    def pacing(self) -> Pacing:
        return pacing(lay_out_time(self.script, self.preset, self.durations(), self.words()), self.preset)

    def load_plan(self) -> Plan | None:
        if not self.plan_path.exists():
            return None
        plan = Plan.model_validate_json(self.plan_path.read_text())
        if plan.script_sha256 != self.script.sha256 or plan.library_sha256 != library_sha(self.library):
            return None
        return plan

    def plan(self, planner: Planner = "auto", max_usd: float = 1.0) -> Plan:
        existing = self.load_plan()
        if existing and planner == "auto":
            self.check_fits(existing)
            say(f"plan    kept plan.json ({existing.planner}, {existing.sha256()[:12]})")
            self.storyboard(existing)
            return existing
        if planner == "auto":
            if not os.environ.get("ANTHROPIC_API_KEY") and self._stale_planner() == "claude":
                raise PlanError(
                    "plan.json was made by Claude for an earlier version of the script or library; set "
                    "ANTHROPIC_API_KEY to plan again with Claude, or pass --planner rules to replace it"
                )
            planner = "claude" if os.environ.get("ANTHROPIC_API_KEY") else "rules"
        words, pace = self.words(), self.pacing()
        t = time.time()
        if planner == "rules":
            plan = plan_rules(self.script, self.library, words, pace)
        else:
            cassette = Cassette(self.cassette_path)
            if planner == "replay":
                words, pace = self.recorded_words(), self.recorded_pacing()
            plan = plan_claude(
                self.script,
                self.library,
                words,
                pace,
                cassette,
                "live" if planner == "claude" else "replay",
                max_usd,
                self.style_note(),
            )
            if planner == "claude":
                recorded = {"durations": self.durations(), "words": [[asdict(w) for w in b] for b in words]}
                (self.dir / "plan.words.json").write_text(json.dumps(recorded) + "\n")
        self.plan_path.write_text(plan.model_dump_json(indent=1) + "\n")
        self.note("plan_s", time.time() - t)
        still = check_plan(plan.beats, self.script, self.library, self.words(), self.pacing())
        say(
            f"plan    {plan.planner} plan {plan.sha256()[:12]} in {time.time() - t:.1f}s"
            + (f", {len(plan.fixes)} corrected by code" if plan.fixes else "")
            + (f", {len(still)} still open (listed on the storyboard)" if still else "")
        )
        self.storyboard(plan)
        return plan

    def style_note(self) -> str:
        return " ".join(x for x in (self.preset.description, self.preset.pace) if x)

    def _recorded(self) -> dict[str, list]:  # type: ignore[type-arg]
        p = self.dir / "plan.words.json"
        if not p.exists():
            raise PlanError(f"{p} is missing; it is written when a plan is recorded with --planner claude")
        data: dict[str, list] = json.loads(p.read_text())  # type: ignore[type-arg]
        return data

    def recorded_words(self) -> list[list[Word]]:
        """The timings Claude was shown when the plan was recorded (a replay must rebuild that exact request)."""
        return [[Word(**w) for w in b] for b in self._recorded()["words"]]

    def recorded_pacing(self) -> Pacing:
        """The pacing at recording time: the beat lengths of the voice Claude planned against."""
        durations = [float(d) for d in self._recorded()["durations"]]
        return pacing(lay_out_time(self.script, self.preset, durations, self.recorded_words()), self.preset)

    def _stale_planner(self) -> str | None:
        """Who made the plan.json on disk, if it is there but no longer matches the script or library."""
        if not self.plan_path.exists():
            return None
        planner: str = json.loads(self.plan_path.read_text()).get("planner", "")
        return planner

    def check_fits(self, plan: Plan) -> None:
        problems = check_plan(plan.beats, self.script, self.library, self.words(), self.pacing(), strict=False)
        if problems:
            raise PlanError(
                "the approved plan no longer fits this voice's timing:\n  "
                + "\n  ".join(problems)
                + "\nplan again (voicecut plan) and approve the new storyboard"
            )

    def storyboard(self, plan: Plan) -> Path:
        cost: float | None = None
        sent_back: list[str] = []
        if plan.planner == "claude" and self.cassette_path.exists():
            tape = json.loads(self.cassette_path.read_text())
            cost = tape.get("total_cost_usd")
            for x in tape["exchanges"][1:]:  # a follow-up exchange carries the problems code sent back
                note = x["request"]["messages"][-1]["content"]
                sent_back += [ln[2:] for ln in note.splitlines() if ln.startswith("- ")]
        approval = self.approval()
        by = approval["by"] if approval and approval["plan_sha256"] == plan.sha256() else None
        try:
            ref = str(self.script_path.relative_to(Path.cwd()))
        except ValueError:
            ref = self.script_path.name
        return write_storyboard(
            self.dir / "storyboard.html",
            self.script,
            plan,
            self.library,
            self.words(),
            self.durations(),
            self.voice.spec,
            cost,
            by,
            sent_back,
            ref,
            self.pacing(),
            check_plan(plan.beats, self.script, self.library, self.words(), self.pacing()),
        )

    def approval(self) -> dict[str, str] | None:
        return json.loads(self.approval_path.read_text()) if self.approval_path.exists() else None

    def approve(self, by: str) -> dict[str, str]:
        plan = self.load_plan()
        if plan is None:
            raise ApprovalError("there is no current plan for this script; run voicecut plan first")
        record = {
            "by": by,
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "plan_sha256": plan.sha256(),
            "script_sha256": self.script.sha256,
        }
        self.approval_path.write_text(json.dumps(record, indent=1) + "\n")
        self.storyboard(plan)
        return record

    def approved_plan(self) -> Plan:
        plan = self.load_plan()
        if plan is None:
            raise ApprovalError(
                "no plan for this version of the script; run voicecut plan, review storyboard.html, "
                "then voicecut approve"
            )
        a = self.approval()
        if not a:
            raise ApprovalError(
                f"the plan has not been approved; review {self.dir / 'storyboard.html'}, then "
                f"voicecut approve {self.script_path.name} --by NAME"
            )
        if a["plan_sha256"] != plan.sha256():
            raise ApprovalError("the plan changed after it was approved; review the storyboard again and re-approve")
        return plan

    def pauses(self, timing: Timing) -> list[tuple[float, float]]:
        """The gaps between beats that the script asked for with `pause:`."""
        d = self.durations()
        return [
            (timing.beat_start[i] + d[i] - 0.05, timing.beat_start[i + 1] + 0.05)
            for i, b in enumerate(self.script.beats[:-1])
            if b.pause and b.pause > self.preset.qa.max_silence
        ]

    def timelines(self, plan: Plan, aspects: list[str]) -> list[tuple[Timeline, list[Page]]]:
        return [
            build(self.script, self.preset, FORMATS[a], plan, self.library, self.durations(), self.words())
            for a in aspects
        ]

    def render(self, aspects: list[str], crf: int = 20, skip_video: bool = False) -> dict[str, qa.Report]:
        """Mix, check, render, check again. A render that fails QA is kept as *.failed.mp4 and nothing ships:
        the previous video, SRT and thumbnail for that format are removed before anything is checked."""
        plan = self.approved_plan()
        self.check_fits(plan)
        self.out.mkdir(exist_ok=True)
        if not skip_video:
            for a in aspects:
                for f in (
                    f"{self.dir.name}-{a}.mp4",
                    f"{self.dir.name}-{a}.failed.mp4",
                    f"captions-{a}.srt",
                    f"thumb-{a}.jpg",
                ):
                    (self.out / f).unlink(missing_ok=True)
        built = self.timelines(plan, aspects)
        timing = lay_out_time(self.script, self.preset, self.durations(), self.words())
        t = time.time()
        mix = build_mix(self.out, self.voiced(), timing.beat_start, timing.total, timing.words, self.preset.audio)
        self.note("mix_s", time.time() - t)
        say(
            f"mix     {mix.loudness.integrated:.1f} LUFS, true peak {mix.loudness.true_peak:.1f} dBTP "
            f"in {time.time() - t:.1f}s"
        )
        reports: dict[str, qa.Report] = {}
        for tl, _ in built:
            r = qa.Report(tl.aspect)
            qa.check_edit(tl, self.preset, r)
            qa.check_sound(mix, self.preset, timing.words[0].start, timing.words[-1].end, r, self.pauses(timing))
            qa.check_alignment(self.heard_share(), self.preset, r)
            reports[tl.aspect] = r
        failed = [a for a, r in reports.items() if not r.ok]
        if failed or skip_video:
            for a, r in reports.items():
                r.save(self.dir / f"qa-{a}.json")
            return reports
        t = time.time()
        silent = render_video(self.out, self.library, [tl for tl, _ in built], crf)
        self.note("render_s", time.time() - t, formats=",".join(aspects), video_seconds=round(timing.total, 2))
        say(f"render  {', '.join(aspects)} in {time.time() - t:.0f}s")
        for tl, _ in built:
            video, thumb = silent[tl.aspect]
            final = mux(video, mix.mix, self.out / f"{self.dir.name}-{tl.aspect}.mp4")
            video.unlink()
            qa.check_file(final, tl, self.preset, reports[tl.aspect])
            if reports[tl.aspect].ok:
                (self.out / f"captions-{tl.aspect}.srt").write_text(srt(timing.words))
            else:
                final.rename(final.with_suffix(".failed.mp4"))
                thumb.unlink(missing_ok=True)
            reports[tl.aspect].save(self.dir / f"qa-{tl.aspect}.json")
        return reports
