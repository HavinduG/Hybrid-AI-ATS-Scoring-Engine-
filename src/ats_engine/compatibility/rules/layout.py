"""Layout, reading order, tables, headers and footers."""

from __future__ import annotations

from itertools import islice, pairwise
from typing import Final

from ats_engine.compatibility.context import (
    WORD_RE,
    Context,
    Finding,
    compact,
    fail,
    inside,
    note,
    ok,
    skip,
    unknown,
    warn,
)
from ats_engine.compatibility.registry import rule
from ats_engine.domain.compatibility import CompatibilityCategory as C
from ats_engine.domain.cv import CVSectionType
from ats_engine.domain.document import StructuralElement, TextBlock
from ats_engine.extraction.contact import EMAIL_RE, PHONE_RE, URL_RE
from ats_engine.extraction.sections import lookup_heading

ORDER: Final = "column_order"


# ---------------------------------------------------------------------- layout
@rule(
    "LYT-001",
    C.LAYOUT,
    "Columns were separated",
    limits="Descriptive: the order inside the columns is judged by ORD-001 and ORD-003.",
)
def columns(ctx: Context) -> Finding:
    """The number of columns. Several columns are not a problem in themselves."""
    count = ctx.document.layout.max_column_count or 1
    if count < 2:
        return ok("No separate columns were found.")
    return ok(f"Up to {count} columns were found.")


def places(ctx: Context) -> list[tuple[TextBlock, bool, bool]]:
    """(block, completely inside its page, partly visible)"""
    sizes = {p.page_number: (p.width, p.height) for p in ctx.document.pages}
    out = []
    for b in ctx.document.blocks:
        if b.bbox is None or b.page_number not in sizes:
            continue
        width, height = sizes[b.page_number]
        parts = [
            inside(box, width, height, ctx.limits.page_edge_tolerance)
            for box in ([line.bbox for line in b.lines if line.bbox] or [b.bbox])
        ]
        out.append((b, all(w for w, _ in parts), any(v for _, v in parts)))
    return out


@rule(
    "LYT-002",
    C.LAYOUT,
    "Text lies inside the page",
    can="w",
    cause="page_edge",
    limits="Text hidden by a clipping path inside the page is not detected.",
)
def clipped(ctx: Context) -> Finding:
    """Lines that cross the page edge."""
    hits = [b for b, whole, visible in places(ctx) if visible and not whole]
    if not hits:
        return ok("No line crosses the page edge.")
    return warn(
        f"{len(hits)} text block(s) cross the page edge.",
        [ctx.block(b, "The text runs over the page edge.", "parser:bbox") for b in hits],
    )


@rule(
    "LYT-003",
    C.LAYOUT,
    "Text does not overlap",
    can="w",
    cause="overlapping_text",
    limits="Letter outlines are compared as boxes. Whether the text is garbled depends on the "
    "software, and text under a later shape or picture is not seen.",
    version="1.1.0",
)
def overlap(ctx: Context) -> Finding:
    """Letters of different texts that cover each other.

    Normal typography is not counted: kerning, accents, bold text drawn twice, raised numbers,
    slanted or very large background text and the invisible layer of a scan."""
    found = ctx.layout("LAY-060")
    pairs = [e.snippet.split(" / ") for f in found for e in f.evidence]
    doubled = bool(pairs) and all(len(p) == 2 and p[0] == p[1] for p in pairs)
    if ctx.probe.available and not doubled:
        hits = [o for o in ctx.probe.overlaps if o.letters >= ctx.limits.overlap_min_letters]
        if hits:
            return warn(
                "Letters of different texts cover each other.",
                [
                    note(
                        f"{o.letters} pairs of letters; up to {o.share:.0%} of one is covered.",
                        "probe:letters",
                        page_number=o.page_number,
                        bbox=o.bbox,
                    )
                    for o in hits
                ],
            )
        if ctx.probe.overlap_unchecked:
            return unknown(f"Too many letters on page(s) {ctx.probe.overlap_unchecked}.")
        return ok("No letters of different texts cover each other.")
    if not found:
        return ok("No overlapping words.")
    return warn(
        "Words are drawn over each other.",
        [
            note("Word boxes cover each other.", "parser:LAY-060", page_number=n)
            for f in found
            for n in f.page_numbers
        ],
        root_cause="duplicate_text" if doubled else None,
    )


# ---------------------------------------------------------------------- reading order
def _switches(ctx: Context) -> list[TextBlock]:
    """Long body blocks that follow a block from the other side of the page."""
    out = []
    for page in ctx.document.pages:
        long = [
            b
            for b in ctx.body
            if b.page_number == page.page_number
            and b.structural_element is StructuralElement.BODY
            and len(b.normalized_text) >= ctx.limits.interleaved_min_chars
        ]
        here = [
            b
            for a, b in pairwise(long)
            if a.bbox and b.bbox and (a.bbox.x1 <= b.bbox.x0 or b.bbox.x1 <= a.bbox.x0)
        ]
        if len(here) >= ctx.limits.interleaved_min_switches:
            out += here
    return out


@rule(
    "ORD-001",
    C.READING_ORDER,
    "Reading order is clear",
    can="wf",
    cause=ORDER,
    limits="Without a reference text the order is checked for consistency, not measured.",
)
def order_clear(ctx: Context) -> Finding:
    """Long passages read alternately from both sides, and regions without a clear gutter."""
    switches = _switches(ctx)
    if switches:
        return fail(
            "Passages from two sides of the page are mixed: the reading order changes sides "
            f"{len(switches)} times.",
            [
                ctx.block(b, "The passage before this one is on the other side.", "parser:order")
                for b in switches
            ],
        )
    by_id = {b.block_id: b for b in ctx.document.blocks}
    unclear = [by_id[i] for f in ctx.layout("LAY-002") for i in f.block_ids if i in by_id]
    if unclear:
        return warn(
            "Some text lies side by side without a clear space between the columns.",
            [
                ctx.block(b, "Its place in the order is uncertain.", "parser:LAY-002")
                for b in unclear
            ],
            inferred=True,
        )
    return ok("No sign of mixed columns.")


@rule(
    "ORD-002",
    C.READING_ORDER,
    "File stores the text in reading order",
    can="w",
    cause="stored_order",
    limits="Compared with the order that this engine derived, which is not a reference.",
)
def stored_order(ctx: Context) -> Finding:
    """The sequence in the file against the sequence on the page."""
    raw = compact(ctx.document.raw_text)
    placed: list[tuple[int, TextBlock]] = []
    for b in ctx.body:
        key = compact(b.raw_text)[:24]
        at = raw.find(key) if len(key) >= 8 else -1
        if at >= 0 and raw.find(key, at + 1) < 0:
            placed.append((at, b))
    if len(placed) < 5:
        return unknown("Too few passages could be located in the stored text.")
    back = [b for (x, _), (y, b) in pairwise(placed) if y < x]
    share = len(back) / (len(placed) - 1)
    t = ctx.limits
    if len(back) < t.stored_order_min_count or share < t.stored_order_max_share:
        return ok("The stored sequence agrees with the reading order.")
    return warn(
        f"{len(back)} of {len(placed)} passages are stored before the passage that a reader "
        "sees first.",
        [
            ctx.block(b, "Stored earlier than the passage before it.", "parser:raw_text")
            for b in back
        ],
    )


def _is_joined(line: str, raw: str, distance: int) -> bool:
    """Both halves of the line exist in the file, but far from each other."""
    words = line.split()
    if len(words) < 4:
        return False
    for i in range(1, len(words)):
        left, right = "".join(words[:i]), "".join(words[i:])
        if min(len(left), len(right)) < 8:
            continue
        a, b = raw.find(left), raw.find(right)
        gap = b - (a + len(left)) if b > a else a - (b + len(right))
        if a >= 0 and b >= 0 and gap >= distance:
            return True
    return False


@rule(
    "ORD-003",
    C.READING_ORDER,
    "Lines of different columns are separate",
    can="wf",
    cause=ORDER,
    limits="Not detected when the file itself stores both columns line by line.",
)
def merged_lines(ctx: Context) -> Finding:
    """Extracted lines whose two halves are stored far apart in the file."""
    raw = compact(ctx.document.raw_text)
    distance = ctx.limits.merged_line_min_distance
    odd = ((b, x.text) for b in ctx.body for x in b.lines if compact(x.text) not in raw)
    # shortcut: the first 300 such lines, more if CVs of many pages ever need the exact number
    hits = [b for b, line in islice(odd, 300) if _is_joined(line, raw, distance)]
    if not hits:
        return ok("No line joins two separate texts.")
    unique = {b.block_id: b for b in hits}.values()
    evidence = [
        ctx.block(b, "A line joins two texts that the file stores apart.", "parser:raw_text")
        for b in unique
    ]
    message = f"{len(hits)} line(s) join text from two places."
    if len(hits) >= ctx.limits.merged_line_min_count:
        return fail(message, evidence)
    return warn(message, evidence, inferred=True)


# ---------------------------------------------------------------------- tables
@rule(
    "TAB-001",
    C.TABLES,
    "Table text is readable",
    can="f",
    cause="table_text",
    limits="PDF: only tables with ruling lines are recognised as tables.",
)
def table_text(ctx: Context) -> Finding:
    """Whether the text of every cell is part of the extracted text."""
    tables = ctx.document.tables
    if not tables:
        return skip("No tables were found.")
    text = compact(ctx.document.reading_order_text)
    lost = [
        (t, c)
        for t in tables
        for c in t.cells
        if any(compact(part) not in text for part in c.text.split("\n"))
    ]
    if lost:
        return fail(
            f"The text of {len(lost)} table cell(s) is missing.",
            [
                note(
                    f"Cell in row {c.row + 1}, column {c.column + 1}.",
                    "parser:tables",
                    table_id=t.table_id,
                    page_number=t.page_number,
                )
                for t, c in lost
            ],
        )
    return ok(f"The text of all cells in {len(tables)} table(s) was read.")


@rule("TAB-002", C.TABLES, "No tables inside tables", can="w", cause="nested_tables")
def nested_tables(ctx: Context) -> Finding:
    """Tables within table cells that hold text."""
    if not ctx.document.tables:
        return skip("No tables were found.")
    nested = [
        t
        for t in ctx.document.tables
        if t.nesting_level > 0 and any(c.text.strip() for c in t.cells)
    ]
    if not nested:
        return ok("No table lies inside another one.")
    return warn(
        f"{len(nested)} table(s) lie inside another table.",
        [
            note(f"Nested at level {t.nesting_level}.", "parser:LAY-021", table_id=t.table_id)
            for t in nested
        ],
    )


# ---------------------------------------------------------------------- headers and footers
@rule(
    "HDR-001",
    C.HEADER_FOOTER,
    "Contact details are in the main body",
    can="w",
    cause="content_in_header",
    limits="PDF: a header is only recognised when it repeats on several pages.",
)
def contact_in_header(ctx: Context) -> Finding:
    """E-mail addresses and phone numbers that appear only in headers or footers."""
    contact = ctx.cv.contact
    values = {"e-mail address": contact.emails, "phone number": contact.phones} if contact else {}
    if not any(values.values()):
        return skip("No e-mail address or phone number was found.")
    running = {b.block_id for b in ctx.running}
    evidence, kinds = [], []
    for kind, items in values.items():
        holders = [[b for b in ctx.document.blocks if v in b.normalized_text] for v in items]
        only = [h for h in holders if h and all(b.block_id in running for b in h)]
        if items and len(only) == len(items):
            kinds.append(kind)
            evidence += [
                ctx.block(h[0], f"The {kind} is only here.", "extraction:contact") for h in only
            ]
    if not evidence:
        return ok("Contact details are in the main body.")
    return warn(f"Only in the header or footer: {' and '.join(kinds)}.", evidence)


@rule(
    "HDR-002",
    C.HEADER_FOOTER,
    "Headers and footers hold no CV content",
    can="w",
    cause="content_in_header",
)
def content_in_header(ctx: Context) -> Finding:
    """Section headings or longer text in headers and footers."""
    if not ctx.running:
        return skip("There is no header or footer text.")
    minor = {CVSectionType.REFERENCES, CVSectionType.CONTACT}
    headings = [
        b for b in ctx.running if (h := lookup_heading(b.normalized_text)) and h[0] not in minor
    ]
    plain = [
        b
        for b in ctx.running
        if not any(p.search(b.normalized_text) for p in (EMAIL_RE, PHONE_RE, URL_RE))
    ]
    words = sum(len(WORD_RE.findall(b.normalized_text)) for b in plain)
    if not headings and words < ctx.limits.header_content_min_words:
        return ok("Headers and footers hold only short or contact text.")
    return warn(
        f"Headers or footers hold CV content ({words} words, {len(headings)} section heading(s)).",
        [ctx.block(b, "Text in a header or footer.", "parser:LAY-040") for b in headings or plain],
    )
