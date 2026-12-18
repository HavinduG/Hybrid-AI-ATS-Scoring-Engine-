"""Machine-readable text and OCR."""

from __future__ import annotations

from typing import Final

from ats_engine.compatibility.context import (
    NO_TEXT,
    SCANNED,
    Context,
    Finding,
    fail,
    note,
    ok,
    skip,
    unknown,
    warn,
)
from ats_engine.compatibility.registry import rule
from ats_engine.domain.common import TextSource
from ats_engine.domain.compatibility import CompatibilityCategory as C
from ats_engine.domain.compatibility import Requirement, RuleOutcome
from ats_engine.domain.document import OCRState, PageContentClass

OUTLINES: Final = "text_as_outlines"


@rule(
    "TEXT-001",
    C.TEXT,
    "Document has machine-readable text",
    can="f",
    cause=NO_TEXT,
    limits="Uses the parser's minimum of characters for the whole document.",
)
def readable_text(ctx: Context) -> Finding:
    """Whether the document as a whole yields text."""
    doc = ctx.document
    count = doc.completeness.native_char_count + doc.completeness.ocr_char_count
    if ctx.has_text:
        return ok(f"{count} characters were read.")
    cause = SCANNED if ctx.unread_pages else NO_TEXT
    if cause == NO_TEXT and _outline_pages(ctx):
        cause = OUTLINES
    return fail(
        "Almost no text could be read from the document.",
        [note(f"{count} characters in the document, {len(doc.images)} picture(s).", "parser")],
        root_cause=cause,
    )


@rule(
    "TEXT-002",
    C.TEXT,
    "No page is only a picture",
    can="f",
    cause=SCANNED,
    limits="Decided from the amount of text and the picture area, not from the picture.",
)
def scanned_pages(ctx: Context) -> Finding:
    """Pages with a large picture and hardly any text."""
    scanned = [p for p in ctx.document.pages if p.classification is PageContentClass.SCANNED]
    unread = [p for p in scanned if not p.ocr_applied]
    if not scanned:
        return ok("No page consists of a picture without text.")
    if not unread:
        return ok(f"{len(scanned)} scanned page(s) were read with OCR; see OCR-001.")
    return fail(
        f"{len(unread)} of {len(ctx.document.pages)} page(s) are pictures without readable text.",
        [
            note(
                f"{p.native_char_count} characters; pictures cover {p.image_coverage:.0%}.",
                "parser:LAY-080",
                page_number=p.page_number,
            )
            for p in unread
        ],
    )


def _outline_pages(ctx: Context) -> list[int]:
    few = (PageContentClass.EMPTY, PageContentClass.INSUFFICIENT_TEXT)
    return [
        p.page_number
        for p in ctx.document.pages
        if p.classification in few
        and ctx.probe.path_counts.get(p.page_number, 0) >= ctx.limits.outline_min_paths
    ]


@rule(
    "TEXT-003",
    C.TEXT,
    "Text is not stored as drawings",
    can="w",
    cause=OUTLINES,
    limits="A page with a large drawing and no text looks the same.",
)
def outlines(ctx: Context) -> Finding:
    """Pages without text but with many drawn paths."""
    pages = _outline_pages(ctx)
    if not pages:
        return ok("No page consists of drawn shapes without text.")
    return warn(
        f"{len(pages)} page(s) have many drawn shapes but no text. Letters were probably "
        "converted to shapes.",
        [
            note(f"{ctx.probe.path_counts[n]} drawn paths.", "probe:paths", page_number=n)
            for n in pages
        ],
        inferred=True,
    )


@rule(
    "OCR-001",
    C.OCR,
    "Text does not depend on OCR",
    can="w",
    cause=SCANNED,
    limits="The accuracy of OCR text was never measured in this project.",
)
def ocr(ctx: Context) -> Finding:
    """The state of text recognition for pages that need it."""
    status = ctx.document.ocr
    waiting = len(status.pages_requiring_ocr)
    if status.state is OCRState.NOT_REQUIRED or not waiting:
        return skip("No page needs OCR.")
    if status.state in (OCRState.DISABLED, OCRState.UNAVAILABLE, OCRState.NOT_SUPPORTED):
        return Finding(
            RuleOutcome.NOT_EVALUATED,
            f"{waiting} page(s) have pictures that may hold text. OCR is {status.state.value}.",
            requires=(Requirement.OCR,),
        )
    if not status.pages_processed:
        return unknown(f"OCR ended with `{status.state.value}`.", Requirement.OCR)
    if not any(b.source is TextSource.OCR for b in ctx.document.blocks):
        return ok("OCR found no text in the pictures.")
    left = waiting - len(status.pages_processed)
    confidence = status.mean_confidence
    return warn(
        f"{len(status.pages_processed)} page(s) were read with OCR"
        + (f", {left} were not." if left > 0 else "."),
        [
            note(
                "Text recognised from a picture"
                + (f"; mean engine confidence {confidence:.2f}." if confidence else "."),
                "parser:ocr",
                page_number=n,
            )
            for n in status.pages_processed
        ],
    )
