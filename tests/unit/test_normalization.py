"""Normalisation must be non-destructive and traceable back to the original text."""

from __future__ import annotations

import pytest

from ats_engine.parsing.normalization import BULLET, UnicodeLayoutNormalizer, normalize_text

TECH_TERMS = [
    "C++",
    "C#",
    ".NET",
    "ASP.NET",
    "Node.js",
    "Next.js",
    "React.js",
    "CI/CD",
    "REST API",
    "TCP/IP",
    "Python 3.11",
    "ISO 27001",
    "AWS",
    "PostgreSQL",
]


@pytest.mark.parametrize("term", TECH_TERMS)
def test_technical_terms_are_preserved_exactly(term: str) -> None:
    assert normalize_text(term).text == term
    assert term in normalize_text(f"Skills: {term}, other.").text


def test_all_terms_in_one_line_unchanged() -> None:
    line = ", ".join(TECH_TERMS)
    assert normalize_text(line).text == line


def test_no_case_folding_stemming_or_stopword_removal() -> None:
    text = "The Engineers were Managing APIs and the databases."
    assert normalize_text(text).text == text


def test_ligatures_spaces_and_zero_width() -> None:
    result = normalize_text("eﬃcient work\u200b flow\tnow")
    assert result.text == "efficient work flow now"


def test_bullets_are_canonicalised() -> None:
    for bullet in ("●", "▪", "", "‣"):
        assert normalize_text(f"{bullet} Led a team").text == f"{BULLET} Led a team"


def test_wrapped_lines_join_but_list_items_and_paragraphs_stay_separate() -> None:
    text = "Designed a gateway\nfor payments.\n• First item\n• Second item\n\n\nNew paragraph"
    assert normalize_text(text).text == (
        "Designed a gateway for payments.\n• First item\n• Second item\n\nNew paragraph"
    )


def test_hyphenation_soft_and_hard() -> None:
    assert normalize_text("infra­structure").text == "infrastructure"
    assert normalize_text("infra­\nstructure").text == "infrastructure"
    # A hard hyphen at a line end is kept (it may be a real compound such as "CI-\nCD").
    assert normalize_text("state-\nof-the-art").text == "state-of-the-art"


def test_dash_line_breaks_join_only_when_enabled() -> None:
    text = "Westmoor University (2014\u2013\n2017)"
    # normaliser 1.0.0 behaviour (parsing config 1.0.0): joined with a space
    assert normalize_text(text).text == "Westmoor University (2014\u2013 2017)"
    joined = normalize_text(text, join_dash_line_breaks=True)
    assert joined.text == "Westmoor University (2014\u20132017)"
    # every character still maps back to the source
    assert joined.text[-5:] == "".join(text[i] for i in joined.offsets[-5:])
    assert normalize_text("2019-\n2021", join_dash_line_breaks=True).text == "2019-2021"
    # a dash with a space before it is a separator, not a break inside a token
    assert normalize_text("Lead \u2013\nPresent", join_dash_line_breaks=True).text == (
        "Lead \u2013 Present"
    )
    # a lone dash on its own line is not joined to the next line
    assert normalize_text("\u2013\nnext", join_dash_line_breaks=True).text == "\u2013 next"


def test_nfc_composition() -> None:
    assert normalize_text("Léa Fontaine").text == "Léa Fontaine"


def test_original_is_kept_and_offsets_trace_back() -> None:
    original = "  Senior Engineerﬁx\n  at Example\u200bCo  "
    result = normalize_text(original)
    assert result.original == original
    assert len(result.offsets) == len(result.text)
    for i, ch in enumerate(result.text):
        src = original[result.offsets[i]]
        assert ch == src or ch in " \nfi" or src in " ﬁ\n"
    start = result.text.index("Engineer")
    s, e = result.source_span(start, start + len("Engineer"))
    assert original[s:e] == "Engineer"


def test_deterministic() -> None:
    text = "A b ﬂ\n• c\r\nd"
    assert normalize_text(text) == normalize_text(text)
    assert UnicodeLayoutNormalizer().normalize(text).text == normalize_text(text).text


def test_control_characters_removed() -> None:
    assert normalize_text("ab\x00c\x07d").text == "abcd"
