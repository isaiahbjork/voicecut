"""Seeded faults: each one must fail QA with the right check, and the clean edit must pass every check."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from voicecut import audio, qa
from voicecut.config import FORMATS, AudioCfg, Box
from voicecut.job import Job
from voicecut.library import ClipInfo, Library, load_library
from voicecut.mixdown import Mix, build_mix
from voicecut.timeline import ShotT, Timeline, build, lay_out_time


def setup(project: Path, aspect: str = "9x16") -> tuple[Job, Timeline, Mix]:
    job = Job(project)
    plan = job.plan("rules")
    timing = lay_out_time(job.script, job.preset, job.durations(), job.words())
    tl, _ = build(job.script, job.preset, FORMATS[aspect], plan, job.library, job.durations(), job.words())
    out = project.parent / "out"
    out.mkdir(exist_ok=True)
    mix = build_mix(out, job.voiced(), timing.beat_start, timing.total, timing.words, job.preset.audio)
    return job, tl, mix


def run(job: Job, tl: Timeline, mix: Mix) -> qa.Report:
    timing = lay_out_time(job.script, job.preset, job.durations(), job.words())
    r = qa.Report(tl.aspect)
    qa.check_edit(tl, job.preset, r)
    qa.check_sound(mix, job.preset, timing.words[0].start, timing.words[-1].end, r)
    return r


def failed(r: qa.Report) -> set[str]:
    return {c.name for c in r.failures}


@pytest.mark.parametrize("aspect", ["9x16", "16x9"])
def test_clean_edit_passes(project: Path, aspect: str) -> None:
    job, tl, mix = setup(project, aspect)
    r = run(job, tl, mix)
    assert r.ok, [c.detail for c in r.failures]
    assert {c.name for c in r.checks} >= {"captions", "titles", "resolution", "footage", "loudness", "silence", "bed"}
    assert abs(r.measured["lufs"] - -14.0) <= 0.5
    assert abs(r.measured["bed_under_voice_db"] - 16.0) <= 2.5


def test_caption_outside_the_safe_zone(project: Path) -> None:
    job, tl, mix = setup(project)
    c = tl.captions[2]
    c.box = Box(x=c.box.x, y=1700, w=c.box.w, h=c.box.h)  # down into the platform's caption area
    assert failed(run(job, tl, mix)) == {"captions"}


def test_captions_overlapping_in_time(project: Path) -> None:
    job, tl, mix = setup(project)
    tl.captions[3].start = tl.captions[2].start + 2
    assert failed(run(job, tl, mix)) == {"captions"}


def test_caption_on_top_of_a_lower_third(project: Path) -> None:
    job, tl, mix = setup(project)
    lower = next(t for t in tl.texts if t.kind == "lower")
    c = next(c for c in tl.captions if c.start < lower.end)
    c.box = Box(x=lower.box.x, y=lower.box.y, w=c.box.w, h=c.box.h)
    assert failed(run(job, tl, mix)) == {"captions"}


def test_low_resolution_clip(project: Path, clips: Path) -> None:
    job, tl, mix = setup(project)
    s = tl.shots[0]
    tl.shots[0] = s.model_copy(update={"layout": "full", "media": Box(x=0, y=0, w=1080, h=1920), "source": (640, 360)})
    r = run(job, tl, mix)
    assert failed(r) == {"resolution"}
    assert "stretched 5.6" in r.failures[0].detail


def test_clip_runs_out_before_its_shot_ends(project: Path) -> None:
    job, tl, mix = setup(project)
    s = tl.shots[1]
    tl.shots[1] = s.model_copy(update={"clip_from": s.clip_duration - 0.5})  # half a second left, a longer shot
    r = run(job, tl, mix)
    assert failed(r) == {"footage"}
    assert "would freeze" in r.failures[0].detail


def test_dead_air_in_the_narration(project: Path) -> None:
    job, tl, mix = setup(project)
    x = audio.read_audio(mix.narration)
    t = int(2.0 * audio.SR)
    x = np.concatenate([x[:t], np.zeros(int(1.2 * audio.SR), np.float32), x[t:]])
    audio.write_wav(mix.narration, x)
    assert "silence" in failed(run(job, tl, mix))


def test_mix_too_quiet(project: Path) -> None:
    job, tl, mix = setup(project)
    quiet = mix.mix.with_name("quiet.wav")
    audio.write_wav(quiet, audio.gain_db(audio.read_audio(mix.mix, channels=2), -6.0))
    assert failed(run(job, tl, replace(mix, mix=quiet))) == {"loudness"}


def test_bed_too_loud_under_the_voice(project: Path) -> None:
    job, tl, _ = setup(project)
    timing = lay_out_time(job.script, job.preset, job.durations(), job.words())
    hot = project.parent / "hot"
    hot.mkdir()
    cfg = AudioCfg(**(job.preset.audio.model_dump() | {"duck_db": 5.0}))
    mix = build_mix(hot, job.voiced(), timing.beat_start, timing.total, timing.words, cfg)
    assert failed(run(job, tl, mix)) == {"bed"}
    shutil.rmtree(hot)


def test_shots_cover_the_video_and_cut_ahead_of_their_word(project: Path) -> None:
    job, tl, _ = setup(project, "16x9")
    assert tl.shots[0].start == 0
    for a, b in zip(tl.shots, tl.shots[1:], strict=False):
        assert a.end == b.start
    assert tl.shots[-1].end >= tl.end.start
    assert all(isinstance(s, ShotT) and s.upscale() < 1.5 for s in tl.shots)


def test_library_measures_clips_itself(project: Path) -> None:
    lib: Library = load_library(project.parent / "library.yaml")
    phone = lib.get("phone")
    assert (phone.width, phone.height, phone.kind) == (780, 1688, "mobile")
    assert isinstance(phone.info, ClipInfo) and 7.9 < phone.duration < 8.1
