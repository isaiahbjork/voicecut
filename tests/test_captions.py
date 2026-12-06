from dataclasses import replace

from voicecut.captions import FUNCTION_WORDS, TimedWord, paginate, srt, text_width
from voicecut.config import FORMATS, asset, load_preset
from voicecut.script import norm_word


def timed(text: str, beat: int = 0, gap_after: dict[int, float] | None = None) -> list[TimedWord]:
    out, t = [], 0.0
    for i, w in enumerate(text.split()):
        out.append(TimedWord(w, t, t + 0.3, beat))
        t += 0.34 + (gap_after or {}).get(i, 0.0)
    return out


SENTENCE = (
    "Scroll, and the first bag rises out of the roaster with its roast date stamped on. "
    "Every coffee gets a code, a colour, and the skyline of the place it grows."
)


def test_pages_fit_the_safe_zone_and_never_overlap() -> None:
    for preset in ("studio", "bold"):
        style = load_preset(preset).captions
        for aspect, fmt in FORMATS.items():
            pages = paginate(timed(SENTENCE), style, fmt, asset(style.font))
            for a, b in zip(pages, pages[1:], strict=False):
                assert a.end <= b.start, (preset, aspect)
            for p in pages:
                assert p.box.inside(fmt.safe), (preset, aspect, p.text)
                assert len(p.lines) <= style.max_lines
                assert sum(len(ln.words) for ln in p.lines) <= style.max_words
                for ln in p.lines:
                    for w in ln.words:
                        assert w.x >= 0 and w.x + w.w <= p.box.w + 0.5


def test_pages_do_not_end_on_a_function_word_and_sentences_do_not_merge() -> None:
    style = load_preset("studio").captions
    pages = paginate(timed(SENTENCE), style, FORMATS["9x16"], asset(style.font))
    texts = [p.text.replace("\n", " ") for p in pages]
    mid_sentence = [t for t in texts if not t.endswith((".", ","))]
    assert all(norm_word(t.split()[-1]) not in FUNCTION_WORDS for t in mid_sentence), texts
    assert any(t.endswith("stamped on.") for t in texts)
    assert any(t.startswith("Every") for t in texts)


def test_two_line_pages_are_balanced() -> None:
    style = load_preset("studio").captions
    pages = paginate(timed("so the home page starts at the drum."), style, FORMATS["9x16"], asset(style.font))
    two = [p for p in pages if len(p.lines) == 2]
    for p in two:
        a, b = (ln.width for ln in p.lines)
        assert len(p.lines[1].words) > 1
        assert min(a, b) / max(a, b) > 0.5


def test_a_new_beat_starts_a_new_page() -> None:
    style = load_preset("studio").captions
    words = timed("one two three") + [TimedWord("four", 2.0, 2.3, 1)]
    pages = paginate(words, style, FORMATS["16x9"], asset(style.font))
    assert pages[-1].text == "four"


def test_widths_come_from_the_font() -> None:
    font = asset("fonts/BjorkGroteskDisplay-Semibold-v3.woff2")
    assert text_width("WWW", font, 60) > text_width("iii", font, 60)
    assert abs(text_width("Hearthwood", font, 120) - 2 * text_width("Hearthwood", font, 60)) < 0.01


def test_srt_is_one_cue_per_sentence_in_the_scripts_spelling() -> None:
    out = srt(timed(SENTENCE))
    cues = out.strip().split("\n\n")
    assert len(cues) == 2
    assert cues[0].startswith("1\n00:00:00,000 --> 00:00:")
    first = cues[0].split("\n", 2)[2]
    assert (
        first.replace("\n", " ") == "Scroll, and the first bag rises out of the roaster with its roast date stamped on."
    )
    assert all(len(ln) <= 42 for ln in first.split("\n")) and first.count("\n") == 1  # two balanced lines


def test_srt_starts_a_new_cue_at_each_beat() -> None:
    out = srt(timed("No full stop here") + timed("next beat.", beat=1))
    assert out.count(" --> ") == 2


def test_a_highlighted_word_keeps_its_space() -> None:
    """The bold preset's highlighter and the active word's pop are drawn outside the word's advance width."""
    style = load_preset("bold").captions
    words = timed("bottle sells")
    words[0] = replace(words[0], emphasis=True)
    font = asset(style.font)
    a, b = paginate(words, style, FORMATS["9x16"], font)[0].lines[0].words
    space = text_width(" ", font, style.size["9x16"], style.tracking)
    assert b.x - (a.x + a.w) >= space + 2 * 6  # wider than a plain space by the mark's pad on both sides
