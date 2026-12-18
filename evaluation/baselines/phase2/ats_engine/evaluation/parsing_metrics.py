"""Text-extraction metrics for the parsing evaluation.

Definitions (also documented in ``docs/EVALUATION.md``):

* **CER / WER** - Levenshtein edit distance between hypothesis and reference
  (characters / whitespace-separated words) divided by the reference length. Not
  clipped: an output with many insertions can exceed 1.0 (100 %).
* **Character extraction accuracy** - ``(N - S - D) / N`` where N is the reference
  length and S/D are substitutions/deletions in a minimal alignment. Insertions are
  not penalised here (CER covers them), so this is "fraction of reference characters
  reproduced exactly", bounded to [0, 1].
* **Completeness** - bag-of-words recall: ``sum(min(hyp_count, ref_count)) / ref_words``.
* **Duplicate text rate** - over-repetition of genuine content:
  ``sum(max(0, hyp_count - ref_count)) / hyp_words`` over words that occur in the
  reference. Words absent from the reference are noise, not duplication.
* **Critical-field recall** - fraction of critical values found verbatim (after the
  same normalisation as the text) in the hypothesis.
* **Reading-order accuracy** - pairwise order concordance of *anchored* segments:
  segments that occur exactly once in the reference and exactly once in the
  hypothesis. Segments that cannot be anchored unambiguously are excluded from the
  ordering metric (reported as a count) instead of being guessed; missing content is
  measured by completeness instead.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

_WS = re.compile(r"\s+")
_EVAL_MAP = str.maketrans(
    {
        "‘": "'",
        "’": "'",
        "‚": "'",
        "‛": "'",
        "“": '"',
        "”": '"',
        "„": '"',
        "‐": "-",
        "‑": "-",
        "‒": "-",
        "–": "-",
        "—": "-",
        "−": "-",
        "●": "•",
        "▪": "•",
        "■": "•",
        "": "•",
        "·": "·",
        " ": " ",
        " ": " ",
        " ": " ",
        "\u200b": "",
        "﻿": "",
        "­": "",
    }
)
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}


def collapse_whitespace(text: str) -> str:
    """Raw comparison form: only layout whitespace is canonicalised."""
    return _WS.sub(" ", text).strip()


def eval_normalize(text: str) -> str:
    """Normalised comparison form: NFC, canonical quotes/dashes/bullets, no ligatures."""
    text = unicodedata.normalize("NFC", text)
    for lig, rep in _LIGATURES.items():
        text = text.replace(lig, rep)
    return collapse_whitespace(text.translate(_EVAL_MAP))


def _words(text: str) -> list[str]:
    return text.split()


@dataclass(frozen=True)
class EditCounts:
    substitutions: int
    deletions: int
    insertions: int
    reference_length: int

    @property
    def distance(self) -> int:
        return self.substitutions + self.deletions + self.insertions

    @property
    def error_rate(self) -> float:
        if self.reference_length == 0:
            return 0.0 if self.distance == 0 else float(self.distance)
        return self.distance / self.reference_length


def _python_edit_counts(ref: Sequence[str] | str, hyp: Sequence[str] | str) -> tuple[int, int, int]:
    """Minimal-distance alignment counts (pure Python fallback; O(n*m))."""
    n, m = len(ref), len(hyp)
    prev = [(j, 0, 0, j) for j in range(m + 1)]  # (distance, subs, dels, ins)
    for i in range(1, n + 1):
        cur = [(i, 0, i, 0)]
        for j in range(1, m + 1):
            d, s, de, ins = prev[j - 1]
            best = (d, s, de, ins) if ref[i - 1] == hyp[j - 1] else (d + 1, s + 1, de, ins)
            d, s, de, ins = prev[j]
            best = min(best, (d + 1, s, de + 1, ins))
            d, s, de, ins = cur[j - 1]
            best = min(best, (d + 1, s, de, ins + 1))
            cur.append(best)
        prev = cur
    _, subs, dels, ins = prev[m]
    return subs, dels, ins


def edit_counts(reference: Sequence[str] | str, hypothesis: Sequence[str] | str) -> EditCounts:
    try:
        from rapidfuzz.distance import Levenshtein
    except ImportError:  # optional speed-up (eval extra); results are identical
        subs, dels, ins = _python_edit_counts(reference, hypothesis)
        return EditCounts(subs, dels, ins, len(reference))
    subs = dels = ins = 0
    for op in Levenshtein.editops(reference, hypothesis):
        if op.tag == "replace":
            subs += 1
        elif op.tag == "delete":
            dels += 1
        else:
            ins += 1
    return EditCounts(subs, dels, ins, len(reference))


def cer(reference: str, hypothesis: str) -> float:
    return edit_counts(reference, hypothesis).error_rate


def wer(reference: str, hypothesis: str) -> float:
    return edit_counts(_words(reference), _words(hypothesis)).error_rate


def char_accuracy(reference: str, hypothesis: str) -> float:
    counts = edit_counts(reference, hypothesis)
    if counts.reference_length == 0:
        return 1.0
    return (
        counts.reference_length - counts.substitutions - counts.deletions
    ) / counts.reference_length


def completeness(reference: str, hypothesis: str) -> float:
    ref, hyp = Counter(_words(reference)), Counter(_words(hypothesis))
    total = sum(ref.values())
    if total == 0:
        return 1.0
    return sum(min(n, hyp[w]) for w, n in ref.items()) / total


def duplicate_rate(reference: str, hypothesis: str) -> float:
    ref, hyp = Counter(_words(reference)), Counter(_words(hypothesis))
    total = sum(hyp.values())
    if total == 0:
        return 0.0
    return sum(max(0, n - ref[w]) for w, n in hyp.items() if w in ref) / total


def critical_recall(values: Sequence[str], hypothesis: str) -> tuple[float, list[str]]:
    """Return (recall, missing values). Values are compared as given (caller normalises)."""
    if not values:
        return 1.0, []
    missing = [v for v in values if v not in hypothesis]
    return (len(values) - len(missing)) / len(values), missing


@dataclass(frozen=True)
class OrderResult:
    accuracy: float | None  # None when fewer than two segments could be anchored
    anchored: int
    total_segments: int
    concordant_pairs: int
    total_pairs: int


def reading_order(segments: Sequence[str], hypothesis: str) -> OrderResult:
    seg_counts = Counter(segments)
    positions: list[int] = []
    for seg in segments:
        if not seg or seg_counts[seg] != 1:
            continue
        first = hypothesis.find(seg)
        if first < 0 or hypothesis.find(seg, first + 1) >= 0:
            continue
        positions.append(first)
    n = len(positions)
    pairs = n * (n - 1) // 2
    if n < 2:
        return OrderResult(None, n, len(segments), 0, 0)
    concordant = sum(1 for i in range(n) for j in range(i + 1, n) if positions[i] < positions[j])
    return OrderResult(concordant / pairs, n, len(segments), concordant, pairs)


def set_labels_prf(expected: set[str], predicted: set[str]) -> tuple[int, int, int]:
    """Return (tp, fp, fn) for one document's label sets."""
    return len(expected & predicted), len(predicted - expected), len(expected - predicted)


__all__ = [
    "EditCounts",
    "OrderResult",
    "cer",
    "char_accuracy",
    "collapse_whitespace",
    "completeness",
    "critical_recall",
    "duplicate_rate",
    "edit_counts",
    "eval_normalize",
    "reading_order",
    "set_labels_prf",
    "wer",
]
