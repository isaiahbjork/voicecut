from voicecut.align import lay_onto_script
from voicecut.script import Beat


def beat(text: str) -> Beat:
    return Beat(index=0, title="t", text=text)


def test_script_spelling_wins_over_what_was_heard() -> None:
    heard = [("Harthwood", 0.0, 0.42), ("roasts", 0.42, 0.82), ("coffee.", 0.82, 1.2)]
    words = lay_onto_script(beat("Hearthwood roasts coffee."), heard, 1.3)
    assert [w.text for w in words] == ["Hearthwood", "roasts", "coffee."]
    assert words[0].start == 0.0 and words[0].end == 0.42  # the misheard word keeps the heard timing
    assert [w.heard for w in words] == [False, True, True]


def test_a_number_spoken_as_words_shares_the_span() -> None:
    heard = [
        ("sell", 0.0, 0.3),
        ("a", 0.3, 0.4),
        ("one", 0.4, 0.6),
        ("hundred", 0.6, 0.9),
        ("twenty-four", 0.9, 1.3),
        ("dollar", 1.3, 1.6),
        ("routine.", 1.6, 2.1),
    ]
    words = lay_onto_script(beat("sell a $124 routine."), heard, 2.2)
    by = {w.text: w for w in words}
    assert by["$124"].start == 0.4 and abs(by["$124"].end - 1.6) < 1e-6
    assert by["routine."].start == 1.6


def test_words_the_voice_skipped_are_placed_between_neighbours() -> None:
    heard = [("one", 0.0, 0.3), ("three", 1.0, 1.3)]
    words = lay_onto_script(beat("one two three"), heard, 1.5)
    two = words[1]
    assert 0.3 <= two.start < two.end <= 1.0
    assert not two.heard


def test_times_never_run_backwards() -> None:
    heard = [("a", 0.5, 0.9), ("b", 0.2, 0.4), ("c", 1.0, 1.2)]
    words = lay_onto_script(beat("a b c"), heard, 1.4)
    starts = [w.start for w in words]
    assert starts == sorted(starts)
    assert all(w.end > w.start for w in words)
