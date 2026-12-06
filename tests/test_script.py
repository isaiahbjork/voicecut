import pytest

from voicecut.errors import ScriptError
from voicecut.script import norm_word, parse_script


def test_beats_directions_and_front_matter() -> None:
    s = parse_script("""---
title: How it was *built*
voice: kokoro:am_michael
---
## Open
Hearthwood roasts **twelve** kilos
at a time.
> text: A *store* that feels like the shop
> broll: roaster, bag rising
> lower: Hearthwood | Shopify theme
> pause: 0.8s

## Close
See [the store](https://example.com).
""")
    assert s.title == "How it was *built*"
    assert s.voice == "kokoro:am_michael"
    assert [b.title for b in s.beats] == ["Open", "Close"]
    open_, close = s.beats
    assert open_.text == "Hearthwood roasts twelve kilos at a time."
    assert open_.broll == ("roaster", "bag rising")
    assert open_.lower == "Hearthwood | Shopify theme"
    assert open_.pause == 0.8
    assert close.text == "See the store."
    assert s.word_count == 10


@pytest.mark.parametrize(
    "src, message",
    [
        ("## A\n> colour: red\nWords.", "unknown direction"),
        ("## A\n> text: only a headline", "has no narration"),
        ("---\ntitle: [unclosed\n---\n## A\nWords.", "not valid YAML"),
        ("", "no beats"),
        ("## A\nWords.\n> pause: soon", "pause must be seconds"),
    ],
)
def test_errors_say_what_and_where(src: str, message: str) -> None:
    with pytest.raises(ScriptError, match=message):
        parse_script(src, "s.md")


def test_norm_word_matches_across_punctuation_and_quotes() -> None:
    assert norm_word("Roaster’s,") == norm_word("roasters") == "roasters"
    assert norm_word("$124") == "$124"
