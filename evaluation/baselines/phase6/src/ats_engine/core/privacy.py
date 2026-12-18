"""Privacy utilities: PII redaction and the list of characteristics excluded from scoring.

Redaction is defence-in-depth for logs. The primary rule is that document text is never
passed to a logger at all; this module catches accidental leaks of common identifiers.
"""

from __future__ import annotations

import hashlib
import re
from typing import Final

REDACTED: Final = "[REDACTED]"

_PATTERNS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = (
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("url", re.compile(r"\b(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)),
    # Sequences of 7+ digits possibly separated by spaces, dots, dashes, parentheses:
    # phone numbers, national IDs, account numbers.
    ("number", re.compile(r"(?<![\w])\+?\(?\d[\d\s().\-]{5,}\d(?![\w])")),
)

# Characteristics that must never influence a score (anti-discrimination / relevance).
# Extractors may *detect* them (e.g. to warn that a photo is present) but scorers must
# not consume them as positive or negative signals.
EXCLUDED_PERSONAL_CHARACTERISTICS: Final[frozenset[str]] = frozenset(
    {
        "age",
        "date_of_birth",
        "gender",
        "sex",
        "marital_status",
        "family_status",
        "pregnancy",
        "nationality",
        "ethnicity",
        "race",
        "religion",
        "political_opinion",
        "sexual_orientation",
        "disability",
        "health",
        "photo",
        "name",
        "address",
        "union_membership",
    }
)


_YEAR_RANGE: Final = re.compile(r"^(?:19|20)\d{2}\s*[-\u2013]\s*(?:19|20)\d{2}$")
_MIN_IDENTIFIER_DIGITS: Final = 7


def _redact_number(match: re.Match[str]) -> str:
    candidate = match.group(0)
    digits = sum(ch.isdigit() for ch in candidate)
    if digits < _MIN_IDENTIFIER_DIGITS or _YEAR_RANGE.match(candidate.strip()):
        return candidate  # e.g. "2019-2024" is a date range, not an identifier
    return REDACTED


def redact_pii(text: str) -> str:
    """Replace e-mail addresses, URLs and long digit sequences with ``[REDACTED]``."""
    for kind, pattern in _PATTERNS:
        text = pattern.sub(_redact_number if kind == "number" else REDACTED, text)
    return text


def fingerprint(data: bytes | str, *, length: int = 12) -> str:
    """Return a short, non-reversible SHA-256 fingerprint suitable for log correlation."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()[:length]
