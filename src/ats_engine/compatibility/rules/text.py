"""Machine-readable text and OCR."""

from __future__ import annotations

from ats_engine.compatibility.context import (
    NO_TEXT,
    OUTLINES,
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


@rule(
    "TEXT-001",
    C.TEXT,
    "Document has machine-readable text",
    can="f",
    cause=NO_TEXT,
    limits="Uses the parser's minimum of characters for the whole document.",
    version="1.1.0",
)
def readable_text(ctx: Context) -> Finding:
    """Whether the document as a whole yields text."""
    doc = ctx.document
    count = doc.completeness.native_char_count + doc.completeness.ocr_char_count
    if ctx.has_text:
        return ok(f"{count} characters were read.")
    cause = SCANNED if ctx.scanned_pages else OUTLINES if ctx.outline_pages else NO_TEXT
    return fail(
        "Almost no text could be read from the document.",
        [note(f"{count} characters in the document, {len(doc.images)} picture(s).", "parser")],
        root_cause=cause,
    )


@rule(
    "TEXT-002",
    C.TEXT,
    "No page is a picture of text",
    can="f",
    cause=SCANNED,
    limits="Rows of marks are counted, nothing is recognised. Handwriting, sideways pages and "
    "scans with very few lines stay unknown.",
    version="1.1.0",
)
def scanned_pages(ctx: Context) -> Finding:
    """Pages without text whose picture shows lines of text. Other pictures stay unknown."""
    scanned = [p for p in ctx.document.pages if p.classification is PageContentClass.SCANNED]
    unread = [p for p in scanned if not p.ocr_applied]
    if not scanned:
        return ok("No page consists of a picture without text.")
    if not unread:
        return ok(f"{len(scanned)} scanned page(s) were read with OCR; see OCR-001.")
    unread = [p for p in unread if p.page_number in ctx.scanned_pages]
    if not unread:
        return unknown(
            f"Page(s) {ctx.picture_pages} are pictures without text, such as a photo, a chart or "
            "an unclear scan. Whether they hold text is not known.",
            Requirement.OCR,
            Requirement.MANUAL_REVIEW,
        )
    return fail(
        f"{len(unread)} of {len(ctx.document.pages)} page(s) are pictures of text that cannot be "
        "read.",
        [
            note(
                f"{p.native_char_count} characters; pictures cover {p.image_coverage:.0%}, "
                f"with {ctx.probe.picture_text[p.page_number].rows} rows like lines of text.",
                "probe:picture",
                page_number=p.page_number,
            )
            for p in unread
        ],
    )


@rule(
    "TEXT-003",
    C.TEXT,
    "Text is not stored as drawings",
    can="w",
    cause=OUTLINES,
    limits="Rows of shapes are counted, nothing is recognised.",
    version="1.1.0",
)
def outlines(ctx: Context) -> Finding:
    """Pages without text whose drawn shapes stand in rows like lines of text."""
    pages = ctx.outline_pages
    if not pages and ctx.drawing_pages:
        return unknown(
            f"Page(s) {ctx.drawing_pages} hold a drawing and no text. Whether it shows words is "
            "not known.",
            Requirement.MANUAL_REVIEW,
        )
    if not pages:
        return ok("No page consists of drawn shapes without text.")
    return warn(
        f"{len(pages)} page(s) have no text, but drawn shapes in rows. Letters were probably "
        "converted to shapes.",
        [
            note(
                f"{ctx.probe.path_counts[n]} drawn paths; {ctx.probe.picture_text[n].rows} or more "
                "rows like lines of text.",
                "probe:paths",
                page_number=n,
            )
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
