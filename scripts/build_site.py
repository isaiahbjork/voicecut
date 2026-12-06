"""Builds the GitHub Pages site in site/ from the sample runs: web copies of the renders, the storyboards,
and every number read from the run's own files (qa-*.json, run.json, plan.cassette.json).

    uv run python scripts/build_site.py          (after rendering the samples)
"""

from __future__ import annotations

import html
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
SAMPLES = [("hearthwood", "Hearthwood Coffee", "studio"), ("dew-theory", "Dew Theory", "bold")]
URL = "https://isaiahbjork.github.io/voicecut/"
REPO = "https://github.com/isaiahbjork/voicecut"
e = html.escape


def web_copy(src: Path, dst: Path) -> None:
    """A smaller H.264 copy for the page (same frames and size; the QA'd file is the one in out/)."""
    if dst.exists() and dst.stat().st_mtime > src.stat().st_mtime:
        return
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-i",
            str(src),
            "-c:v",
            "libx264",
            "-preset",
            "slow",
            "-crf",
            "25",
            "-c:a",
            "copy",
            "-movflags",
            "+faststart",
            str(dst),
        ],
        check=True,
    )


def sample(name: str) -> dict:
    d = ROOT / "samples" / name
    qa = {a: json.loads((d / f"qa-{a}.json").read_text()) for a in ("9x16", "16x9")}
    run = json.loads((d / "run.json").read_text())
    cassette = json.loads((d / "plan.cassette.json").read_text())
    words = json.loads((d / "words.json").read_text())
    plan = json.loads((d / "plan.json").read_text())
    for a in ("9x16", "16x9"):
        web_copy(d / "out" / f"{name}-{a}.mp4", SITE / "media" / f"{name}-{a}.mp4")
        # page poster: a frame from the first shot (the frame-0 title card is the grid cover, in out/)
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-ss",
                "2.2",
                "-i",
                str(SITE / "media" / f"{name}-{a}.mp4"),
                "-frames:v",
                "1",
                "-q:v",
                "3",
                str(SITE / "media" / f"{name}-{a}.jpg"),
            ],
            check=True,
        )
    shutil.copy(d / "storyboard.html", SITE / "storyboards" / f"{name}.html")
    usage = [x["response"]["usage"] for x in cassette["exchanges"]]
    return {
        "qa": qa,
        "run": run,
        "cost": cassette["total_cost_usd"],
        "exchanges": len(cassette["exchanges"]),
        "tokens_in": sum(u["input_tokens"] for u in usage),
        "tokens_out": sum(u["output_tokens"] for u in usage),
        "words": sum(len(b["words"]) for b in words["beats"]),
        "voice": words["voice"],
        "shots": sum(len(b["shots"]) for b in plan["beats"]),
        "beats": len(plan["beats"]),
    }


def explainer_media() -> dict | None:
    """The explainer, made by voicecut about voicecut (16:9 only); None until it has been rendered."""
    d = ROOT / "samples" / "explainer"
    src = d / "out" / "explainer-16x9.mp4"
    if not src.exists():
        return None
    qa = json.loads((d / "qa-16x9.json").read_text())
    if not qa["ok"]:
        raise SystemExit("the explainer failed QA; it does not go on the site")
    web_copy(src, SITE / "media" / "explainer-16x9.mp4")
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", "0.1", "-i", str(src), "-frames:v", "1", "-q:v", "3"]
        + [str(SITE / "media" / "explainer-16x9.jpg")],
        check=True,
    )
    shutil.copy(d / "storyboard.html", SITE / "storyboards" / "explainer.html")
    run = json.loads((d / "run.json").read_text())
    return {
        "cost": json.loads((d / "plan.cassette.json").read_text())["total_cost_usd"],
        "seconds": run["render_video_seconds"],
    }


def measured(s: dict, key: str, aspect: str = "9x16") -> float:
    return s["qa"][aspect]["measured"][key]


def qa_rows(data: dict) -> str:
    rows = [
        (
            "Loudness",
            "Integrated LUFS of the mix (target −14 ± 1) and true peak (≤ −1 dBTP)",
            lambda s: f"{measured(s, 'lufs'):.1f} LUFS · {measured(s, 'true_peak'):.1f} dBTP",
        ),
        (
            "Silence",
            "Any stretch over 0.6 s quieter than −45 dB inside the narration",
            lambda s: (
                f"longest {measured(s, 'longest_silence'):.2f} s"
                if measured(s, "longest_silence")
                else "none over 0.6 s"
            ),
        ),
        (
            "Bed",
            "How far the music sits under the voice while it speaks (target 16 dB)",
            lambda s: f"{measured(s, 'bed_under_voice_db'):.1f} dB under",
        ),
        (
            "Captions",
            "Every page inside the safe zone, no two on screen at once, none over a title",
            lambda s: next(c["detail"].split(":")[0] for c in s["qa"]["9x16"]["checks"] if c["name"] == "captions"),
        ),
        (
            "Resolution",
            "How far any clip is stretched at its tightest push (limit 1.5×)",
            lambda s: f"worst {measured(s, 'max_upscale'):.2f}× (9:16)",
        ),
        (
            "Footage",
            "Every shot has clip left to its last frame, so nothing freezes",
            lambda s: f"{measured(s, 'min_footage_left'):.2f} s to spare",
        ),
        (
            "File",
            "Frame count, size and loudness of the finished MP4, after encoding",
            lambda s: f"{measured(s, 'file_lufs'):.1f} LUFS in the file",
        ),
    ]
    out = []
    for name, what, fn in rows:
        cells = "".join(f"<td>{e(fn(data[n]))}</td>" for n, _, _ in SAMPLES)
        out.append(f"<tr><th>{name}</th><td class='what'>{what}</td>{cells}</tr>")
    return "\n".join(out)


def run_rows(data: dict) -> str:
    rows = [
        ("Narration", lambda s: f"{s['words']} words, {s['beats']} beats"),
        ("Video length", lambda s: f"{s['run']['render_video_seconds']:.1f} s"),
        ("Voice (Kokoro, CPU, cold)", lambda s: f"{s['run']['voice_s']:.1f} s"),
        ("Word timing (faster-whisper)", lambda s: f"{s['run']['align_s']:.1f} s"),
        (
            "Plan (Claude Sonnet 5.5)",
            lambda s: f"${s['cost']:.3f} · {s['exchanges']} calls · {s['tokens_in']:,} in / {s['tokens_out']:,} out",
        ),
        ("Shots planned", lambda s: f"{s['shots']}"),
        ("Mix and loudness", lambda s: f"{s['run']['mix_s']:.1f} s"),
        ("Render, both formats (Remotion)", lambda s: f"{s['run']['render_s']:.0f} s"),
    ]
    return "\n".join(
        f"<tr><th>{k}</th>" + "".join(f"<td>{e(fn(data[n]))}</td>" for n, _, _ in SAMPLES) + "</tr>" for k, fn in rows
    )


def main() -> None:
    for sub in ("media", "storyboards", "fonts"):
        (SITE / sub).mkdir(parents=True, exist_ok=True)
    for f in (
        "BjorkGroteskDisplay-Semibold-v3.woff2",
        "BjorkGroteskDisplay-Italic-v3.woff2",
        "BjorkGroteskAlpha-Regular-v13.woff2",
        "BjorkGroteskAlpha-Medium-v13.woff2",
        "GeistMono-Variable.woff2",
        "LICENSE-BJORK-GROTESK.md",
    ):
        shutil.copy(ROOT / "src/voicecut/assets/fonts" / f, SITE / "fonts" / f)
    shutil.copy(ROOT / "src/voicecut/assets/signature.svg", SITE / "signature.svg")
    data = {n: sample(n) for n, _, _ in SAMPLES}
    failure = json.loads((ROOT / "docs" / "first-dew-render-qa.json").read_text())
    first_fail = next(c for c in failure["checks"] if c["status"] == "fail")
    explainer = explainer_media()

    def phone(n: str, title: str, preset: str) -> str:
        s = data[n]
        return f"""<figure class="phone"><video src="media/{n}-9x16.mp4" poster="media/{n}-9x16.jpg" controls playsinline preload="none"></video>
<figcaption><b>{e(title)}</b><span>{preset} preset · {s["run"]["render_video_seconds"]:.0f} s · plan ${s["cost"]:.3f} · QA passed</span>
<a href="storyboards/{n}.html">Storyboard</a></figcaption></figure>"""

    def wide(n: str, title: str, preset: str) -> str:
        return f"""<figure class="wide"><video src="media/{n}-16x9.mp4" poster="media/{n}-16x9.jpg" controls playsinline preload="none"></video>
<figcaption><b>{e(title)}</b><span>16:9 from the same script and plan</span></figcaption></figure>"""

    explainer_html = (
        f"""<section id="explainer"><p class="k">How it works, made with voicecut</p>
<h2>The explainer is <em>its own</em> output</h2>
<p>Its script, its b-roll (recordings of this repo's terminal, storyboard and site) and its plan went through the same pipeline: Kokoro voice, Claude plan for ${explainer["cost"]:.3f}, one approval, QA passed.</p>
<figure class="wide solo"><video src="media/explainer-16x9.mp4" poster="media/explainer-16x9.jpg" controls playsinline preload="none"></video>
<figcaption><b>How voicecut turns a script into a video</b><span>studio preset · {explainer["seconds"]:.0f} s · 16:9 · QA passed</span>
<a href="storyboards/explainer.html">Storyboard</a></figcaption></figure></section>"""
        if explainer
        else ""
    )
    page = TEMPLATE
    for k, v in {
        "{{phones}}": "".join(phone(*x) for x in SAMPLES),
        "{{wides}}": "".join(wide(*x) for x in SAMPLES),
        "{{explainer}}": explainer_html,
        "{{qa_rows}}": qa_rows(data),
        "{{run_rows}}": run_rows(data),
        "{{first_fail}}": e(first_fail["detail"]),
        "{{cost_total}}": f"${sum(d['cost'] for d in data.values()):.2f}",
        "{{url}}": URL,
        "{{repo}}": REPO,
    }.items():
        page = page.replace(k, v)
    (SITE / "index.html").write_text(page)
    (SITE / ".nojekyll").write_text("")
    print(f"site/index.html, {sum(f.stat().st_size for f in (SITE / 'media').iterdir()) / 1e6:.1f} MB of media")


TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>voicecut: script in, narrated and captioned video out</title>
<meta name="description" content="An open-source pipeline that turns a markdown script into narrated, word-captioned 9:16 and 16:9 videos: local voice, Claude-planned b-roll, a storyboard a person approves, Remotion render and a QA pass that fails bad renders.">
<meta property="og:type" content="website"><meta property="og:url" content="{{url}}">
<meta property="og:title" content="voicecut: script in, narrated and captioned video out">
<meta property="og:description" content="Local voice, word-timed captions, Claude-planned b-roll, a storyboard a person approves, Remotion render, and QA that fails bad renders.">
<meta property="og:image" content="{{url}}og.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="voicecut: script in, narrated and captioned video out">
<meta name="twitter:description" content="Local voice, word-timed captions, Claude-planned b-roll, a storyboard a person approves, Remotion render, and QA that fails bad renders.">
<meta name="twitter:image" content="{{url}}og.png"><link rel="icon" href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'><rect width='32' height='32' rx='7' fill='%23111'/><rect x='9' y='9' width='14' height='14' rx='3' fill='%23ec5c13'/></svg>">
<style>
@font-face{font-family:"Display";src:url(fonts/BjorkGroteskDisplay-Semibold-v3.woff2) format("woff2");font-weight:600;font-display:swap}
@font-face{font-family:"Display";src:url(fonts/BjorkGroteskDisplay-Italic-v3.woff2) format("woff2");font-weight:400;font-style:italic;font-display:swap}
@font-face{font-family:"Body";src:url(fonts/BjorkGroteskAlpha-Regular-v13.woff2) format("woff2");font-weight:400;font-display:swap}
@font-face{font-family:"Body";src:url(fonts/BjorkGroteskAlpha-Medium-v13.woff2) format("woff2");font-weight:500;font-display:swap}
@font-face{font-family:"Mono";src:url(fonts/GeistMono-Variable.woff2) format("woff2");font-weight:100 900;font-display:swap}
:root{--bg:#111;--panel:#151515;--line:#242424;--text:#ededed;--muted:#9b9b9b;--faint:#5c5c5c;--accent:#ec5c13;--ok:#4ade80}
*{box-sizing:border-box}html{background:var(--bg)}body{margin:0;background:var(--bg);color:var(--text);font:17px/1.6 Body,ui-sans-serif,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
a{color:inherit;text-decoration-color:var(--faint);text-underline-offset:3px}a:hover{text-decoration-color:var(--accent)}
.wrap{max-width:1120px;margin:0 auto;padding:0 24px}
nav{display:flex;justify-content:space-between;align-items:center;padding:22px 0;font:13px Mono,ui-monospace,monospace;letter-spacing:.06em}
nav .name{display:flex;align-items:center;gap:10px}nav .name i{width:10px;height:10px;border-radius:2px;background:var(--accent)}
nav .links{display:flex;gap:22px;color:var(--muted)}
header{padding:64px 0 40px}
@media (min-width:1000px){header{display:grid;grid-template-columns:minmax(0,1fr) 600px;gap:56px;align-items:center}header .phones{margin:0;grid-template-columns:1fr 1fr;gap:24px}}
.k{font:12px Mono,ui-monospace,monospace;letter-spacing:.16em;text-transform:uppercase;color:var(--muted);margin:0 0 18px;display:flex;align-items:center;gap:10px}
.k:before{content:"";width:9px;height:9px;border-radius:2px;background:var(--accent)}
h1{font:600 clamp(40px,6vw,76px)/1.0 Display,sans-serif;letter-spacing:-.035em;margin:0;max-width:15ch}
h1 em,h2 em{font-style:italic;font-weight:400;color:var(--accent)}
.lede{max-width:62ch;color:#cfcfcf;font-size:19px;margin:26px 0 0}
.cta{display:flex;flex-wrap:wrap;gap:12px 26px;margin-top:28px;font:14px Mono,ui-monospace,monospace}
.cta a{text-decoration:none;border-bottom:1px solid var(--faint);padding-bottom:3px}.cta a:hover{border-color:var(--accent)}
.phones{display:grid;grid-template-columns:repeat(2,minmax(0,330px));gap:40px;margin:56px 0 24px}
figure{margin:0}video{display:block;width:100%;background:#000;border:1px solid var(--line)}
.phone video{aspect-ratio:9/16;border-radius:26px}
.wide video{aspect-ratio:16/9;border-radius:12px}
figcaption{display:flex;flex-wrap:wrap;gap:4px 12px;align-items:baseline;margin-top:14px;font-size:15px}
figcaption span{color:var(--muted);font:12px Mono,ui-monospace,monospace;letter-spacing:.04em}
figcaption a{margin-left:auto;font:12px Mono,ui-monospace,monospace}
section{padding:64px 0;border-top:1px solid var(--line)}
h2{font:600 clamp(28px,4vw,44px)/1.08 Display,sans-serif;letter-spacing:-.03em;margin:0 0 18px;max-width:22ch}
section>p,.two p{max-width:66ch;color:#cfcfcf}
.wides{display:grid;grid-template-columns:1fr 1fr;gap:28px;margin-top:28px}.solo{max-width:960px}
ol.steps{list-style:none;counter-reset:s;padding:0;margin:32px 0 0;display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:0;border-top:1px solid var(--line)}
ol.steps li{counter-increment:s;padding:20px 22px 22px 0;border-bottom:1px solid var(--line)}
ol.steps li:before{content:counter(s,decimal-leading-zero);display:block;font:12px Mono,ui-monospace,monospace;color:var(--accent);margin-bottom:8px}
ol.steps b{display:block;font-weight:500;margin-bottom:4px}ol.steps span{color:var(--muted);font-size:15px}
table{width:100%;border-collapse:collapse;margin-top:26px;font-size:15px}
th,td{text-align:left;padding:12px 14px 12px 0;border-bottom:1px solid var(--line);vertical-align:top}
thead th{font:12px Mono,ui-monospace,monospace;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);font-weight:400}
tbody th{font-weight:500;white-space:nowrap}td.what{color:var(--muted)}tbody td:not(.what){font:13px Mono,ui-monospace,monospace;white-space:nowrap}
.scroll{overflow-x:auto}
.catch{margin-top:30px;padding:18px 20px;border:1px solid var(--line);border-left:3px solid var(--accent);border-radius:8px;background:var(--panel);max-width:80ch}
.catch code{font:13px Mono,ui-monospace,monospace;color:#ffb48a}
.faults{columns:2;column-gap:40px;padding-left:18px;color:#cfcfcf;margin-top:18px}.faults li{margin-bottom:6px;break-inside:avoid}
footer{border-top:1px solid var(--line);padding:56px 0 72px;display:flex;flex-wrap:wrap;gap:24px;align-items:center;justify-content:space-between}
footer img{height:44px;display:block}footer p{margin:10px 0 0;font:12px Mono,ui-monospace,monospace;letter-spacing:.18em;text-transform:uppercase;color:var(--muted)}
footer .links{display:flex;gap:22px;font:13px Mono,ui-monospace,monospace}
@media (max-width:760px){.phones{grid-template-columns:1fr 1fr;gap:16px}.wides{grid-template-columns:1fr}.faults{columns:1}header{padding:36px 0 24px}nav .links a.hide{display:none}}
@media (max-width:420px){.wrap{padding:0 16px}.phones{gap:12px}figcaption a{margin-left:0}}
</style></head><body>
<div class="wrap">
<nav><span class="name"><i></i>voicecut</span><span class="links"><a class="hide" href="#qa">QA</a><a class="hide" href="storyboards/hearthwood.html">Storyboard</a><a href="{{repo}}">GitHub</a></span></nav>
<header><div>
<p class="k">Open source · Python, Claude, Remotion</p>
<h1>Script in. Narrated, captioned video <em>out.</em></h1>
<p class="lede">voicecut voices a markdown script on your own machine, times every word, has Claude plan the b-roll and the cuts, waits for a person to approve the storyboard, renders 9:16 and 16:9 with Remotion, and fails any render that does not pass QA. These two shorts are its output, footage and all; nothing was edited by hand.</p>
<p class="cta"><a href="{{repo}}">Code on GitHub</a><a href="storyboards/hearthwood.html">Open a storyboard</a><a href="#qa">See the QA</a></p>
</div>
<div class="phones">{{phones}}</div>
</header>
{{explainer}}
<section><p class="k">One script, two formats</p><h2>The same plan, laid out <em>again</em> for 16:9</h2>
<p>Captions, titles and footage frames are laid out per format from the font's own measurements, so the 16:9 cut is not a crop of the vertical one. The b-roll is screen recordings of the two stores, which I built.</p>
<div class="wides">{{wides}}</div></section>
<section><p class="k">The pipeline</p><h2>How a script becomes a video</h2>
<ol class="steps">
<li><b>Script</b><span>Markdown beats with optional on-screen text, b-roll hints and lower thirds.</span></li>
<li><b>Voice</b><span>Kokoro-82M on the CPU, no key, or Fish Audio on your key. Cached per beat at −14 LUFS.</span></li>
<li><b>Word timing</b><span>faster-whisper hears each beat; its timings are laid onto the script's own spelling.</span></li>
<li><b>Plan</b><span>Claude picks clips, cut words, start points and emphasis. Code checks the plan and sends problems back once.</span></li>
<li><b>Storyboard</b><span>One HTML page with frames from every shot. A person approves it; the approval is tied to the plan's hash.</span></li>
<li><b>Render</b><span>Remotion paints the timeline Python laid out: 9:16 and 16:9, a frame-0 title card for the grid cover.</span></li>
<li><b>QA</b><span>Loudness, silence, the bed under the voice, caption safe zones and overlaps, stretched clips, the finished file.</span></li>
<li><b>Out</b><span>MP4 per format, SRT captions and a thumbnail. A render that fails QA ships nothing.</span></li>
</ol></section>
<section id="qa"><p class="k">QA</p><h2>Renders that fail a check never reach a person</h2>
<p>Every check is measured, not assumed: loudness by ffmpeg's EBU R128 meter, silence by its detector, caption boxes from the same layout the renderer paints. These are the numbers from the two renders above.</p>
<div class="scroll"><table><thead><tr><th>Check</th><th>What it measures</th><th>Hearthwood</th><th>Dew Theory</th></tr></thead><tbody>
{{qa_rows}}
</tbody></table></div>
<div class="catch">The first Dew Theory render failed QA, and nothing was published: <code>{{first_fail}}</code>. A phone recording 780 pixels wide, pushed in for motion, was too soft for a full-bleed 1080 frame. The bold preset's push-in came down from 6% (9% on alternate shots) to 4% and the render passed.</div>
<p style="margin-top:28px">The test suite also seeds eight faults into a clean edit, and QA must catch each one with the right check:</p>
<ul class="faults"><li>a caption pushed into the platform's caption area</li><li>two caption pages on screen at once</li><li>a caption on top of a lower third</li><li>a 640×360 clip stretched to fill a 9:16 frame</li><li>a clip that runs out before its shot ends</li><li>1.2 s of dead air in the narration</li><li>a mix 6 dB too quiet</li><li>a music bed only 5 dB under the voice</li></ul>
</section>
<section><p class="k">The run, measured</p><h2>What these two videos took</h2>
<p>On an Apple-silicon laptop. Voice and word timing are from a cold run, every beat voiced from scratch; render times are from the latest render, on a laptop busy with other work. Planning cost {{cost_total}} in total for the two recorded Claude plans.</p>
<div class="scroll"><table><thead><tr><th></th><th>Hearthwood</th><th>Dew Theory</th></tr></thead><tbody>
{{run_rows}}
</tbody></table></div></section>
<footer><div><img src="signature.svg" alt="Isaiah Bjorklund"><p>Built by Isaiah Bjorklund</p></div>
<div class="links"><a href="{{repo}}">GitHub</a><a href="storyboards/dew-theory.html">Dew Theory storyboard</a><a href="https://isaiahbjork.com">isaiahbjork.com</a></div></footer>
</div></body></html>
"""

if __name__ == "__main__":
    main()
