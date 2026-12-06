import json
from pathlib import Path

import pytest

from voicecut.config import QaCfg
from voicecut.errors import ApprovalError
from voicecut.job import Job


def test_a_cached_run_keeps_the_timings_of_the_run_that_did_the_work(project: Path) -> None:
    first = Job(project)
    first.words()
    cold = json.loads((first.dir / "run.json").read_text())
    assert cold["voice_fresh"] == len(first.script.beats)

    again = Job(project)  # same script: every beat and its word timings come from the cache
    again.words()
    after = json.loads((again.dir / "run.json").read_text())
    assert after["voice_s"] == cold["voice_s"]
    assert after["align_s"] == cold["align_s"]
    assert after["voice_fresh"] == cold["voice_fresh"]


def test_render_refuses_a_plan_nobody_approved(project: Path) -> None:
    job = Job(project)
    job.plan("rules")
    with pytest.raises(ApprovalError, match="has not been approved"):
        job.render(["9x16"], skip_video=True)


def test_an_approval_covers_only_the_plan_it_names(project: Path) -> None:
    job = Job(project)
    job.plan("rules")
    job.approve("Test Person")
    assert job.approved_plan()
    plan = json.loads(job.plan_path.read_text())
    plan["beats"][0]["shots"][0]["clip_from"] += 1.0  # edited by hand after the approval
    job.plan_path.write_text(json.dumps(plan))
    with pytest.raises(ApprovalError, match="changed after it was approved"):
        Job(project).approved_plan()


def test_an_edited_script_has_no_plan_until_it_is_planned_again(project: Path) -> None:
    job = Job(project)
    job.plan("rules")
    job.approve("Test Person")
    project.write_text(project.read_text().replace("twelve kilos", "ten kilos"))
    with pytest.raises(ApprovalError, match="no plan for this version"):
        Job(project).approved_plan()


def test_a_render_that_fails_qa_leaves_no_deliverable(project: Path) -> None:
    job = Job(project)
    job.plan("rules")
    job.approve("Test Person")
    job.out.mkdir(exist_ok=True)
    stale = [job.out / f"{job.dir.name}-9x16.mp4", job.out / "captions-9x16.srt", job.out / "thumb-9x16.jpg"]
    for f in stale:  # what a previous, passing render left
        f.write_bytes(b"old")
    job.preset = job.preset.model_copy(update={"qa": QaCfg(max_upscale=0.1)})  # every clip now fails resolution
    reports = job.render(["9x16"])
    assert not reports["9x16"].ok
    assert not any(f.exists() for f in stale)
