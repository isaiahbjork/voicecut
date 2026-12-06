"""voicecut: script in, narrated and captioned video out.

voicecut make samples/hearthwood/script.md            voice, align, plan, then render if approved
voicecut plan samples/hearthwood/script.md --planner claude
voicecut approve samples/hearthwood/script.md --by "Your Name"
voicecut render samples/hearthwood/script.md --formats 9x16,16x9
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

import typer

from .config import FORMATS, PRESETS, load_preset
from .errors import VoicecutError
from .job import Job
from .qa import Report

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)

ScriptArg = Annotated[Path, typer.Argument(help="The script (markdown).", exists=True, dir_okay=False)]
VoiceOpt = Annotated[str | None, typer.Option(help="Override the script's voice, e.g. kokoro:am_michael or fish:<id>.")]
Formats = Annotated[str, typer.Option(help="Comma-separated: 9x16, 16x9.")]


def load_env(path: Path = Path(".env")) -> None:
    """KEY=value lines from .env, without overriding what is already set."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and k and not k.startswith("#") and k not in os.environ:
            os.environ[k] = v.strip().strip('"').strip("'")


def _formats(s: str) -> list[str]:
    out = [f.strip() for f in s.split(",") if f.strip()]
    for f in out:
        if f not in FORMATS:
            raise VoicecutError(f"unknown format {f!r}; use {', '.join(FORMATS)}")
    return out


def _print_report(r: Report) -> None:
    mark = {"pass": "ok  ", "fail": "FAIL", "warn": "warn"}
    typer.echo(f"\nQA {r.aspect}: {'passed' if r.ok else 'FAILED'}")
    for c in r.checks:
        at = f" @ {c.at:.2f}s" if c.at is not None else ""
        typer.echo(f"  {mark[c.status]}  {c.name:<10} {c.detail}{at}")


def _run(fn: Callable[[], None]) -> None:
    load_env()
    try:
        fn()
    except VoicecutError as e:
        typer.secho(f"voicecut: {e}", fg="red", err=True)
        raise typer.Exit(2) from None


@app.command()
def voice(script: ScriptArg, voice: VoiceOpt = None) -> None:
    """Voice every beat (cached) and time every word."""

    def go() -> None:
        job = Job(script, voice)
        for beat, a, ws in zip(job.script.beats, job.voiced(), job.words(), strict=True):
            typer.echo(
                f"  {beat.index + 1:>2}  {a.duration:5.2f}s  {a.loudness:6.1f} LUFS  "
                f"{sum(w.heard for w in ws)}/{len(ws)} heard  {beat.title}"
            )

    _run(go)


@app.command()
def plan(
    script: ScriptArg,
    planner: Annotated[str, typer.Option(help="auto, claude, replay or rules.")] = "auto",
    max_usd: Annotated[float, typer.Option(help="Spend cap for a live Claude plan.")] = 1.0,
    voice: VoiceOpt = None,
) -> None:
    """Plan the b-roll, emphasis and cuts, and write storyboard.html for approval."""

    def go() -> None:
        if planner not in ("auto", "claude", "replay", "rules"):
            raise VoicecutError("--planner must be auto, claude, replay or rules")
        job = Job(script, voice)
        job.plan(planner if planner != "auto" else "auto", max_usd)  # type: ignore[arg-type]
        typer.echo(f"storyboard: {job.dir / 'storyboard.html'}")
        typer.echo(f'approve it: voicecut approve {script} --by "Your Name"')

    _run(go)


@app.command()
def approve(script: ScriptArg, by: Annotated[str, typer.Option(help="Who approved the storyboard.")]) -> None:
    """Record that a person approved the current plan. A later change to the plan needs a new approval."""

    def go() -> None:
        rec = Job(script).approve(by)
        typer.echo(f"approved plan {rec['plan_sha256'][:12]} as {by}")

    _run(go)


def _render(job: Job, formats: list[str], crf: int, check_only: bool) -> None:
    reports = job.render(formats, crf, skip_video=check_only)
    for r in reports.values():
        _print_report(r)
    if not all(r.ok for r in reports.values()):
        typer.secho("\nQA failed: nothing was published. Fix the reasons above and render again.", fg="red", err=True)
        raise typer.Exit(1)
    if not check_only:
        for a in reports:
            typer.echo(f"  {job.out / f'{job.dir.name}-{a}.mp4'}")


@app.command()
def render(
    script: ScriptArg,
    formats: Formats = "9x16,16x9",
    crf: int = 20,
    voice: VoiceOpt = None,
    check_only: Annotated[bool, typer.Option(help="Run QA on the edit and the mix, skip the video.")] = False,
) -> None:
    """Mix, run QA, render with Remotion, and check the finished files. Exits 1 if QA fails."""
    _run(lambda: _render(Job(script, voice), _formats(formats), crf, check_only))


@app.command()
def make(
    script: ScriptArg,
    formats: Formats = "9x16,16x9",
    planner: Annotated[str, typer.Option(help="auto, claude, replay or rules.")] = "auto",
    voice: VoiceOpt = None,
) -> None:
    """Everything: voice, align, plan, then render if the plan is approved."""

    def go() -> None:
        job = Job(script, voice)
        p = job.plan(planner)  # type: ignore[arg-type]
        a = job.approval()
        if not a or a["plan_sha256"] != p.sha256():
            typer.echo(
                f'\nreview {job.dir / "storyboard.html"}\nthen: voicecut approve {script} --by "Your Name" '
                f"&& voicecut render {script}"
            )
            return
        _render(job, _formats(formats), 20, False)

    _run(go)


@app.command()
def presets() -> None:
    """List the built-in presets."""
    for p in sorted(PRESETS.glob("*.toml")):
        pr = load_preset(p.stem)
        typer.echo(f"{pr.name:<8} {pr.description}")


def main() -> None:
    sys.exit(app())
