"""The QA pass. It fails a render, with a reason, before a person ever sees it.

Checks on the edit (before rendering): caption pages that overlap in time, caption or title boxes outside
the safe zone or on top of each other, lines wider than their box, and clips stretched past
`max_upscale`. Checks on the sound: integrated loudness and true peak of the mix, any silence longer than
`max_silence` inside the narration, and how far the bed sits under the voice. After rendering, the
finished file is measured again: its frames, size, audio and loudness.
"""

from __future__ import annotations

import json
import statistics
import subprocess
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from . import audio
from .config import Preset
from .mixdown import Mix
from .timeline import Timeline

Status = Literal["pass", "fail", "warn"]


@dataclass
class Check:
    name: str
    status: Status
    detail: str
    at: float | None = None  # seconds into the video, when the problem has a place


@dataclass
class Report:
    aspect: str
    checks: list[Check] = field(default_factory=list)
    measured: dict[str, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return all(c.status != "fail" for c in self.checks)

    @property
    def failures(self) -> list[Check]:
        return [c for c in self.checks if c.status == "fail"]

    def add(self, name: str, status: Status, detail: str, at: float | None = None) -> None:
        self.checks.append(Check(name, status, detail, None if at is None else round(at, 2)))

    def save(self, path: Path) -> None:
        path.write_text(
            json.dumps(
                {
                    "aspect": self.aspect,
                    "ok": self.ok,
                    "measured": self.measured,
                    "checks": [asdict(c) for c in self.checks],
                },
                indent=1,
            )
            + "\n"
        )


def sec(frame: int, fps: int = 30) -> float:
    return frame / fps


def check_edit(tl: Timeline, preset: Preset, report: Report) -> None:
    safe = tl.safe
    before = len(report.checks)
    for i, c in enumerate(tl.captions):
        if i and c.start < tl.captions[i - 1].end:
            report.add(
                "captions",
                "fail",
                f"caption {i + 1} starts before caption {i} has cleared "
                f"({sec(c.start):.2f}s < {sec(tl.captions[i - 1].end):.2f}s)",
                sec(c.start),
            )
        if not c.box.inside(safe):
            report.add(
                "captions",
                "fail",
                f"caption {i + 1} box {_box(c.box)} is outside the safe zone {_box(safe)}",
                sec(c.start),
            )
        for ln in c.lines:
            for w in ln.words:
                if w.x < -0.5 or w.x + w.w > c.box.w + 0.5:
                    report.add("captions", "fail", f"caption {i + 1}: {w.text!r} runs past its box", sec(c.start))
        for t in tl.texts:
            if t.start < c.end and c.start < t.end and t.box.overlaps(c.box):
                report.add(
                    "captions",
                    "fail",
                    f"caption {i + 1} overlaps the {t.kind} {t.lines[0]!r}",
                    sec(max(c.start, t.start)),
                )
    if len(report.checks) == before:
        report.add(
            "captions", "pass", f"{len(tl.captions)} caption pages: in the safe zone, no overlaps in time or space"
        )
    for t in tl.texts:
        if not t.box.inside(safe) and t.kind != "label":
            report.add(
                "titles", "fail", f"{t.kind} {t.lines[0]!r} box {_box(t.box)} is outside the safe zone", sec(t.start)
            )
    if all(c.name != "titles" for c in report.checks):
        report.add(
            "titles",
            "pass",
            f"{sum(t.kind != 'label' for t in tl.texts)} lower thirds and headlines inside the safe zone",
        )

    worst = 0.0
    for s in tl.shots:
        up = s.upscale()
        worst = max(worst, up)
        if up > preset.qa.max_upscale:
            report.add(
                "resolution",
                "fail",
                f"{s.clip} ({s.source[0]}x{s.source[1]}) is stretched {up:.2f}x in the "
                f"{s.layout} layout; the limit is {preset.qa.max_upscale}x",
                sec(s.start),
            )
    report.measured["max_upscale"] = round(worst, 3)
    if all(c.name != "resolution" for c in report.checks):
        report.add(
            "resolution", "pass", f"{len(tl.shots)} shots, worst stretch {worst:.2f}x (limit {preset.qa.max_upscale}x)"
        )

    spare = float("inf")
    for s in tl.shots:
        left = s.clip_duration - s.clip_from - sec(s.end - s.start)  # footage left when the shot ends
        spare = min(spare, left)
        if left < -0.001:
            report.add(
                "footage",
                "fail",
                f"{s.clip} runs out {-left:.2f}s before its shot ends and would freeze "
                f"({s.clip_duration:.1f}s clip, shown from {s.clip_from:.1f}s for {sec(s.end - s.start):.1f}s)",
                sec(s.end) + left,
            )
    report.measured["min_footage_left"] = round(spare, 3)
    if all(c.name != "footage" for c in report.checks):
        report.add("footage", "pass", f"every shot has footage to its last frame (closest: {spare:.2f}s to spare)")


def check_sound(
    mix: Mix,
    preset: Preset,
    first_word: float,
    last_word: float,
    report: Report,
    exempt: list[tuple[float, float]] | None = None,
) -> None:
    """`exempt`: gaps the script asked for with a `pause:` direction."""
    q = preset.qa
    loud = audio.measure(mix.mix)
    report.measured |= {"lufs": round(loud.integrated, 2), "true_peak": round(loud.true_peak, 2)}
    target = preset.audio.lufs
    if abs(loud.integrated - target) > q.lufs_tolerance:
        report.add("loudness", "fail", f"mix is {loud.integrated:.1f} LUFS; target {target} ± {q.lufs_tolerance}")
    elif loud.true_peak > q.max_true_peak + 0.05:
        report.add("loudness", "fail", f"true peak {loud.true_peak:.1f} dBTP is over {q.max_true_peak} dBTP")
    else:
        report.add("loudness", "pass", f"{loud.integrated:.1f} LUFS integrated, true peak {loud.true_peak:.1f} dBTP")

    gaps = [
        (a, b)
        for a, b in audio.silences(mix.narration, q.max_silence, q.silence_floor_db)
        if a >= first_word - 0.01 and b <= last_word + 0.01 and not any(x <= a and b <= y for x, y in exempt or [])
    ]
    for a, b in gaps:
        report.add("silence", "fail", f"{b - a:.2f}s of silence in the narration (limit {q.max_silence}s)", a)
    longest = max((b - a for a, b in gaps), default=0.0)
    report.measured["longest_silence"] = round(longest, 2)
    if not gaps:
        report.add("silence", "pass", f"no silence over {q.max_silence}s between the first and last word")

    if mix.bed is not None:
        vo = dict(audio.momentary(mix.narration))
        bed = dict(audio.momentary(mix.bed))
        diffs = [vo[t] - bed[t] for t in vo if t in bed and vo[t] > -40 and _in(t - 0.2, mix.speech)]
        if diffs:
            under = statistics.median(diffs)
            report.measured["bed_under_voice_db"] = round(under, 2)
            want = preset.audio.duck_db
            status: Status = "pass" if abs(under - want) <= q.duck_tolerance_db else "fail"
            report.add("bed", status, f"bed sits {under:.1f} dB under the voice while it speaks (target {want} dB)")


def check_alignment(heard: float, preset: Preset, report: Report) -> None:
    report.measured["words_heard"] = round(heard, 3)
    status: Status = "pass" if heard >= preset.qa.min_heard else "warn"
    report.add(
        "voice",
        status,
        f"the aligner heard {heard:.0%} of the script's words exactly"
        + ("" if status == "pass" else "; listen for skipped or misread words"),
    )


def check_file(path: Path, tl: Timeline, preset: Preset, report: Report) -> None:
    """The finished MP4: shape, frame count, an audio track, and its loudness after encoding."""
    p = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-count_packets",
            "-show_entries",
            "stream=codec_type,width,height,nb_read_packets,r_frame_rate",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    streams = json.loads(p.stdout)["streams"]
    v = next((s for s in streams if s["codec_type"] == "video"), None)
    a = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not v or not a:
        report.add("file", "fail", "the render is missing its video or audio track")
        return
    frames = int(v.get("nb_read_packets", 0))
    if (v["width"], v["height"]) != (tl.width, tl.height) or abs(frames - tl.duration) > 1:
        report.add(
            "file",
            "fail",
            f"render is {v['width']}x{v['height']}, {frames} frames; expected "
            f"{tl.width}x{tl.height}, {tl.duration} frames",
        )
        return
    loud = audio.measure(path)
    report.measured["file_lufs"] = round(loud.integrated, 2)
    if abs(loud.integrated - preset.audio.lufs) > preset.qa.lufs_tolerance:
        report.add("file", "fail", f"encoded audio is {loud.integrated:.1f} LUFS")
        return
    report.add(
        "file", "pass", f"{tl.width}x{tl.height}, {frames} frames at {tl.fps} fps, AAC at {loud.integrated:.1f} LUFS"
    )


def _in(t: float, spans: list[tuple[float, float]]) -> bool:
    return any(a <= t <= b for a, b in spans)


def _box(b: object) -> str:
    x, y, w, h = (round(getattr(b, k)) for k in ("x", "y", "w", "h"))
    return f"[{x},{y} {w}x{h}]"
