import json
from pathlib import Path

import pytest

from voicecut import plan as planmod
from voicecut.errors import PlanError
from voicecut.job import Job
from voicecut.plan import BeatPlan, Cassette, Shot, check_plan, plan_claude, plan_rules, repair

SAMPLES = Path(__file__).resolve().parents[1] / "samples"


def test_rules_plan_is_valid(project: Path) -> None:
    job = Job(project)
    p = plan_rules(job.script, job.library, job.words(), 1.2)
    assert check_plan(p.beats, job.script, job.library, job.words(), 1.2) == []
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
        BeatPlan(beat=2, search=["x"], emphasis=["phone"], shots=[Shot(clip="desk-a", at_word=0, clip_from=0.0)]),
    ]
    problems = "\n".join(check_plan(beats, job.script, job.library, words, 1.2))
    for expected in (
        "'sixteen' is not a word",
        "cannot start at 13.5s",
        "at least 1.2s",
        "'nope' is not in the library",
        "already showed",
    ):
        assert expected in problems
    fixes = repair(beats, job.script, job.library, words, 1.2)
    assert fixes
    assert check_plan(beats, job.script, job.library, words, 1.2) == []


@pytest.mark.parametrize("name", ["hearthwood", "dew-theory", "explainer"])
def test_recorded_claude_plans_replay_exactly(name: str) -> None:
    """The committed cassette must still match the request this code builds from the recorded timings."""
    job = Job(SAMPLES / name / "script.md")
    recorded = json.loads((SAMPLES / name / "plan.json").read_text())
    p = plan_claude(
        job.script,
        job.library,
        job.recorded_words(),
        job.preset.timing.min_shot,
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
            1.2,
            Cassette(job.cassette_path),
            "replay",
            style=job.style_note(),
        )


def test_cassettes_hold_no_credentials() -> None:
    for c in SAMPLES.glob("*/plan.cassette.json"):
        text = c.read_text()
        assert "sk-ant" not in text and "x-api-key" not in text.lower() and "authorization" not in text.lower()
