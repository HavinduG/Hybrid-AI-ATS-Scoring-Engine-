"""Text views, tokenisation and evidence construction shared by all extractors.

The extractors never modify the text they read. Every span they report indexes into
``ExtractionText.text`` (a ParsedDocument's ``normalized_text``, caller-supplied plain
text, or an original job description), so ``text[start:end]`` is always the snippet.

All regular expressions in the extraction package are linear: no nested quantifiers and
no backtracking alternatives over unbounded input (see tests/security).
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field
from typing import Any, Final

from ats_engine.core.errors import ATSEngineError, ErrorCode
from ats_engine.domain.document import BlockType, BoundingBox, ParsedDocument
from ats_engine.domain.evidence import EvidenceOrigin, TextSpan
from ats_engine.domain.extraction import EvidenceTextBasis, ExtractionStatus, SourceEvidence

# Tokens keep technical punctuation: C++, C#, .NET, ASP.NET, Node.js, 3.11, don't.
# Separators inside a token must be followed by a word character, so a sentence-final
# period is a token of its own. Every other non-space character is a one-char token.
TOKEN_RE: Final = re.compile(
    r"[^\W_][\w+#]*(?:[.'’][^\W_][\w+#]*)*"  # word with internal . or '
    r"|\.[^\W\d_]\w*(?:\.[^\W_]\w*)*"  # leading-dot names: .NET
    r"|\S"
)
# Includes the private-use glyphs Word's Symbol/Wingdings bullets extract as, and U+FFFD
# (an unmapped bullet glyph), which only count when followed by a space.
BULLET_CHARS: Final = frozenset("•●▪■◦‣∙·*–-\uf0b7\uf0a7\uf076\uf0d8\ufffd")
DASHES: Final = frozenset("-–—‐‑")


# "3", "2.5", "three": shared by the CV and job description rules.
_NUMBER_WORDS: Final = [
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
    "twenty",
]
NUMBER: Final = r"(?:\d{1,2}(?:\.\d)?|" + "|".join(sorted(_NUMBER_WORDS, key=len)[::-1]) + ")"


def number(text: str) -> float:
    low = text.lower()
    return float(_NUMBER_WORDS.index(low) + 1) if low in _NUMBER_WORDS else float(low)


def in_years(value: str, unit: str) -> float:
    return number(value) / 12 if unit.lower().startswith("mo") else number(value)


class ExtractionTimeoutError(ATSEngineError):
    code = ErrorCode.PARSING_TIMEOUT
    http_status = 504

    def __init__(self) -> None:
        super().__init__("Information extraction exceeded its time limit.")


class Deadline:
    """Cooperative deadline: extractors call ``check()`` between steps and lines."""

    def __init__(self, seconds: float) -> None:
        self._end = time.perf_counter() + seconds

    def check(self) -> None:
        if time.perf_counter() > self._end:
            raise ExtractionTimeoutError


@dataclass(frozen=True, slots=True)
class Token:
    text: str
    start: int
    end: int
    lower: str = field(default="", compare=False)  # casefolded text, computed once

    def __post_init__(self) -> None:
        if not self.lower:
            object.__setattr__(self, "lower", self.text.casefold().replace("’", "'"))

    @property
    def is_word(self) -> bool:
        return self.text[:1].isalnum() or self.text[:1] == "."


def tokenize(text: str, offset: int = 0) -> list[Token]:
    return [Token(m.group(), m.start() + offset, m.end() + offset) for m in TOKEN_RE.finditer(text)]


@dataclass(slots=True)
class Line:
    """One text line with its provenance."""

    index: int
    start: int
    end: int
    text: str
    block_id: str | None = None
    page_number: int | None = None
    bbox: BoundingBox | None = None
    is_heading_block: bool = False
    is_list_item: bool = False
    font_size: float | None = None
    bold: bool | None = None
    block_first_line: bool = True
    blank_before: bool = False
    _tokens: list[Token] | None = field(default=None, repr=False)
    # Skill names of the line, for a reader that asks once per clause.
    names: Any = field(default=None, repr=False, compare=False)

    @property
    def stripped(self) -> str:
        return self.text.strip()

    @property
    def tokens(self) -> list[Token]:
        if self._tokens is None:
            self._tokens = tokenize(self.text, self.start)
        return self._tokens

    @property
    def bullet_offset(self) -> int:
        """Offset (within the line) where content starts after a leading bullet."""
        s = self.text
        i = len(s) - len(s.lstrip())
        if i < len(s) and s[i] in BULLET_CHARS and (i + 1 == len(s) or s[i + 1] == " "):
            i += 1
            while i < len(s) and s[i] == " ":
                i += 1
        return i

    @property
    def has_bullet(self) -> bool:
        return self.is_list_item or self.bullet_offset > len(self.text) - len(self.text.lstrip())

    @property
    def content(self) -> str:
        return self.text[self.bullet_offset :].strip()

    @property
    def content_start(self) -> int:
        body = self.text[self.bullet_offset :]
        return self.start + self.bullet_offset + (len(body) - len(body.lstrip()))


class ExtractionText:
    """A read-only text with line structure and source provenance."""

    def __init__(
        self,
        text: str,
        basis: EvidenceTextBasis,
        lines: list[Line],
        document_id: str | None = None,
        has_geometry: bool = False,
    ) -> None:
        self.text = text
        self.basis = basis
        self.lines = lines
        self.document_id = document_id
        self.has_geometry = has_geometry

    # ------------------------------------------------------------------ constructors
    @classmethod
    def from_plain_text(
        cls, text: str, basis: EvidenceTextBasis = EvidenceTextBasis.PLAIN_TEXT
    ) -> ExtractionText:
        lines: list[Line] = []
        pos = 0
        blank = True
        for raw in text.split("\n"):
            end = pos + len(raw)
            if raw.strip():
                lines.append(
                    Line(index=len(lines), start=pos, end=end, text=raw, blank_before=blank)
                )
                blank = False
            else:
                blank = True
            pos = end + 1
        return cls(text, basis, lines)

    @classmethod
    def from_document(cls, document: ParsedDocument) -> ExtractionText:
        """Lines from the parsed blocks, with visual line structure restored.

        The parser joins a block's visual lines with spaces in ``normalized_text``. When
        the block keeps its visual lines (PDF), each line's start is located in the
        block's normalized text (in order) and the block is split there: a job header and
        its bullets become separate lines again. Spans still index ``normalized_text``
        exactly; lines that cannot be located fall back to the joined text.
        """
        text = document.normalized_text
        lines: list[Line] = []
        for block in document.blocks:
            for k, (a, b, bbox) in enumerate(_block_segments(block)):
                raw = text[a:b]
                if not raw.strip():
                    continue
                lines.append(
                    Line(
                        index=len(lines),
                        start=a,
                        end=b,
                        text=raw,
                        block_id=block.block_id,
                        page_number=block.page_number,
                        bbox=bbox,
                        is_heading_block=block.block_type is BlockType.HEADING,
                        is_list_item=block.block_type is BlockType.LIST_ITEM and k == 0,
                        font_size=block.font.size if block.font else None,
                        bold=block.font.bold if block.font else None,
                        block_first_line=k == 0,
                        blank_before=k == 0,
                    )
                )
        has_geometry = any(b.bbox is not None for b in document.blocks)
        return cls(
            text,
            EvidenceTextBasis.DOCUMENT_NORMALIZED_TEXT,
            lines,
            document.document_id,
            has_geometry,
        )

    # ------------------------------------------------------------------ helpers
    def lines_between(self, start: int, end: int) -> list[Line]:
        return [ln for ln in self.lines if ln.start >= start and ln.end <= end]

    def line_at(self, offset: int) -> Line | None:
        for ln in self.lines:
            if ln.start <= offset < max(ln.end, ln.start + 1):
                return ln
        return None

    def evidence(
        self,
        start: int,
        end: int,
        *,
        method: str,
        extractor: str,
        version: str,
        rule_id: str | None = None,
        section: str | None = None,
        section_id: str | None = None,
        taxonomy_version: str | None = None,
        status: ExtractionStatus = ExtractionStatus.CLEAR,
    ) -> SourceEvidence:
        """Build evidence for ``text[start:end]`` (trimmed). Never fabricates a quote."""
        while start < end and self.text[start].isspace():
            start += 1
        while end > start and self.text[end - 1].isspace():
            end -= 1
        if end <= start:
            raise ValueError("evidence span is empty")
        snippet = self.text[start:end]
        covered = [ln for ln in self.lines if ln.start < end and ln.end > start]
        block_ids: list[str] = []
        bboxes: list[BoundingBox] = []
        for ln in covered:
            if ln.block_id and ln.block_id not in block_ids:
                block_ids.append(ln.block_id)
                if ln.bbox is not None:
                    bboxes.append(ln.bbox)
        page = next((ln.page_number for ln in covered if ln.page_number), None)
        origin = (
            EvidenceOrigin.JOB_DESCRIPTION
            if self.basis is EvidenceTextBasis.JOB_DESCRIPTION_TEXT
            else EvidenceOrigin.CV
        )
        return SourceEvidence(
            origin=origin,
            snippet=snippet,
            span=TextSpan(start=start, end=end),
            page_number=page,
            section=section,
            text_basis=self.basis,
            document_id=self.document_id,
            block_ids=block_ids,
            section_id=section_id,
            bboxes=bboxes,
            extraction_method=method,
            rule_id=rule_id,
            extractor=extractor,
            extractor_version=version,
            taxonomy_version=taxonomy_version,
            status=status,
        )


def evidence_is_valid(text: str, evidence: SourceEvidence) -> bool:
    """True when the evidence snippet is exactly the referenced source text."""
    span = evidence.span
    return span is not None and text[span.start : span.end] == evidence.snippet


SENTENCE_BREAK_RE: Final = re.compile(r"(?<=[.!?;])\s+(?=[A-Z0-9•(\"'])")


def clauses(text: str, start: int) -> list[tuple[int, int]]:
    """Split ``text`` (located at ``start``) into sentence-level spans (absolute)."""
    spans: list[tuple[int, int]] = []
    pos = 0
    for m in SENTENCE_BREAK_RE.finditer(text):
        if m.start() > pos:
            spans.append((start + pos, start + m.start()))
        pos = m.end()
    if pos < len(text):
        spans.append((start + pos, start + len(text)))
    return spans


def _block_segments(block: Any) -> list[tuple[int, int, Any]]:
    """(start, end, bbox) spans of a block's lines in the document's normalized text."""
    norm = block.normalized_text
    base = block.norm_start
    # Explicit newlines first (DOCX line breaks, normaliser output).
    pieces: list[tuple[int, int]] = []
    pos = 0
    for raw in norm.split("\n"):
        pieces.append((pos, pos + len(raw)))
        pos += len(raw) + 1
    visual = [ln for ln in getattr(block, "lines", []) if ln.text.strip()]
    if len(pieces) > 1 or len(visual) < 2:
        return [(base + a, base + b, block.bbox) for a, b in pieces]
    starts: list[tuple[int, Any]] = []
    cursor = 0
    for ln in visual:
        probe = " ".join(ln.text.split())[:24]
        found = norm.find(probe, cursor) if probe else -1
        if found < 0:
            # tolerate normaliser changes: retry with a shorter prefix
            short = probe[:8]
            found = norm.find(short, cursor) if len(short) >= 4 else -1
        if found < 0:
            continue
        starts.append((found, ln.bbox))
        cursor = found + max(1, len(probe) // 2)
    if len(starts) < 2 or starts[0][0] != len(norm) - len(norm.lstrip()):
        return [(base, base + len(norm), block.bbox)]
    out = []
    for i, (s, bbox) in enumerate(starts):
        e = starts[i + 1][0] if i + 1 < len(starts) else len(norm)
        seg = norm[s:e]
        out.append((base + s, base + s + len(seg.rstrip()), bbox))
    return out
