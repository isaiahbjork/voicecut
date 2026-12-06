import json
from pathlib import Path

import pytest

from voicecut import plan as planmod
from voicecut.config import FORMATS
from voicecut.errors import PlanError
from voicecut.job import Job
from voicecut.plan import (
    BeatPlan,
    Cassette,
    Plan,
    Shot,
    check_plan,
    plan_claude,
    plan_rules,
    repair,
    screen_spans,
    shot_length,
)
from voicecut.timeline import build

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_rules_plan_is_valid(project: Path) -> None:
    job = Job(project)
    p = plan_rules(job.script, job.library, job.words(), job.pacing())
    assert check_plan(p.beats, job.script, job.library, job.words(), job.pacing()) == []
    assert p.planner == "rules"


def test_check_names_every_problem_and_repair_fixes_them(project: Path) -> None:
    job = Job(project)
    words = job.words()
    beats = [
        BeatPlan(
            beat=0,
            search=["x"],
            emphasis=["twelve", "sixteen"],
            shots=[
                Shot(clip="desk-a", at_word=0, clip_from=13.5),  # runs off the end of a 14 s clip
                Shot(clip="desk-b", at_word=9, clip_from=0.0),
                Shot(clip="desk-b", at_word=10, clip_from=0.0),  # too short, and repeats desk-b 0 s
            ],
        ),
        BeatPlan(beat=1, search=["x"], emphasis=["code"], shots=[Shot(clip="nope", at_word=0, clip_from=0)]),
        BeatPlan(beat=2, search=["x"], emphasis=["phone"], shots=[Shot(clip="desk-b", at_word=0, clip_from=0.0)]),
    ]
    pace = job.pacing()
    problems = "\n".join(check_plan(beats, job.script, job.library, words, pace))
    for expected in (
        "'sixteen' is not a word",
        "cannot start at 13.5s",
        "at least 1.2s",
        "'nope' is not in the library",
        "stutter",  # desk-b straight after desk-b, from 0 s again
        "already showed",  # beat 2 shows desk-b 0 s a third time
    ):
        assert expected in problems
    fixes = repair(beats, job.script, job.library, words, pace)
    assert fixes
    assert check_plan(beats, job.script, job.library, words, pace) == []


def test_a_beats_last_shot_needs_footage_through_the_pause_after_it(project: Path) -> None:
    """The word-to-word length is not what plays: the last shot of a beat holds through the gap to the next beat."""
    job = Job(project)
    words, pace = job.words(), job.pacing()
    plan = plan_rules(job.script, job.library, words, pace)
    beat = plan.beats[0]
    clip = job.library.get(beat.shots[-1].clip)
    k = len(beat.shots) - 1
    spoken = shot_length(beat, k, words[0])
    beat.shots[-1].clip_from = round(clip.duration - spoken, 2)  # enough for the words, not for the pause
    problems = check_plan(plan.beats, job.script, job.library, words, pace, strict=False)
    assert any("through the pause after the beat" in p for p in problems), problems
    repair(plan.beats, job.script, job.library, words, pace)
    assert check_plan(plan.beats, job.script, job.library, words, pace) == []


def test_cutting_back_into_the_same_clip_is_a_stutter(project: Path) -> None:
    job = Job(project)
    words, pace = job.words(), job.pacing()
    shots = [Shot(clip="desk-a", at_word=0, clip_from=0.0), Shot(clip="desk-a", at_word=5, clip_from=0.0)]
    beats = [
        BeatPlan(beat=0, search=["x"], emphasis=[], shots=shots),
        BeatPlan(beat=1, search=["x"], emphasis=[], shots=[Shot(clip="desk-b", at_word=0, clip_from=0)]),
        BeatPlan(beat=2, search=["x"], emphasis=[], shots=[Shot(clip="phone", at_word=0, clip_from=0)]),
    ]
    first, second = screen_spans(beats, words, pace)[:2]
    shots[1].clip_from = round(first.end - first.start + second.lead + 0.4, 3)  # skips 0.4 s ahead in the clip
    assert any("stutter" in p for p in check_plan(beats, job.script, job.library, words, pace))
    fixes = repair(beats, job.script, job.library, words, pace)
    assert any("continues from" in f for f in fixes)
    assert check_plan(beats, job.script, job.library, words, pace) == []
    # an exact continuation is no cut at all: the timeline draws one shot
    tl, _ = build(job.script, job.preset, FORMATS["16x9"], _plan(job, beats), job.library, job.durations(), words)
    assert [s.clip for s in tl.shots] == ["desk-a", "desk-b", "phone"]


def _plan(job: Job, beats: list[BeatPlan]) -> Plan:
    return Plan(planner="rules", script_sha256=job.script.sha256, library_sha256="x", beats=beats)


@pytest.mark.parametrize("name", ["hearthwood", "dew-theory", "explainer"])
def test_recorded_claude_plans_replay_exactly(name: str) -> None:
    """The committed cassette must still match the request this code builds from the recorded timings."""
    job = Job(SAMPLES / name / "script.md")
    recorded = json.loads((SAMPLES / name / "plan.json").read_text())
    p = plan_claude(
        job.script,
        job.library,
        job.recorded_words(),
        job.recorded_pacing(),
        Cassette(job.cassette_path),
        "replay",
        style=job.style_note(),
    )
    assert p.model_dump()["beats"] == recorded["beats"]
    assert p.planner == "claude" and p.model == recorded["model"]


def test_replay_stops_when_the_prompt_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    job = Job(SAMPLES / "hearthwood" / "script.md")
    monkeypatch.setattr(planmod, "SYSTEM", planmod.SYSTEM + " Be brief.")
    with pytest.raises(PlanError, match="the system changed"):
        plan_claude(
            job.script,
            job.library,
            job.recorded_words(),
            job.recorded_pacing(),
            Cassette(job.cassette_path),
            "replay",
            style=job.style_note(),
        )


def test_cassettes_hold_no_credentials() -> None:
    for c in SAMPLES.glob("*/plan.cassette.json"):
        text = c.read_text()
        assert "sk-ant" not in text and "x-api-key" not in text.lower() and "authorization" not in text.lower()
