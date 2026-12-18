from __future__ import annotations

import pytest

from ats_engine.evaluation.parsing_metrics import (
    cer,
    char_accuracy,
    completeness,
    critical_recall,
    duplicate_rate,
    eval_normalize,
    reading_order,
    set_labels_prf,
    wer,
)


def test_cer_wer_basic() -> None:
    assert cer("abcd", "abcd") == 0.0
    assert cer("abcd", "abxd") == pytest.approx(0.25)
    assert wer("a b c d", "a b x d") == pytest.approx(0.25)


def test_error_rates_are_not_clipped() -> None:
    assert cer("ab", "abcdefgh") == pytest.approx(3.0)
    assert wer("a", "a b c") == pytest.approx(2.0)


def test_char_accuracy_ignores_insertions_but_counts_deletions() -> None:
    assert char_accuracy("abcd", "abcdXYZ") == 1.0
    assert char_accuracy("abcd", "ab") == pytest.approx(0.5)


def test_completeness_and_duplicates() -> None:
    ref = "python sql python"
    assert completeness(ref, "python sql") == pytest.approx(2 / 3)
    assert duplicate_rate(ref, "python sql python") == 0.0
    # genuine repetition in the reference is not duplication; extra copies are
    assert duplicate_rate(ref, "python sql python python sql") == pytest.approx(2 / 5)
    assert duplicate_rate(ref, "python sql python noise") == 0.0


def test_critical_recall() -> None:
    recall, missing = critical_recall(["C++", "Node.js"], "Uses C++ daily")
    assert recall == 0.5
    assert missing == ["Node.js"]


def test_reading_order_pairs_and_unanchored_segments() -> None:
    segs = ["Alpha one", "Beta two", "Gamma three", "Skills"]
    assert reading_order(segs, "Alpha one Beta two Gamma three Skills").accuracy == 1.0
    result = reading_order(segs, "Gamma three Alpha one Beta two Skills Skills")
    assert result.anchored == 3  # "Skills" occurs twice: not anchored, not guessed
    assert result.accuracy == pytest.approx(1 / 3)
    assert reading_order(["only"], "only").accuracy is None


def test_eval_normalize_is_canonical_but_keeps_symbols() -> None:
    assert eval_normalize("“C#” – eﬃcient  \n .NET") == '"C#" - efficient .NET'


def test_label_counts() -> None:
    assert set_labels_prf({"a", "b"}, {"b", "c"}) == (1, 1, 1)


def test_pure_python_fallback_matches_rapidfuzz() -> None:
    from ats_engine.evaluation.parsing_metrics import _python_edit_counts, edit_counts

    pairs = [
        ("kitten", "sitting"),
        ("", "abc"),
        ("abc", ""),
        ("C++ and C#", "C# and C++"),
        (["a", "b", "c", "d"], ["a", "x", "c"]),
    ]
    for ref, hyp in pairs:
        fast = edit_counts(ref, hyp)
        subs, dels, ins = _python_edit_counts(ref, hyp)
        assert subs + dels + ins == fast.distance
