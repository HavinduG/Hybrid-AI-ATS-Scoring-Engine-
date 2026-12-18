"""Non-destructive text normalization with a character-level source map.

What it does (and deliberately does not do):

* Unicode NFC composition (not NFKC: NFKC rewrites "x²" to "x2" and "™" to "TM").
* PDF ligatures (ﬁ ﬂ ﬀ ﬃ ﬄ ﬅ ﬆ) are expanded.
* Exotic spaces (NBSP, thin, figure, ideographic, tab) become a plain space.
  Zero-width characters and BOMs are removed.
* Soft hyphens (U+00AD) are removed. At a line end they also join the two line halves.
* A hard hyphen at a line end joins the lines and **keeps** the hyphen
  ("self-\\nmotivated" becomes "self-motivated"). Removing it would need a dictionary and
  would break compounds. With ``join_dash_line_breaks`` (normaliser 1.1.0, parsing config
  1.1.0) the same applies to en/em dashes and after digits ("2014" + EN DASH + "\\n2017"
  becomes "2014" + EN DASH + "2017"): a word processor breaks a line after a dash without a space.
  A dash preceded by a space is a separator and the lines are joined with a space.
* Common bullet glyphs, including Symbol/Wingdings private-use bullets, become "•".
  Typographic quotes become ASCII quotes, and Unicode hyphens/minus become "-".
* Control characters are removed except newline. CR / CRLF / line and paragraph
  separators / form feeds become "\\n".
* Within a paragraph, wrapped lines are joined with a space, unless the next line
  starts a list item. Blank-line paragraph breaks are kept (collapsed to one).
* Runs of spaces collapse to one, and lines are trimmed.

No stemming, lemmatization, lower-casing, punctuation or stop-word removal. "C++",
"C#", ".NET", "Node.js", "CI/CD", "TCP/IP", "Python 3.11", "ISO 27001" stay intact.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.parsing import NormalizedText
from ats_engine.interfaces.parsing import TextNormalizer

NORMALIZER_NAME: Final = "unicode-layout-normalizer"
NORMALIZER_VERSION: Final = "1.1.0"

_LIGATURES: Final = {
    "ﬀ": "ff",
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬅ": "st",
    "ﬆ": "st",
}
_SPACES: Final = frozenset("\t               　")
_ZERO_WIDTH: Final = frozenset("\u200b‌‍⁠﻿")
_NEWLINES: Final = frozenset("\n  \x0b\x0c\x85")
SOFT_HYPHEN: Final = "­"
BULLET: Final = "•"
BULLET_CHARS: Final = frozenset(
    "•◦▪▫‣⁃●○■□►▶▸▹➢➤➣✓✔✗∙⦁⦾⦿"
    # Symbol / Wingdings private-use bullets emitted by Word -> PDF exports
    ""
)
_CHAR_MAP: Final = {
    "‐": "-",
    "‑": "-",
    "−": "-",
    "‘": "'",
    "’": "'",
    "‚": "'",
    "‛": "'",
    "′": "'",
    "“": '"',
    "”": '"',
    "„": '"',
    "‟": '"',
    "″": '"',
}
_LIST_START: Final = re.compile(r"^(?:[•\-*–]\s|\d{1,3}[.)]\s|[a-zA-Z][.)]\s)")

Chars = list[tuple[str, int]]


def _clusters(text: str) -> list[tuple[str, int]]:
    """Split into (base char + combining marks, start index) clusters."""
    out: list[tuple[str, int]] = []
    for i, ch in enumerate(text):
        if out and unicodedata.combining(ch):
            prev, start = out[-1]
            out[-1] = (prev + ch, start)
        else:
            out.append((ch, i))
    return out


def _map_characters(text: str) -> Chars:
    chars: Chars = []
    i = 0
    clusters = _clusters(text)
    while i < len(clusters):
        cluster, idx = clusters[i]
        ch = cluster[0]
        if cluster == "\r" and i + 1 < len(clusters) and clusters[i + 1][0] == "\n":
            i += 1  # CRLF -> single newline (attributed to the LF)
            continue
        if len(cluster) > 1:
            chars.extend((c, idx) for c in unicodedata.normalize("NFC", cluster))
        elif ch in _LIGATURES:
            chars.extend((c, idx) for c in _LIGATURES[ch])
        elif ch in _SPACES:
            chars.append((" ", idx))
        elif ch in _ZERO_WIDTH:
            pass
        elif ch == "\r" or ch in _NEWLINES:
            chars.append(("\n", idx))
        elif ch in BULLET_CHARS:
            chars.append((BULLET, idx))
        elif ch in _CHAR_MAP:
            chars.append((_CHAR_MAP[ch], idx))
        elif ch == SOFT_HYPHEN:
            chars.append((ch, idx))  # resolved in the line pass
        elif unicodedata.category(ch) == "Cc":
            pass  # remaining control characters (newline handled above)
        else:
            chars.append((ch, idx))
        i += 1
    return chars


def _split_lines(chars: Chars) -> list[Chars]:
    lines: list[Chars] = [[]]
    newline_positions: list[int] = []
    for ch, idx in chars:
        if ch == "\n":
            lines.append([])
            newline_positions.append(idx)
        else:
            lines[-1].append((ch, idx))
    return lines


def _collapse_spaces(line: Chars) -> Chars:
    out: Chars = []
    for ch, idx in line:
        if ch == " " and (not out or out[-1][0] == " "):
            continue
        out.append((ch, idx))
    while out and out[-1][0] == " ":
        out.pop()
    return out


def _text(line: Chars) -> str:
    return "".join(c for c, _ in line)


_DASHES: Final = frozenset("-\u2013\u2014")


def normalize_text(
    text: str, *, unwrap_lines: bool = True, join_dash_line_breaks: bool = False
) -> NormalizedText:
    """Normalize ``text``; see module docstring for the exact rules."""
    lines = [_collapse_spaces(line) for line in _split_lines(_map_characters(text))]

    out: Chars = []
    blank_seen = False
    sep_idx = 0  # inserted separators map to the last source char of the previous line
    for line in lines:
        if not line:
            blank_seen = bool(out)
            continue
        if out:
            prev_char = out[-1][0]
            if blank_seen:
                out.extend([("\n", sep_idx), ("\n", sep_idx)])
            elif prev_char == SOFT_HYPHEN:
                out.pop()  # soft hyphen at line end: join the halves directly
            elif prev_char == "-" and len(out) >= 2 and out[-2][0].isalpha():
                pass  # hard hyphen at line end: join, keep the hyphen
            elif (
                join_dash_line_breaks
                and prev_char in _DASHES
                and len(out) >= 2
                and out[-2][0].isalnum()
            ):
                pass  # dash attached to a word or number at line end: join, keep it
            elif not unwrap_lines or _LIST_START.match(_text(line)):
                out.append(("\n", sep_idx))
            else:
                out.append((" ", sep_idx))
        out.extend(line)
        blank_seen = False
        sep_idx = line[-1][1]

    # Remove soft hyphens that were not at a line end.
    out = [(c, i) for c, i in out if c != SOFT_HYPHEN]
    return NormalizedText(original=text, text=_text(out), offsets=tuple(i for _, i in out))


class UnicodeLayoutNormalizer(TextNormalizer):
    def __init__(self, *, unwrap_lines: bool = True, join_dash_line_breaks: bool = False) -> None:
        self._unwrap = unwrap_lines
        self._join_dashes = join_dash_line_breaks

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=NORMALIZER_NAME, version=NORMALIZER_VERSION)

    def normalize(self, text: str) -> NormalizedText:
        return normalize_text(
            text, unwrap_lines=self._unwrap, join_dash_line_breaks=self._join_dashes
        )
