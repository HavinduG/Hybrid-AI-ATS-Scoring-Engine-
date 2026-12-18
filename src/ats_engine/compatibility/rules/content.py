"""Graphics, typography, hidden text and integrity of the extracted text."""

from __future__ import annotations

import re
from itertools import pairwise
from typing import Final

from ats_engine.compatibility.context import (
    SCANNED,
    WORD_RE,
    Context,
    Finding,
    compact,
    fail,
    note,
    ok,
    skip,
    text_layer_pages,
    unknown,
    warn,
)
from ats_engine.compatibility.registry import rule
from ats_engine.compatibility.rules.layout import places
from ats_engine.domain.compatibility import CompatibilityCategory as C
from ats_engine.domain.compatibility import CompatibilityEvidence, Requirement
from ats_engine.domain.document import PageContentClass, StructuralElement
from ats_engine.extraction.contact import EMAIL_RE, PHONE_RE, URL_RE
from ats_engine.extraction.sections import lookup_heading


# ---------------------------------------------------------------------- graphics
@rule(
    "GRA-001",
    C.GRAPHICS,
    "No large picture that may hold text",
    limits="Text in small pictures, such as logos, is not read either.",
    version="1.1.0",
)
def large_pictures(ctx: Context) -> Finding:
    """Pictures that are large enough to replace text. Photos and logos are below the limit."""
    doc = ctx.document
    if ctx.unread_pages:
        return unknown(
            "Whole pages are pictures; see TEXT-002.",
            Requirement.OCR,
            blocked_by=SCANNED if ctx.scanned_pages else None,
        )
    layered = text_layer_pages(ctx)
    if doc.pages:
        mixed = [p.page_number for p in doc.pages if p.classification is PageContentClass.MIXED]
        if open_pages := [n for n in mixed if n not in layered]:
            return unknown(
                f"A large picture on page(s) {open_pages} may hold text. It was not read.",
                Requirement.OCR,
                Requirement.MANUAL_REVIEW,
            )
    elif doc.images:
        ratio = ctx.probe.largest_image_ratio
        if ratio is None:
            return unknown("The size of the pictures is not known.", Requirement.MANUAL_REVIEW)
        if ratio >= ctx.limits.large_image_ratio:
            return unknown(
                f"A picture covers {ratio:.0%} of a page. Whether it holds text is not known.",
                Requirement.MANUAL_REVIEW,
            )
    if layered:
        return ok("The large picture is a scan with a text layer.")
    return ok("No picture is large enough to replace page content.")


@rule(
    "GRA-002",
    C.GRAPHICS,
    "Important text is outside text boxes",
    can="w",
    cause="text_boxes",
    limits="The position of a text box on the page is not known.",
)
def text_boxes(ctx: Context) -> Finding:
    """Section headings, contact details or much of the text inside text boxes."""
    boxes = [b for b in ctx.document.blocks if b.structural_element is StructuralElement.TEXT_BOX]
    if not boxes:
        return skip("There is no text in text boxes.")
    share = sum(len(WORD_RE.findall(b.normalized_text)) for b in boxes) / max(1, len(ctx.words))
    key = [
        b
        for b in boxes
        if lookup_heading(b.normalized_text)
        or any(p.search(b.normalized_text) for p in (EMAIL_RE, PHONE_RE))
    ]
    if not key and share < ctx.limits.text_box_min_share:
        return ok("Text boxes hold only a small part of the text, and it was read.")
    return warn(
        f"Text boxes hold {share:.0%} of the words"
        + (", including section headings or contact details." if key else "."),
        [ctx.block(b, "Text in a text box.", "parser:LAY-030") for b in key or boxes],
    )


def _unread(ctx: Context, *kinds: str) -> list[CompatibilityEvidence]:
    return [
        note(f"{kind}: {count} characters that were not extracted.", "probe:parts")
        for kind, count in ctx.probe.unread_parts.items()
        if kind in kinds
    ]


@rule(
    "GRA-003",
    C.GRAPHICS,
    "Diagrams hold no unread text",
    can="f",
    cause="text_in_graphics",
    limits="Whether the same information also stands in the text is not checked.",
)
def diagrams(ctx: Context) -> Finding:
    """Text stored in SmartArt, charts or WordArt, which the document reader does not return."""
    lost = _unread(ctx, "SmartArt diagrams", "charts", "WordArt")
    if lost:
        return fail("Text inside graphics was not extracted.", lost)
    if any(
        e.startswith(("charts", "SmartArt")) for e in ctx.document.completeness.unsupported_elements
    ):
        return unknown("A diagram was found, but no text in it.", Requirement.MANUAL_REVIEW)
    return ok("No diagrams with text.")


@rule("GRA-004", C.GRAPHICS, "No embedded objects")
def embedded(ctx: Context) -> Finding:
    """Embedded files and imported parts. They are never opened."""
    found = [
        e
        for e in ctx.document.completeness.unsupported_elements
        if e.startswith(("embedded", "altChunk"))
    ]
    if found:
        return unknown(
            f"The content of these elements was not read: {'; '.join(found)}.",
            Requirement.MANUAL_REVIEW,
        )
    return ok("No embedded objects.")


# ---------------------------------------------------------------------- typography
# Private-use characters have no meaning without their font. Next to a letter they stand for
# a lost letter; alone they are icons, which carry no text.
_LOST_RE: Final = re.compile(
    r"(?<=[^\W\d_])[\ufffd\ue000-\uf8ff]|[\ufffd\ue000-\uf8ff](?=[^\W\d_])|\ufffd{2,}"
)
# UTF-8 text that was read as Windows-1252, for example C3 A9 for an e with acute accent.
_MOJIBAKE_RE: Final = re.compile(
    r"\u00c3[\u0080-\u00bf]|\u00c2[\u00a1-\u00bf]|\u00e2\u20ac[\u0080-\u2122]?"
)
_SPACED_RE: Final = re.compile(r"(?<![^\W_])(?:[^\W\d_] ){3,}[^\W\d_](?![^\W_])")
_JOINER_RE: Final = re.compile(
    r"[\ufb00-\ufb06]|(?<=[^\W\d_])[\u200b\u200c\u200d\u2060\ufeff\u00ad](?=[^\W\d_])"
)
_LATIN_RUN_RE: Final = re.compile(r"[A-Za-zÀ-ɏ]+")
CHARS: Final = "extraction:characters"


def _matches(ctx: Context, pattern: re.Pattern[str], what: str) -> list[CompatibilityEvidence]:
    """One piece of evidence per block, with some context around the first match."""
    out = []
    for b in ctx.document.blocks:
        text = b.normalized_text
        if m := pattern.search(text):
            start = text.rfind(" ", 0, max(0, m.start() - 15)) + 1
            end = text.find(" ", m.end() + 15)
            end = len(text) if end < 0 else end
            out.append(ctx.span(b.norm_start + start, b.norm_start + end, what, CHARS))
    return out


@rule(
    "TYP-001",
    C.TYPOGRAPHY,
    "Every letter has a character code",
    can="f",
    cause="unmapped_text",
    limits="A wrong but valid character cannot be recognised.",
)
def unmapped(ctx: Context) -> Finding:
    """Replacement and private-use characters in place of letters. Icons are ignored."""
    found = _matches(ctx, _LOST_RE, "A letter could not be read.")
    if not found:
        return ok("No letter was lost.")
    total = len(_LOST_RE.findall(ctx.document.normalized_text))
    return fail(f"{total} place(s) have characters without a known meaning.", found)


@rule("TYP-002", C.TYPOGRAPHY, "Characters were decoded correctly", can="f", cause="wrong_encoding")
def mojibake(ctx: Context) -> Finding:
    """Sequences that are typical for text stored in the wrong encoding."""
    found = _matches(ctx, _MOJIBAKE_RE, "Typical sign of a wrong encoding.")
    return fail("Text was stored in a wrong encoding.", found) if found else ok("No such signs.")


@rule("TYP-003", C.TYPOGRAPHY, "Words are not spaced out", can="f", cause="letter_spacing")
def letter_spacing(ctx: Context) -> Finding:
    """Words that are read as single letters, such as "S K I L L S"."""
    found = _matches(ctx, _SPACED_RE, "Read as separate letters.")
    if not found:
        return ok("No word is read as separate letters.")
    return fail(f"{len(found)} passage(s) are read as separate letters.", found)


@rule(
    "TYP-004",
    C.TYPOGRAPHY,
    "Words are separated",
    can="f",
    cause="missing_spaces",
    limits="Latin script only. Some languages have very long words.",
)
def missing_spaces(ctx: Context) -> Finding:
    """Several very long letter sequences that are no address or link."""
    size = ctx.limits.long_token_letters
    hits = []
    for b in ctx.document.blocks:
        text = URL_RE.sub(lambda m: " " * len(m[0]), b.normalized_text)
        text = EMAIL_RE.sub(lambda m: " " * len(m[0]), text)
        hits += [(b, m) for m in _LATIN_RUN_RE.finditer(text) if len(m[0]) >= size]
    if len(hits) < ctx.limits.long_token_min_count:
        return ok("No sign of missing spaces.")
    return fail(
        f"{len(hits)} letter sequences have {size} or more letters without a space.",
        [
            ctx.span(b.norm_start + m.start(), b.norm_start + m.end(), "Several words?", CHARS)
            for b, m in hits
        ],
    )


@rule(
    "TYP-005",
    C.TYPOGRAPHY,
    "No joined or invisible characters in words",
    can="w",
    cause="special_characters",
    limits="This engine replaces them; other software may not.",
)
def special_characters(ctx: Context) -> Finding:
    """Ligature characters, zero-width characters and optional hyphens inside words."""
    hits = [b for b in ctx.document.blocks if _JOINER_RE.search(b.raw_text)]
    if not hits:
        return ok("No such characters.")
    return warn(
        f"{len(hits)} passage(s) have joined or invisible characters inside words.",
        [
            ctx.block(b, "The stored text differs from the visible word.", "parser:raw_text")
            for b in hits
        ],
    )


@rule(
    "TYP-006",
    C.TYPOGRAPHY,
    "Words are not broken into pieces",
    can="f",
    cause="broken_words",
    limits="Pieces of two or more letters are not recognised.",
)
def broken_words(ctx: Context) -> Finding:
    """A high share of single letters outside spaced-out words."""
    if len(ctx.words) < ctx.limits.min_words_for_structure:
        return unknown("There is too little text to judge.")
    words = WORD_RE.findall(_SPACED_RE.sub(" ", ctx.document.normalized_text))
    single = sum(len(w) == 1 and w not in "aAIC" for w in words)
    share = single / max(1, len(words))
    if share < ctx.limits.single_letter_share:
        return ok("The share of single letters is normal.")
    return fail(
        f"{share:.0%} of the words are single letters.",
        [note(f"{single} single letters in {len(words)} words.", CHARS)],
    )


# ---------------------------------------------------------------------- hidden text
_FILLS: Final = "Solid fills only. Text over pictures, inside shapes or nested forms is not judged."


def _colours_unknown(ctx: Context) -> str | None:
    if ctx.probe.nested_text_pages:
        return "Some text lies in nested forms, where colours are not checked."
    if ctx.probe.unknown_background:
        return (
            "The background of some text is not known: a picture, gradient, shape or table style."
        )
    return None


@rule(
    "HID-001",
    C.HIDDEN_TEXT,
    "No invisible text",
    can="w",
    cause="hidden_text",
    limits=_FILLS,
    version="1.1.0",
)
def invisible(ctx: Context) -> Finding:
    """Text that is marked invisible or has the colour of its background.

    The invisible text layer of a scanned page is normal and passes."""
    kinds = {
        "invisible": "The text is marked as invisible.",
        "same_colour": "The text has the colour of its background.",
    }
    layered = text_layer_pages(ctx)
    items = [i for i in ctx.probe.items if i.kind in kinds and i.page_number not in layered]
    if sum(len(compact(i.text)) for i in items) >= ctx.limits.min_hidden_chars:
        words = [w.lower() for i in items for w in WORD_RE.findall(i.text)]
        return warn(
            f"Text that a reader cannot see: {len(words)} word(s), {len(set(words))} different. "
            "The reason is not known.",
            [ctx.item(i, kinds[i.kind], f"probe:{i.kind}") for i in items],
        )
    if reason := _colours_unknown(ctx):
        return unknown(reason, Requirement.RENDERING)
    if layered:
        return ok("The invisible text is the text layer of a scan.")
    return ok("No invisible text was found.")


@rule("HID-002", C.HIDDEN_TEXT, "No text outside the page", can="w", cause="hidden_text")
def off_page(ctx: Context) -> Finding:
    """Text that lies completely outside the visible page."""
    hits = [b for b, _, visible in places(ctx) if not visible]
    if sum(len(compact(b.raw_text)) for b in hits) < ctx.limits.min_hidden_chars:
        return ok("No text outside the page.")
    return warn(
        f"{len(hits)} text block(s) lie outside the page.",
        [ctx.block(b, "The text is outside the page.", "parser:bbox") for b in hits],
    )


@rule(
    "HID-003",
    C.HIDDEN_TEXT,
    "No extremely small text",
    can="w",
    cause="hidden_text",
    limits="DOCX: run and style settings, without inheritance between styles.",
)
def tiny(ctx: Context) -> Finding:
    """Text below the configured size."""
    size = ctx.limits.tiny_font_size
    small = [b for b in ctx.document.blocks if b.font and b.font.size and b.font.size < size]
    items = [i for i in ctx.probe.items if i.kind == "tiny"]
    count = sum(len(compact(b.raw_text)) for b in small) + sum(len(compact(i.text)) for i in items)
    if count < ctx.limits.min_hidden_chars:
        return ok("No extremely small text.")
    what = f"The text is smaller than {size:g} points."
    return warn(
        f"{count} characters are smaller than {size:g} points.",
        [ctx.block(b, what, "parser:font") for b in small]
        + [ctx.item(i, what, "probe:tiny") for i in items],
    )


@rule(
    "HID-004",
    C.HIDDEN_TEXT,
    "Text stands out from its background",
    can="w",
    cause="low_contrast",
    limits=_FILLS,
    version="1.1.0",
)
def low_contrast(ctx: Context) -> Finding:
    """Very pale text. This concerns people, printing and OCR, not text extraction."""
    items = [i for i in ctx.probe.items if i.kind == "low_contrast"]
    if sum(len(compact(i.text)) for i in items) < ctx.limits.min_hidden_chars:
        if reason := _colours_unknown(ctx):
            return unknown(reason, Requirement.RENDERING)
        return ok("No very pale text was found.")
    return warn(
        f"{len(items)} passage(s) are very pale.",
        [ctx.item(i, f"Contrast ratio {i.contrast}.", "probe:low_contrast") for i in items],
    )


# ---------------------------------------------------------------------- integrity
@rule("INT-001", C.INTEGRITY, "Text is stored once", can="wf", cause="duplicate_text")
def duplicate_layer(ctx: Context) -> Finding:
    """A second copy of the text at the same place."""
    words = [w.lower() for w in ctx.words]
    twice = sum(a == b and len(a) > 2 for a, b in pairwise(words))
    if twice / max(1, len(words)) >= ctx.limits.repeated_word_share:
        return fail(
            f"{twice} words are read twice in a row.",
            [note(f"{twice} repeated words in {len(words)}.", CHARS)],
        )
    read = len(compact(ctx.document.reading_order_text))
    stored = len(compact(ctx.document.raw_text))
    if stored >= ctx.limits.duplicate_layer_ratio * max(1, read):
        return warn(
            "The file holds much of its text twice at the same place. The copy was ignored here.",
            [note(f"{stored} characters stored, {read} read.", "parser:raw_text")],
        )
    return ok("The text is stored once.")


@rule(
    "INT-002",
    C.INTEGRITY,
    "No repeated passages",
    can="w",
    cause="repeated_content",
    limits="Only exact repeats. Repeated headers and footers are normal and ignored.",
)
def repeated(ctx: Context) -> Finding:
    """Long passages that occur more than once, for example a copied page."""
    seen: set[str] = set()
    copies = []
    for b in ctx.body:
        if len(b.normalized_text) >= ctx.limits.repeated_block_min_chars:
            if b.normalized_text in seen:
                copies.append(b)
            seen.add(b.normalized_text)
    if len(copies) < ctx.limits.repeated_block_min_count:
        return ok("No group of passages is repeated.")
    return warn(
        f"{len(copies)} long passages repeat earlier ones.",
        [ctx.block(b, "The same passage stands earlier.", "extraction") for b in copies],
    )


@rule("INT-003", C.INTEGRITY, "Notes hold no unread text", can="f", cause="text_in_notes")
def notes(ctx: Context) -> Finding:
    """Footnotes and endnotes, which the document reader does not return."""
    lost = _unread(ctx, "footnotes or endnotes")
    if lost:
        return fail("The text of footnotes or endnotes was not extracted.", lost)
    return ok("No footnotes or endnotes with text.")
