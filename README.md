# voicecut

Script in, narrated and captioned video out. A Python CLI that voices a markdown script on your machine, times every word, has Claude plan the b-roll and the cuts, waits for a person to approve the storyboard, renders 9:16 and 16:9 with Remotion, and fails any render that does not pass QA.

<p align="center"><img src="docs/flow.gif" width="900" alt="The Hearthwood sample: the markdown script, the storyboard with a frame from every planned shot, the 9:16 and 16:9 renders playing side by side with word-by-word captions, and the QA report: every check passed, -14.0 LUFS, bed 16.7 dB under the voice."></p>

**[Watch the two sample shorts and the explainer](https://isaiahbjork.github.io/voicecut/)** (both formats, with their storyboards and QA) · [Hearthwood storyboard](https://isaiahbjork.github.io/voicecut/storyboards/hearthwood.html) · [Dew Theory storyboard](https://isaiahbjork.github.io/voicecut/storyboards/dew-theory.html)

- **Local voice by default.** Kokoro-82M runs on the CPU with no key and no account. Fish Audio works on your own key. Audio is cached per beat, so editing one line re-voices one beat.
- **Captions timed to the word.** faster-whisper hears each beat, and its timings are laid onto the script's own words, so captions say "Hearthwood" and "$124" even when the recogniser hears "Harthwood" and "one hundred twenty-four dollars".
- **Claude plans, code checks, a person approves.** Claude picks the clip for every shot, the word each cut lands on, where in the clip to start and which words to highlight. Code checks that plan against the clips and the real timings and sends any problem back once. The storyboard shows every shot; nothing renders until someone approves that exact plan.
- **QA fails the render, with the reason.** Loudness, true peak, dead air, how far the music sits under the voice, captions outside the safe zone or on top of each other, and clips stretched past their resolution. A render that fails ships nothing.

The two samples are 35 to 40 second shorts about two Shopify stores I built, cut from screen recordings of those stores. Both were planned by Claude Sonnet 5.5, for $0.09 in total, rendered by this repo, and passed QA. The first render of one of them did not; [that story is below](#a-real-failure).

The [58-second explainer](https://isaiahbjork.github.io/voicecut/#explainer) is voicecut's own output too: its script is [`samples/explainer/script.md`](samples/explainer/script.md), its b-roll is recordings of this repo's terminal, storyboards and site, and Claude planned it for $0.076.

## Quickstart

Python 3.12, ffmpeg, Node 20+. No API key needed.

```sh
git clone https://github.com/isaiahbjork/voicecut && cd voicecut
uv sync && npm ci --prefix render
uv run voicecut make samples/hearthwood/script.md     # voices it, keeps the approved plan, renders, runs QA
```

The first run downloads the Kokoro model (350 MB) and Whisper base.en (141 MB) to `~/.cache/voicecut`. The renders, SRT captions and thumbnails land in `samples/hearthwood/out/`.

For your own video: write a script (below), point it at a folder of clips with a `library.yaml`, then

```sh
uv run voicecut plan my-video/script.md               # Claude with ANTHROPIC_API_KEY in .env; without a key: --planner rules
open my-video/storyboard.html                         # read it
uv run voicecut approve my-video/script.md --by "Your Name"
uv run voicecut render my-video/script.md             # exits 1, with reasons, if QA fails
```

## The script

```markdown
---
title: A coffee store that feels like the *roastery*
preset: studio                 # or bold
voice: kokoro:am_michael       # or fish:<voice id>, or kokoro:af_heart@1.1 for speed
library: library.yaml
---

## Roast day
Hearthwood roasts twelve kilos at a time, so the home page starts at the drum.
> broll: roaster, bag rising, roast date
> lower: Hearthwood Coffee | Custom Shopify theme

## Labels
Every coffee gets a code, a colour, and the skyline of the place it grows.
> text: Every mark on the bag *means* something
```

Each `##` heading starts a beat. Plain lines are narration; `> text:` is an on-screen headline, `> broll:` gives the planner hints, `> lower:` is a lower third, `> pause: 0.8` adds silence after the beat. The library is a YAML list of clips, each with a sentence about what it shows and, optionally, timed moments (`{at: 3.0, note: the roast-date stamp lands}`); width, height and duration are read from the file. The Hearthwood [`library.yaml`](samples/hearthwood/library.yaml) is a full example.

## How it works

```mermaid
flowchart LR
  S["script.md"] --> V["voice<br/>Kokoro on the CPU, or Fish"]
  V --> A["word timing<br/>faster-whisper"]
  A --> P["plan<br/>claude-sonnet-5-5"]
  L["library.yaml<br/>your clips"] --> P
  P --> C{"checks<br/>clips, timings, rules"}
  C -->|"problems, once"| P
  C --> B["storyboard.html"]
  B --> H(["a person approves<br/>the plan's hash"])
  H --> T["timeline<br/>every box and frame, in Python"]
  V --> M["mix<br/>bed ducked 16 dB, -14 LUFS"]
  T --> Q{"QA"}
  M --> Q
  Q -->|pass| R["Remotion<br/>9:16 + 16:9"]
  R --> Q2{"QA on the file"}
  Q2 --> O["MP4, SRT, thumbnail"]
  Q -->|fail| X["nothing ships"]
  Q2 -->|fail| X
```

`src/voicecut/` is about 3,500 lines of Python; `render/` is about 550 lines of TypeScript that paints whatever the timeline says.

| File | What it does |
|---|---|
| [`script.py`](src/voicecut/script.py) | Parses the markdown script into beats, with errors that say which line is wrong. |
| [`voice/`](src/voicecut/voice) | `kokoro.py` (local), `fish.py` (your key), `testvoice.py` (tone bursts for tests, not speech), and `cache.py`: synthesise each beat, trim it, close pauses over 0.45 s, normalise to -14 LUFS, cache by content hash. |
| [`align.py`](src/voicecut/align.py) | faster-whisper word timestamps, laid onto the script's words with a diff. Reports how many words it heard exactly. |
| [`plan.py`](src/voicecut/plan.py) | The Claude planner (structured output), the checks, the one repair round, the cassette for replays, and the rules-based stand-in. |
| [`storyboard.py`](src/voicecut/storyboard.py) | One self-contained HTML page: every beat, every cut, a frame from every shot, what was sent back and what code corrected. |
| [`captions.py`](src/voicecut/captions.py) | Breaks narration into caption pages and lines, measured from the font file. |
| [`timeline.py`](src/voicecut/timeline.py) | The whole edit as data: shots with their boxes and source sizes, caption words with x positions, titles, frames. |
| [`mixdown.py`](src/voicecut/mixdown.py), [`audio.py`](src/voicecut/audio.py) | Lays the beats on the timeline, ducks the music bed under the voice, masters to -14 LUFS / -1 dBTP; every meter is ffmpeg's. |
| [`qa.py`](src/voicecut/qa.py) | The checks, before rendering and on the finished file. |
| [`render.py`](src/voicecut/render.py), [`render/`](render) | One Remotion bundle per run (a public folder of symlinks, deleted after), silent video per format, audio muxed by ffmpeg. |
| [`presets/`](src/voicecut/presets) | `studio` (footage framed in a browser or a phone, sentence captions on a plate) and `bold` (full-bleed, three-word uppercase captions with the spoken word lit). TOML, validated with pydantic. |

## Why it's built this way

**Layout happens once, in Python.** Caption lines are broken and every word's x position is computed from the font file's own advance widths; the renderer places each word at that position with kerning and ligatures off, so the browser draws the width Python measured. Shots carry their on-screen box and their source size. That is what lets QA check the real caption boxes against the safe zone and each other, and the real stretch of every clip, before a frame is rendered. Remotion decides nothing.

**Claude plans in words, not seconds.** A cut is "start this shot on word 15 of beat 0", and the start point inside the clip is in clip seconds. Claude sees each word's spoken time and each clip's timed moments, so it can put the roast-date stamp on screen while the narration says "roast date". Because cuts are word indexes, an approved plan survives re-voicing; if the new timing would break a rule, the render stops and says which.

**Code checks what code can check.** Every plan is checked against the library and the voice's timings: clips that exist, shots of at least 1.2 s, a start point that leaves enough clip for the shot, no seconds of footage shown twice, emphasis words that are really in the beat. Problems go back to Claude once, as a list. In all three recorded plans Claude's first attempt broke five or six of these rules and its second passed; each storyboard lists what was sent back. Anything still wrong after that is corrected by code and listed separately.

**Approval is a hash, not a flag.** `approve` records who approved which plan (its SHA-256). Change the plan, by hand or by planning again, and `render` refuses until someone approves the new one.

**Sound is mastered and measured outside the browser.** Remotion renders silent video. The mix is built in numpy and ffmpeg: beats on the timeline, the bed set 16 dB under the voice while it speaks and about 8 dB under in the gaps, one gain to -14 LUFS with a true-peak limiter. QA reads the result with ffmpeg's EBU R128 meter and silence detector, then measures the finished MP4 again after AAC encoding.

**A recording is evidence, and it replays.** Every live plan writes `plan.cassette.json`: the exact request, the response, token usage and cost. The tests rebuild the request from the committed timings and require it to match byte for byte, so a change to the prompt or the input format is caught. Auth headers are never part of a request record, and a test checks the cassettes for keys.

## QA

| Check | Fails when | Hearthwood (9:16) | Dew Theory (9:16) |
|---|---|---|---|
| Loudness | integrated loudness is outside -14 ± 1 LUFS, or true peak is over -1 dBTP | -14.0 LUFS, -2.7 dBTP | -14.0 LUFS, -3.0 dBTP |
| Silence | the narration has a stretch over 0.6 s below -45 dB (a `pause:` you wrote is allowed) | none | none |
| Bed | the music sits more than 2.5 dB away from 16 dB under the voice while it speaks | 16.7 dB under | 16.2 dB under |
| Captions | a page leaves the safe zone, two pages overlap in time, a word runs past its box, or a page covers a title | 18 pages, clear | 47 pages, clear |
| Resolution | a clip is stretched more than 1.5x at its tightest push | worst 0.80x | worst 1.47x |
| File | the MP4's size, frame count or encoded loudness is off | 1142 frames, -14.1 LUFS | 1046 frames, -14.0 LUFS |

The 9:16 safe zone keeps text out of the top 240 px, the bottom 460 px and the right-hand 168 px, where TikTok, Reels and Shorts draw their own interface. A word-match check also warns (it does not fail) when the aligner hears less than 85% of the script exactly, which usually means the voice skipped or garbled something.

The tests seed seven faults into a clean edit and require QA to catch each with the right check: a caption pushed into the platform's caption area, two caption pages on screen at once, a caption on a lower third, a 640x360 clip stretched to fill a 9:16 frame, 1.2 s of dead air, a mix 6 dB too quiet, and a bed only 5 dB under the voice ([`tests/test_qa.py`](tests/test_qa.py)).

### A real failure

The first render of the Dew Theory short failed, and nothing was published:

```
FAIL  resolution mobile-home (780x1688) is stretched 1.51x in the full layout; the limit is 1.5x @ 2.90s
```

The phone recordings are 780 px wide. Filling a 1080 px frame takes 1.38x, and the bold preset's 6% push-in took the tightest frame to 1.51x. The push came down to 4% (worst stretch now 1.47x) and the render passed. The failing report is kept in [`docs/first-dew-render-qa.json`](docs/first-dew-render-qa.json).

## The sample runs

A cold run on an Apple-silicon laptop: beats voiced from scratch, the approved plans kept, both formats rendered (the explainer is 16:9 only).

| | Hearthwood (studio) | Dew Theory (bold) | Explainer (studio, 16:9 only) |
|---|---:|---:|---:|
| Narration | 95 words, 5 beats | 94 words, 5 beats | 145 words, 8 beats |
| Video | 38.1 s | 34.9 s | 58.4 s |
| Voice, Kokoro on the CPU | 12.4 s | 11.6 s | 22.2 s |
| Word timing, faster-whisper base.en (includes loading it) | 17.3 s | 26.1 s | 12.6 s |
| Words heard exactly | 97% | 100% | 99% |
| Plan, Claude Sonnet 5.5 (recorded) | $0.051, 2 calls, 8,855 in / 3,308 out | $0.044, 2 calls, 7,735 in / 2,838 out | $0.076, 2 calls, 10,536 in / 5,502 out |
| Shots | 11 | 13 | 13 |
| Render | 132 s, 9:16 + 16:9 | 166 s, 9:16 + 16:9 | 103 s, 16:9 |

The numbers come from `out/run.json`, the QA reports and the cassettes; [`scripts/build_site.py`](scripts/build_site.py) builds the Pages site from the same files.

## Voices

| Voice | Spec | Key | Notes |
|---|---|---|---|
| Kokoro-82M (Apache-2.0) | `kokoro:am_michael`, `kokoro:af_heart@1.1` | none | Runs on the CPU through kokoro-onnx; the English voices. Used for all three samples. |
| Fish Audio | `fish:<voice id>` | `FISH_API_KEY` | `POST /v1/tts` with the `s3-pro` model (set `FISH_MODEL` to change it). Written against Fish's documentation and tested against fixtures built from it; it has not been run against the live service from this repo. Use library voices cleared for commercial use, or your own clone. |
| Test voice | `test` | none | Tone bursts, one per word, with exact timings. Not speech: it lets the tests run the whole pipeline without models. |

## Planners

| Planner | When | What it is |
|---|---|---|
| `claude` | `ANTHROPIC_API_KEY` is set | `claude-sonnet-5-5` with structured output (`output_config.format`), effort `medium`. Spend is capped per plan (`--max-usd`, default $1); a plan costs about five cents. |
| `replay` | `--planner replay` | Rebuilds the request from the recorded timings, checks it is identical to the cassette, and returns the recorded answer. No key, no network. |
| `rules` | no key | A deterministic stand-in that matches words to clip tags, one clip per sentence. It is not a model; it exists so the tests and a keyless first run have a plan. |

## Limits

- Each sample's library has eight clips. The whole library goes into the prompt; there is no search step yet, so past a few hundred clips you would want one.
- Clips come from a local folder. There is no stock-footage source yet; a Pexels search would slot in next to the library.
- Captions are English. Kokoro's other languages and Whisper's multilingual models would need the caption font and the word matcher checked per language.
- Word timings are Whisper's, good to roughly a tenth of a second; there is no forced aligner refining them.
- The renderer needs Node and downloads Chrome Headless Shell on first use. A 40-second short takes about a minute per format on a laptop.
- The storyboard is a static page; approval is the `approve` command, not a button.
- Remotion is free for individuals and companies of up to three people; larger companies need a [Remotion company license](https://www.remotion.dev/license).

## Layout

```
src/voicecut/     the pipeline (Python)
render/           the Remotion painter (TypeScript) and render.mjs
samples/          three scripts (two shorts, the explainer) with libraries, recorded plans, storyboards and QA; footage/ holds the clips
site/             the GitHub Pages site, built by scripts/build_site.py
tests/            unit tests, the seeded QA faults, cassette replays, and an end-to-end render (pytest -m e2e)
```

The footage in `samples/footage/` is screen recordings of the Hearthwood Coffee and Dew Theory Shopify stores, built by the author, and, for the explainer, of voicecut's own terminal output, storyboards, site and renders. The Bjork Grotesk typeface is the author's; Geist Mono is under the SIL Open Font License. The music beds are synthesised (no samples).

MIT license. Built by [Isaiah Bjorklund](https://isaiahbjork.com).
