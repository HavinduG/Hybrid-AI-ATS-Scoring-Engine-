"""Splitter rules with a FAKE tokenizer (one token per word or punctuation mark). No model."""

from __future__ import annotations

import re

import pytest

from ats_engine.semantic.segments import Segment, drop_overlapping, lines, segment


def offsets(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in re.finditer(r"\w+|[^\w\s]", text)]


def check(text: str, parts: list[Segment], limit: int) -> None:
    """Nothing lost, nothing too long, every segment traceable to the source."""
    seen = {i for p in parts for i in range(p.start, p.end)}
    assert [c for i, c in enumerate(text) if i not in seen and not c.isspace()] == []
    for p in parts:
        assert text[p.start : p.end] == p.text
        assert p.tokens == len(offsets(p.text)) <= limit
        assert p.context[0] <= p.start < p.end <= p.context[1]


@pytest.mark.parametrize("words", [1, 9, 10, 11, 20, 57])
def test_lengths_around_the_limit(words: int) -> None:
    text = " ".join(f"w{i}" for i in range(words))
    parts = segment(text, offsets, 10, overlap=3)
    check(text, parts, 10)
    assert (len(parts) == 1) == (words <= 10)


def test_sentences_stay_whole_and_the_last_one_is_repeated() -> None:
    text = "Built one two three. Never used Docker. Ran four five six seven."
    parts = segment(text, offsets, 10, overlap=4)
    check(text, parts, 10)
    assert [p.text for p in parts] == [
        "Built one two three. Never used Docker.",
        "Never used Docker. Ran four five six seven.",
    ]


def test_records_are_never_merged() -> None:
    text = "Nurse at A.\nGave medicine.\n\nCook at B.\nMade soup.\n"
    assert [p.record for p in segment(text, offsets, 50)] == [0, 1]
    assert [p.text for p in segment(text, offsets, 50, records=lines(text))] == [
        "Nurse at A.", "Gave medicine.", "Cook at B.", "Made soup.",
    ]  # fmt: skip


def test_pieces_of_a_long_denial_remember_the_denial() -> None:
    text = "I have no experience with " + ", ".join(f"tool{i}" for i in range(20)) + "."
    first, *rest = segment(text, offsets, 12, overlap=3)
    assert "no experience" in first.text
    assert first.negated_by is None
    assert rest
    assert all(p.negated_by == "no" and p.context == (0, len(text)) for p in rest)


def test_a_denying_lead_in_covers_its_list_until_a_blank_line() -> None:
    text = "No experience with:\n- Docker\n- AWS\n\nPython"
    parts = segment(text, offsets, 50, records=lines(text))
    assert [p.negated_by for p in parts] == [None, "No", "No", None]


def test_overlapping_evidence_is_reported_once_but_equal_text_elsewhere_is_kept() -> None:
    def seg(a: int, b: int) -> Segment:
        return Segment("same", a, b, 1, 0, (a, b))

    best, overlapping, elsewhere = seg(0, 10), seg(5, 15), seg(20, 30)
    assert drop_overlapping([best, overlapping, elsewhere]) == [best, elsewhere]


def test_overlap_must_be_smaller_than_the_limit() -> None:
    with pytest.raises(ValueError, match="overlap"):
        segment("text", offsets, 5, overlap=5)
