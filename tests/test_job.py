import json
from pathlib import Path

from voicecut.job import Job


def test_a_cached_run_keeps_the_timings_of_the_run_that_did_the_work(project: Path) -> None:
    first = Job(project)
    first.words()
    cold = json.loads((first.out / "run.json").read_text())
    assert cold["voice_fresh"] == len(first.script.beats)

    again = Job(project)  # same script: every beat and its word timings come from the cache
    again.words()
    after = json.loads((again.out / "run.json").read_text())
    assert after["voice_s"] == cold["voice_s"]
    assert after["align_s"] == cold["align_s"]
    assert after["voice_fresh"] == cold["voice_fresh"]
