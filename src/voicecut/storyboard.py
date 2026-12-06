"""The storyboard: one self-contained HTML page a person reads before anything is rendered.

For every beat it shows the narration with its cuts and emphasis, a frame from each chosen clip at the
planned start, why the planner picked it, and anything code corrected afterwards. Approving it (the CLI
`approve` command) records the plan's hash, so a changed plan has to be approved again.
"""

from __future__ import annotations

import base64
import html
import subprocess
from pathlib import Path

from .align import Word
from .library import Library
from .plan import Pacing, Plan, screen_spans
from .script import Script, norm_word


def frame_jpeg(path: Path, at: float, width: int = 360) -> str:
    """A frame of a clip as a data URI (small JPEG)."""
    p = subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            f"{at:.2f}",
            "-i",
            str(path),
            "-frames:v",
            "1",
            "-vf",
            f"scale={width}:-2",
            "-q:v",
            "5",
            "-f",
            "image2",
            "-c:v",
            "mjpeg",
            "-",
        ],
        capture_output=True,
        check=False,
    )
    return "data:image/jpeg;base64," + base64.b64encode(p.stdout).decode() if p.returncode == 0 and p.stdout else ""


def write_storyboard(
    path: Path,
    script: Script,
    plan: Plan,
    lib: Library,
    words: list[list[Word]],
    durations: list[float],
    voice: str,
    cost_usd: float | None,
    approval: str | None,
    sent_back: list[str] | None = None,
    script_ref: str = "script.md",
    pace: Pacing | None = None,
    still_open: list[str] | None = None,
) -> Path:
    """`pace` gives each shot's real time on screen (the timeline's); `still_open` is what the checks still find
    in the final plan, after code's corrections, for the person approving to decide on."""
    e = html.escape
    planner = (
        "Claude (" + (plan.model or "") + ")"
        if plan.planner == "claude"
        else "rules (deterministic stand-in, not a model)"
    )
    cost = f" · planning cost ${cost_usd:.3f}" if cost_usd is not None else ""
    status = (
        f'<span class="ok">Approved by {e(approval)}</span>'
        if approval
        else '<span class="wait">Waiting for approval</span>'
    )
    rows = []
    held = [sp.end - sp.start for sp in screen_spans(plan.beats, words, pace)] if pace else None
    n = 0
    for bp, beat, ws, dur in zip(plan.beats, script.beats, words, durations, strict=True):
        emph = {norm_word(x) for x in bp.emphasis}
        cut_at = {s.at_word: i for i, s in enumerate(bp.shots)}
        spans = []
        for i, w in enumerate(ws):
            mark = f'<b class="cut">{cut_at[i] + 1}</b>' if i in cut_at else ""
            cls = ' class="em"' if norm_word(w.text) in emph else ""
            spans.append(f"{mark}<span{cls}>{e(w.text)}</span>")
        shots = []
        for i, s in enumerate(bp.shots):
            c = lib.get(s.clip)
            t0 = ws[s.at_word].start
            t1 = ws[bp.shots[i + 1].at_word].start if i + 1 < len(bp.shots) else ws[-1].end
            on_screen = held[n] if held else t1 - t0
            n += 1
            img = frame_jpeg(c.path, min(c.duration - 0.05, s.clip_from + 0.4))
            shots.append(
                f'<figure><img src="{img}" alt="{e(s.clip)} at {s.clip_from:.1f}s"><figcaption>'
                f'<span class="n">{i + 1}</span><code>{e(s.clip)}</code> from {s.clip_from:.1f}s · {on_screen:.1f}s on screen'
                f"<br><span class='why'>{e(s.why)}</span></figcaption></figure>"
            )
        extras = []
        if beat.on_screen:
            extras.append(f"<li>On screen: {e(beat.on_screen.replace('*', ''))}</li>")
        if beat.lower:
            extras.append(f"<li>Lower third: {e(beat.lower)}</li>")
        extras.append(f"<li>Search terms: {e(', '.join(bp.search))}</li>")
        rows.append(f"""
<section class="beat">
  <header><span class="idx">{beat.index + 1:02d}</span><h2>{e(beat.title)}</h2><span class="dur">{dur:.1f}s</span></header>
  <p class="vo">{" ".join(spans)}</p>
  <div class="shots">{"".join(shots)}</div>
  <ul class="meta">{"".join(extras)}</ul>
</section>""")
    fixes = "".join(f"<li>{e(f)}</li>" for f in plan.fixes) or "<li>Nothing.</li>"
    if still_open:
        verdict = (
            "<h2>Still open</h2><p class='note'>Code could not correct these. Decide before approving:</p><ul>"
            + "".join(f"<li>{e(x)}</li>" for x in still_open)
            + "</ul>"
        )
    else:
        verdict = "<p class='note'>The final plan passes every check.</p>"
    review = ""
    if sent_back:
        review = (
            f"<section class='fixes'><h2>Sent back to the planner</h2><p class='note'>Code checked the first plan "
            f"against the library and the voice's timings and found {len(sent_back)} problem"
            f"{'s' if len(sent_back) != 1 else ''}. They went back to Claude once, and this is the corrected plan.</p>"
            f"<ul>{''.join(f'<li>{e(x)}</li>' for x in sent_back)}</ul></section>"
        )
    total = sum(durations)
    path.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storyboard · {e(script.title.replace("*", ""))}</title>
<style>
:root{{--bg:#111;--panel:#161616;--line:#262626;--text:#ededed;--muted:#9a9a9a;--accent:#ec5c13}}
@media (prefers-color-scheme: light){{:root{{--bg:#f6f5f2;--panel:#fff;--line:#e4e2dc;--text:#151515;--muted:#6b6b6b}}}}
*{{box-sizing:border-box}}body{{margin:0;background:var(--bg);color:var(--text);font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}}
main{{max-width:1080px;margin:0 auto;padding:40px 20px 80px}}
.top{{display:flex;flex-wrap:wrap;gap:8px 24px;align-items:baseline;border-bottom:1px solid var(--line);padding-bottom:20px;margin-bottom:8px}}
h1{{font-size:28px;letter-spacing:-.02em;margin:0;flex:1 1 100%}}
.facts{{color:var(--muted);font:13px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace}}
.ok{{color:#4ade80}}.wait{{color:var(--accent)}}
.beat{{border-bottom:1px solid var(--line);padding:26px 0}}
.beat header{{display:flex;align-items:baseline;gap:14px}}
.idx{{font:12px ui-monospace,monospace;color:var(--muted)}}h2{{font-size:19px;margin:0;flex:1}}.dur{{font:12px ui-monospace,monospace;color:var(--muted)}}
.vo{{font-size:17px;max-width:70ch}}.vo .em{{color:var(--accent);font-weight:600}}
.cut{{display:inline-block;font:600 11px ui-monospace,monospace;color:#111;background:var(--accent);border-radius:4px;padding:0 5px;margin-right:4px;vertical-align:2px}}
.shots{{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;margin:14px 0}}
figure{{margin:0;background:var(--panel);border:1px solid var(--line);border-radius:10px;overflow:hidden}}
figure img{{display:block;width:100%;height:150px;object-fit:cover;background:#000}}
figcaption{{padding:10px 12px;font-size:13px;color:var(--muted)}}figcaption code{{color:var(--text)}}
.n{{font:600 11px ui-monospace,monospace;background:var(--accent);color:#111;border-radius:4px;padding:0 5px;margin-right:6px}}
.why{{color:var(--text)}}.meta{{margin:0;padding-left:18px;color:var(--muted);font-size:13px}}
.fixes{{margin-top:30px}}.fixes h2{{margin-bottom:6px}}.fixes li{{color:var(--muted)}}.note{{color:var(--muted);max-width:70ch}}
.approve{{margin-top:28px;padding:16px;border:1px solid var(--line);border-radius:10px;font:13px ui-monospace,monospace}}
</style></head><body><main>
<div class="top"><h1>{e(script.title.replace("*", ""))}</h1>
<div class="facts">{len(script.beats)} beats · {script.word_count} words · {total:.1f}s of narration · voice {e(voice)} · preset {e(script.preset)}</div>
<div class="facts">plan by {e(planner)}{cost} · plan {plan.sha256()[:12]}</div>
<div class="facts">{status}</div></div>
{"".join(rows)}
{review}
<section class="fixes"><h2>Corrected by code after planning</h2><ul>{fixes}</ul>{verdict}</section>
<div class="approve">Approve this plan: voicecut approve {e(script_ref)} --by "Your Name"</div>
</main></body></html>
""")
    return path
