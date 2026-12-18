"""Checks that this engine cannot do, and whether they matter for one document.

They never pass and never fail. A rule that would need one of them says so in ``open_checks``,
so that its pass is not read as more than it is.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from ats_engine.compatibility.context import Context, text_layer_pages
from ats_engine.domain.common import MediaType, TextSource
from ats_engine.domain.compatibility import Requirement, RuleOutcome, UnsupportedCheck

_NO: Final = RuleOutcome.NOT_APPLICABLE
_OPEN: Final = RuleOutcome.NOT_EVALUATED
_UNKNOWN: Final = RuleOutcome.UNKNOWN
OCR, RENDER, PERSON = Requirement.OCR, Requirement.RENDERING, Requirement.MANUAL_REVIEW


def _pdf(ctx: Context) -> RuleOutcome:
    return _OPEN if ctx.document.source.media_type is MediaType.PDF else _NO


def _docx(ctx: Context) -> RuleOutcome:
    return _OPEN if ctx.document.source.media_type is MediaType.DOCX else _NO


def _text(ctx: Context) -> RuleOutcome:
    return _OPEN if ctx.has_text else _NO


def _always(_: Context) -> RuleOutcome:
    return _OPEN


def _pictures(ctx: Context) -> RuleOutcome:
    return _UNKNOWN if ctx.document.images or ctx.drawing_pages else _NO


def _ocr(ctx: Context) -> RuleOutcome:
    used = any(b.source is TextSource.OCR for b in ctx.document.blocks) or text_layer_pages(ctx)
    return _OPEN if used else _NO


def _colour(ctx: Context) -> RuleOutcome:
    if not ctx.probe.available:
        return _OPEN
    return _UNKNOWN if ctx.probe.unknown_background or ctx.probe.nested_text_pages else _NO


_CHECKS: Final[
    tuple[
        tuple[str, str, Callable[[Context], RuleOutcome], list[Requirement], tuple[str, ...]], ...
    ]
] = (
    ("text_in_pictures", "Words inside pictures", _pictures, [OCR, PERSON], ("GRA-001",)),
    ("ocr_quality", "Errors in text that was recognised", _ocr, [PERSON], ("OCR-001",)),
    ("columns_stored_as_lines", "Columns whose lines the file itself stores side by side",
     lambda ctx: _pdf(ctx) if ctx.has_text else _NO, [PERSON], ("ORD-001", "ORD-003")),
    ("lost_letters", "Letters that are missing without a trace, for example from ligatures",
     _text, [RENDER, PERSON], ("TYP-001",)),
    ("word_page_geometry", "Page breaks, page edges and overlaps of a DOCX", _docx, [RENDER], ()),
    ("complex_contrast", "Colour of text on pictures, gradients, shapes or styled tables",
     _colour, [RENDER], ("HID-001", "HID-004")),
    ("covered_text", "Text under later shapes or cut by a clipping path", _pdf, [RENDER],
     ("HID-001", "LYT-002", "LYT-003")),
    ("drawn_skill_levels", "Skill levels drawn as bars, dots or stars", _always, [PERSON], ()),
    ("commercial_ats", "Behaviour of any commercial tracking system", _always, [], ()),
)  # fmt: skip


def unsupported(ctx: Context) -> list[UnsupportedCheck]:
    return [
        UnsupportedCheck(
            check_id=check_id,
            description=description,
            outcome=judge(ctx) if ctx.document_or_none else _OPEN,
            requires=requires,
            limits_rules=list(rules),
        )
        for check_id, description, judge, requires, rules in _CHECKS
    ]
