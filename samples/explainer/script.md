---
title: How *voicecut* turns a script into a video
kicker: Open source · voicecut
preset: studio
voice: kokoro:am_michael
library: library.yaml
url: github.com/isaiahbjork/voicecut
end: Script in. Video out.
byline: Built by Isaiah Bjorklund
signature: true          # the author's signature; leave it out for your own videos
---

## The script
It starts with a markdown script. Each heading is a beat, and short directions add a headline, a lower third, or hints for the b-roll.
> lower: voicecut | Open source · Python and Remotion

## The voice
A local voice reads every beat on the laptop's CPU, with no key. Each beat is trimmed, tightened, leveled and cached.

## The timing
Whisper listens back and times every word, and the captions keep the script's own spelling.

## The plan
Claude picks the clip for every shot and the word each cut lands on. Code checks that plan against the footage and the timing, and sends problems back.
> text: Claude plans. Code *checks.*

## The approval
Then a person reads the storyboard. Nothing renders until they approve that exact plan.

## The render
Remotion draws both formats from one layout: vertical for shorts, and wide.

## The QA
Before anyone watches it, QA measures the loudness, the silences, the captions and every clip. A render that fails a check ships nothing.
> text: It fails *before* a person sees it

## The end
That is voicecut. Script in, video out.
