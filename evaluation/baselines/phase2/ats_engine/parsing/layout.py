"""Layout analysis: reading-order reconstruction and diagnostic findings.

PDF (geometry available)
    Per page, running headers are placed first and running footers last. Body blocks
    are ordered by a recursive XY-cut:

    1. **Vertical cut first.** If a whitespace gutter of at least ``min_column_gap``
       runs through the whole region, the region is split into columns, read left
       to right.
    2. Otherwise **horizontal cut** into bands. Adjacent bands that share an
       interior gutter are merged back together. This keeps a two-column section in
       one piece even when its paragraphs happen to line up. It also handles a column
       that is longer than its neighbour, and a full-width heading followed by
       columns. The merged groups are then ordered recursively.
    3. **Row layouts** (short single-line items aligned with lines on the other side,
       right-aligned or date-like, such as "Software Engineer ...... 2019 - 2022") are
       not treated as columns. They are read row by row.
    4. Ruled tables are ordered as one unit, with cells in row-major order.

DOCX (no geometry)
    The document order from the XML walk is the reading order (Word flows section
    columns sequentially). Only structural findings are produced.

All findings are diagnostic only. Nothing here changes a score.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.document import (
    BlockType,
    BoundingBox,
    ExtractedDocument,
    FindingCategory,
    ImageClassification,
    LayoutFinding,
    LayoutSummary,
    LayoutType,
    PageContentClass,
    PageMetrics,
    RawBlock,
    Severity,
    StructuralElement,
)
from ats_engine.domain.evidence import Evidence, EvidenceOrigin
from ats_engine.domain.parsing import LayoutAnalysis, PageClassification
from ats_engine.interfaces.parsing import LayoutAnalyzer, ScannedPageDetector
from ats_engine.parsing.config import ParsingConfig

ANALYZER_NAME: Final = "xy-cut-layout-analyzer"
ANALYZER_VERSION: Final = "1.1.0"
DETECTOR_NAME: Final = "page-content-detector"
DETECTOR_VERSION: Final = "1.0.0"

_YEAR_RE: Final = re.compile(r"\b(19|20)\d{2}\b|\bpresent\b|\bcurrent\b|\bnow\b", re.IGNORECASE)
_CONTACT_RE: Final = re.compile(
    r"[\w.+\-]+@[\w\-]+\.[\w.\-]+|\+?\d[\d\s().\-]{6,}\d|linkedin|github", re.IGNORECASE
)
_EPS: Final = 0.5


def _snippet(text: str, limit: int = 100) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass
class _Unit:
    """A block, or a whole table (cells in row-major order), placed as one rectangle."""

    blocks: list[RawBlock]
    x0: float
    top: float
    x1: float
    bottom: float
    lines: int = 1
    text: str = ""
    column: int = 0

    @classmethod
    def of(cls, block: RawBlock) -> _Unit:
        b = block.bbox
        if b is None:  # callers only pass blocks with geometry
            raise ValueError("block has no bounding box")
        return cls([block], b.x0, b.top, b.x1, b.bottom, max(1, len(block.lines)), block.text)


@dataclass
class _PageResult:
    order: list[RawBlock] = field(default_factory=list)
    columns: int = 1
    row_layout: bool = False
    ambiguous: list[str] = field(default_factory=list)
    column_of: dict[str, int] = field(default_factory=dict)


class XYCutLayoutAnalyzer(LayoutAnalyzer):
    def __init__(self, config: ParsingConfig) -> None:
        self._min_gap = config.pdf.min_column_gap
        self._layout = config.layout
        self._scan = config.scanned_detection

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=ANALYZER_NAME, version=ANALYZER_VERSION)

    # ------------------------------------------------------------------ entry

    def analyze(self, document: ExtractedDocument) -> LayoutAnalysis:
        geometric = any(b.bbox is not None for b in document.blocks)
        if geometric:
            return self._analyze_pdf(document)
        return self._analyze_sequential(document)

    # ------------------------------------------------------------------ PDF

    def _analyze_pdf(self, document: ExtractedDocument) -> LayoutAnalysis:
        findings = list(document.findings)
        order: list[str] = []
        column_index: dict[str, int] = {}
        page_columns: dict[int, int] = {}
        multi_pages: list[int] = []
        row_pages: list[int] = []
        ambiguous: dict[int, list[str]] = {}
        tables = {t.table_id: t for t in document.tables}

        pages = sorted({b.page_number or 0 for b in document.blocks})
        for page_number in pages:
            page_blocks = [b for b in document.blocks if (b.page_number or 0) == page_number]
            result = self._order_page(page_blocks, tables)
            order.extend(b.block_id for b in result.order)
            column_index.update(result.column_of)
            page_columns[page_number] = result.columns
            if result.columns > 1:
                multi_pages.append(page_number)
            if result.row_layout:
                row_pages.append(page_number)
            if result.ambiguous:
                ambiguous[page_number] = result.ambiguous
        for p in document.pages:
            page_columns.setdefault(p.page_number, 0)

        by_id = {b.block_id: b for b in document.blocks}
        if multi_pages:
            cols = max(page_columns.values())
            findings.append(
                LayoutFinding(
                    rule_id="LAY-001",
                    category=FindingCategory.COLUMNS,
                    severity=Severity.INFO,
                    explanation=(
                        f"Multi-column layout detected (up to {cols} columns). Text was "
                        "re-ordered column by column. This is diagnostic only: a multi-column "
                        "CV is not penalised when its text is extracted correctly."
                    ),
                    page_numbers=multi_pages,
                    confidence=0.85,
                    limitations=(
                        "Columns are found from whitespace gutters; columns without a clear "
                        "gutter, or text flowing across columns, may be ordered incorrectly."
                    ),
                )
            )
        if row_pages:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-003",
                    category=FindingCategory.READING_ORDER,
                    severity=Severity.INFO,
                    explanation=(
                        "Side-by-side items aligned on the same lines (e.g. right-aligned dates) "
                        "were read row by row rather than as separate columns."
                    ),
                    page_numbers=row_pages,
                    confidence=0.7,
                )
            )
        for page_number, ids in ambiguous.items():
            findings.append(
                LayoutFinding(
                    rule_id="LAY-002",
                    category=FindingCategory.READING_ORDER,
                    severity=Severity.WARNING,
                    explanation=(
                        "Text blocks sit side by side without a clear column gutter; the "
                        "reading order of this region is uncertain."
                    ),
                    evidence=[
                        Evidence(
                            origin=EvidenceOrigin.DOCUMENT_LAYOUT,
                            snippet=_snippet(by_id[i].text) or "(empty)",
                            page_number=page_number,
                        )
                        for i in ids[:2]
                    ],
                    page_numbers=[page_number],
                    block_ids=ids,
                    confidence=0.6,
                )
            )
        findings.extend(self._common_findings(document))
        findings.extend(self._page_findings(document.pages))
        summary = self._summary(document, max(page_columns.values(), default=0))
        return LayoutAnalysis(
            ordered_block_ids=order,
            column_index=column_index,
            page_column_counts=page_columns,
            findings=findings,
            summary=summary,
        )

    def _order_page(self, blocks: list[RawBlock], tables: Mapping[str, object]) -> _PageResult:
        result = _PageResult()
        headers = sorted(
            (b for b in blocks if b.structural_element is StructuralElement.HEADER),
            key=lambda b: (b.bbox.top if b.bbox else 0, b.bbox.x0 if b.bbox else 0),
        )
        footers = sorted(
            (b for b in blocks if b.structural_element is StructuralElement.FOOTER),
            key=lambda b: (b.bbox.top if b.bbox else 0, b.bbox.x0 if b.bbox else 0),
        )
        body = [
            b
            for b in blocks
            if b.structural_element not in (StructuralElement.HEADER, StructuralElement.FOOTER)
        ]
        units: list[_Unit] = []
        cells: dict[str, list[RawBlock]] = {}
        for b in body:
            if b.bbox is None:
                continue
            if b.table_cell is not None:
                cells.setdefault(b.table_cell.table_id, []).append(b)
            else:
                units.append(_Unit.of(b))
        for table_id, members in cells.items():
            members.sort(
                key=lambda b: (b.table_cell.row, b.table_cell.column) if b.table_cell else (0, 0)
            )
            boxes = [m.bbox for m in members if m.bbox is not None]
            table = tables.get(table_id)
            tb = getattr(table, "bbox", None)
            box = (
                tb
                if isinstance(tb, BoundingBox)
                else BoundingBox(
                    x0=min(b.x0 for b in boxes),
                    top=min(b.top for b in boxes),
                    x1=max(b.x1 for b in boxes),
                    bottom=max(b.bottom for b in boxes),
                )
            )
            units.append(_Unit(members, box.x0, box.top, box.x1, box.bottom, len(members), ""))

        ordered = self._order(units, result, column=0)
        result.order = headers + [b for u in ordered for b in u.blocks] + footers
        for u in ordered:
            for b in u.blocks:
                result.column_of[b.block_id] = u.column
        no_bbox = [b for b in body if b.bbox is None]
        result.order.extend(no_bbox)
        return result

    # ---- XY-cut ------------------------------------------------------------------

    def _order(self, units: list[_Unit], result: _PageResult, column: int) -> list[_Unit]:
        for u in units:
            u.column = column
        if len(units) <= 1:
            return units
        cols = self._vertical_split(units)
        if len(cols) > 1:
            if self._row_like(cols):
                result.row_layout = True
                return self._row_sort(units)
            result.columns = max(result.columns, len(cols))
            out: list[_Unit] = []
            for i, col in enumerate(cols):
                out.extend(self._order(col, result, column=i if column == 0 else column))
            return out
        bands = self._horizontal_split(units)
        if len(bands) > 1:
            groups = self._merge_bands(bands)
            if len(groups) > 1:
                out = []
                for group in groups:
                    out.extend(self._order(group, result, column))
                return out
            # The whole region shares one gutter but was rejected as rows: read row-wise.
        ordered = self._row_sort(units)
        self._check_ambiguity(ordered, result)
        return ordered

    def _vertical_split(self, units: list[_Unit]) -> list[list[_Unit]]:
        ordered = sorted(units, key=lambda u: u.x0)
        groups: list[list[_Unit]] = [[ordered[0]]]
        right = ordered[0].x1
        for u in ordered[1:]:
            if u.x0 - right >= self._min_gap:
                groups.append([u])
            else:
                groups[-1].append(u)
            right = max(right, u.x1)
        return groups

    @staticmethod
    def _horizontal_split(units: list[_Unit]) -> list[list[_Unit]]:
        ordered = sorted(units, key=lambda u: (u.top, u.x0))
        groups: list[list[_Unit]] = [[ordered[0]]]
        bottom = ordered[0].bottom
        for u in ordered[1:]:
            if u.top - bottom > _EPS:
                groups.append([u])
            else:
                groups[-1].append(u)
            bottom = max(bottom, u.bottom)
        return groups

    def _free(self, units: list[_Unit], lo: float, hi: float) -> list[tuple[float, float]]:
        spans = sorted((u.x0, u.x1) for u in units)
        free: list[tuple[float, float]] = []
        cursor = lo
        for a, b in spans:
            if a > cursor:
                free.append((cursor, a))
            cursor = max(cursor, b)
        if cursor < hi:
            free.append((cursor, hi))
        return free

    def _merge_bands(self, bands: list[list[_Unit]]) -> list[list[_Unit]]:
        all_units = [u for band in bands for u in band]
        lo, hi = min(u.x0 for u in all_units), max(u.x1 for u in all_units)

        def interior(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
            return [
                (a, b)
                for a, b in intervals
                if b - a >= self._min_gap and a > lo + _EPS and b < hi - _EPS
            ]

        def intersect(
            xs: list[tuple[float, float]], ys: list[tuple[float, float]]
        ) -> list[tuple[float, float]]:
            out = []
            for a0, a1 in xs:
                for b0, b1 in ys:
                    s, e = max(a0, b0), min(a1, b1)
                    if e - s > 0:
                        out.append((s, e))
            return out

        # A band joins the current group only if every gutter of the group survives in
        # it (columns are preserved, not narrowed to a subset).
        groups: list[list[list[_Unit]]] = [[bands[0]]]
        gutters: list[list[tuple[float, float]]] = [interior(self._free(bands[0], lo, hi))]
        shared = self._free(bands[0], lo, hi)
        for band in bands[1:]:
            free = self._free(band, lo, hi)
            common = interior(intersect(shared, free))
            keeps_all = all(
                any(min(g1, c1) - max(g0, c0) >= self._min_gap for c0, c1 in common)
                for g0, g1 in interior(shared)
            )
            own = [
                (a, b)
                for a, b in self._free(band, min(u.x0 for u in band), max(u.x1 for u in band))
                if b - a >= self._min_gap
            ]
            # ...and the band brings no column structure of its own.
            consistent = all(
                any(min(a1, g1) - max(a0, g0) > 0 for g0, g1 in interior(shared)) for a0, a1 in own
            )
            if common and keeps_all and consistent:
                groups[-1].append(band)
                shared = intersect(shared, free)
                gutters[-1] = common
            else:
                groups.append([band])
                shared = free
                gutters.append(interior(free))
        # A trailing single-line band set apart from the columns above it, with content
        # on one side of the gutters only, is a heading for what follows (e.g. a section
        # title under a multi-column block), not the end of a column.
        for i in range(len(groups) - 1):
            while len(groups[i]) > 1 and self._detached_heading(
                groups[i][-1], groups[i][-2], gutters[i]
            ):
                groups[i + 1].insert(0, groups[i].pop())
        return [[u for band in group for u in band] for group in groups]

    def _detached_heading(
        self, band: list[_Unit], above: list[_Unit], gutters: list[tuple[float, float]]
    ) -> bool:
        if len(band) != 1 or band[0].lines != 1 or self._straddles(band, gutters):
            return False
        unit = band[0]
        gap = unit.top - max(u.bottom for u in above)
        return gap > (unit.bottom - unit.top)

    @staticmethod
    def _straddles(band: list[_Unit], gutters: list[tuple[float, float]]) -> bool:
        return any(
            any(u.x1 <= g0 + _EPS for u in band) and any(u.x0 >= g1 - _EPS for u in band)
            for g0, g1 in gutters
        )

    @staticmethod
    def _row_sort(units: list[_Unit]) -> list[_Unit]:
        """Group units whose vertical extents overlap into rows; rows top-down, left-right."""
        rows: list[list[_Unit]] = []
        spans: list[tuple[float, float]] = []
        for u in sorted(units, key=lambda u: (u.top, u.x0)):
            if rows:
                top, bottom = spans[-1]
                overlap = min(bottom, u.bottom) - max(top, u.top)
                if overlap > 0.5 * min(bottom - top, u.bottom - u.top):
                    rows[-1].append(u)
                    spans[-1] = (min(top, u.top), max(bottom, u.bottom))
                    continue
            rows.append([u])
            spans.append((u.top, u.bottom))
        return [u for row in rows for u in sorted(row, key=lambda u: u.x0)]

    def _row_like(self, cols: list[list[_Unit]]) -> bool:
        if len(cols) != 2:
            return False
        left, right = cols
        for side, other, is_right in ((right, left, True), (left, right, False)):
            if not all(
                u.lines == 1
                and len(u.text) <= self._layout.row_segment_max_chars
                and len(u.blocks) == 1
                for u in side
            ):
                continue
            aligned = sum(
                any(
                    min(o.bottom, u.bottom) - max(o.top, u.top)
                    > 0.5 * max(1.0, min(o.bottom - o.top, u.bottom - u.top))
                    for o in other
                )
                for u in side
            )
            if aligned < self._layout.row_alignment_min_ratio * len(side):
                continue
            date_like = sum(bool(_YEAR_RE.search(u.text)) for u in side) >= 0.8 * len(side)
            right_aligned = is_right and (max(u.x1 for u in side) - min(u.x1 for u in side) <= 3.0)
            if date_like or (right_aligned and len(side) >= 2):
                return True
        return False

    @staticmethod
    def _check_ambiguity(units: list[_Unit], result: _PageResult) -> None:
        for i, a in enumerate(units):
            for b in units[i + 1 :]:
                y_overlap = min(a.bottom, b.bottom) - max(a.top, b.top)
                x_overlap = min(a.x1, b.x1) - max(a.x0, b.x0)
                side_by_side = (
                    y_overlap > 0.5 * min(a.bottom - a.top, b.bottom - b.top) and x_overlap < 0
                )
                if side_by_side and (a.lines > 1 or b.lines > 1):
                    result.ambiguous.extend([a.blocks[0].block_id, b.blocks[0].block_id])
                    return

    # ------------------------------------------------------------------ DOCX

    def _analyze_sequential(self, document: ExtractedDocument) -> LayoutAnalysis:
        order = [b.block_id for b in sorted(document.blocks, key=lambda b: b.extraction_index)]
        findings = list(document.findings) + self._common_findings(document)
        max_cols = max(document.docx_section_column_counts, default=1)
        summary = self._summary(document, max_cols if document.blocks else 0)
        return LayoutAnalysis(ordered_block_ids=order, findings=findings, summary=summary)

    # ------------------------------------------------------------------ findings

    def _common_findings(self, document: ExtractedDocument) -> list[LayoutFinding]:
        findings: list[LayoutFinding] = []
        hf = [
            b
            for b in document.blocks
            if b.structural_element in (StructuralElement.HEADER, StructuralElement.FOOTER)
        ]
        if hf:
            contact = [b for b in hf if _CONTACT_RE.search(b.text)]
            severity = self._layout.header_footer_contact_severity if contact else Severity.INFO
            findings.append(
                LayoutFinding(
                    rule_id="LAY-040",
                    category=FindingCategory.HEADER_FOOTER,
                    severity=severity,
                    explanation=(
                        "Text was found in page headers/footers"
                        + (
                            ", including contact details. Some ATS parsers ignore header and "
                            "footer content, so important information there may be lost."
                            if contact
                            else "."
                        )
                    ),
                    evidence=[
                        Evidence(
                            origin=EvidenceOrigin.DOCUMENT_LAYOUT,
                            snippet=_snippet(b.text) or "(empty)",
                            page_number=b.page_number,
                        )
                        for b in (contact or hf)[:3]
                    ],
                    page_numbers=sorted({b.page_number for b in hf if b.page_number}),
                    block_ids=[b.block_id for b in hf],
                    confidence=1.0 if document.pages == [] else 0.8,
                    limitations=(
                        "PDF headers/footers are recognised only when repeated across pages "
                        "or when they are page numbers."
                        if document.pages
                        else ""
                    ),
                )
            )
        if document.tables:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-020",
                    category=FindingCategory.TABLES,
                    severity=Severity.INFO,
                    explanation=(
                        f"{len(document.tables)} table(s) found. Cell text was extracted once, "
                        "in row-major order."
                    ),
                    page_numbers=sorted({t.page_number for t in document.tables if t.page_number}),
                    confidence=0.9 if document.pages else 1.0,
                    limitations="PDF: only tables drawn with ruling lines are detected.",
                )
            )
        content_images = [
            i
            for i in document.images
            if i.classification in (ImageClassification.CONTENT, ImageClassification.FULL_PAGE)
        ]
        decorative = [
            i for i in document.images if i.classification is ImageClassification.DECORATIVE
        ]
        if content_images or (document.images and not document.pages):
            findings.append(
                LayoutFinding(
                    rule_id="LAY-010",
                    category=FindingCategory.IMAGES,
                    severity=Severity.INFO,
                    explanation=(
                        f"{len(content_images) if document.pages else len(document.images)} "
                        "image(s) found. Text inside images is not extracted unless OCR is applied."
                    ),
                    page_numbers=sorted({i.page_number for i in content_images if i.page_number}),
                    confidence=1.0,
                )
            )
        vector = sum(p.vector_graphics_count for p in document.pages)
        if decorative or vector >= 5:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-011",
                    category=FindingCategory.DECORATIVE,
                    severity=Severity.INFO,
                    explanation=(
                        f"Decorative elements found: {len(decorative)} small image(s) and "
                        f"{vector} vector shape(s) (lines, boxes, icons)."
                    ),
                    confidence=0.8,
                )
            )
        total_chars = sum(p.native_char_count for p in document.pages)
        replaced = sum(p.replacement_char_count for p in document.pages)
        if not document.pages:
            replaced = sum(b.text.count("�") for b in document.blocks)
            total_chars = sum(len(b.text) for b in document.blocks)
        if replaced and replaced >= self._layout.corrupted_char_ratio * max(total_chars, 1):
            findings.append(
                LayoutFinding(
                    rule_id="LAY-086",
                    category=FindingCategory.CORRUPTED_CHARACTERS,
                    severity=Severity.WARNING,
                    explanation=(
                        f"{replaced} character(s) could not be mapped to Unicode (missing font "
                        "encoding); affected words are unreadable for an ATS."
                    ),
                    page_numbers=sorted(
                        p.page_number for p in document.pages if p.replacement_char_count
                    ),
                    confidence=1.0,
                )
            )
        if document.unsupported_elements:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-099",
                    category=FindingCategory.UNSUPPORTED_ELEMENT,
                    severity=Severity.INFO,
                    explanation="Unsupported elements were found and skipped: "
                    + "; ".join(document.unsupported_elements),
                    confidence=1.0,
                )
            )
        text_blocks = [b for b in document.blocks if b.text.strip()]
        if len(text_blocks) >= 12 and not any(
            b.block_type is BlockType.HEADING for b in text_blocks
        ):
            findings.append(
                LayoutFinding(
                    rule_id="LAY-095",
                    category=FindingCategory.STRUCTURE,
                    severity=Severity.INFO,
                    explanation=(
                        "No section headings were recognised (no heading styles, larger or bold "
                        "upper-case titles); section detection may be less reliable."
                    ),
                    confidence=0.6,
                )
            )
        return findings

    def _page_findings(self, pages: list[PageMetrics]) -> list[LayoutFinding]:
        return []  # page-class findings are produced by the parsing service

    @staticmethod
    def _summary(document: ExtractedDocument, max_columns: int) -> LayoutSummary:
        has_text = any(b.text.strip() for b in document.blocks)
        if not has_text:
            layout_type = LayoutType.UNKNOWN
        elif max_columns > 1:
            layout_type = LayoutType.MULTI_COLUMN
        else:
            layout_type = LayoutType.SINGLE_COLUMN
        return LayoutSummary(
            layout_type=layout_type,
            max_column_count=max_columns if has_text else None,
            has_tables=bool(document.tables),
            has_nested_tables=any(t.nesting_level > 0 for t in document.tables),
            has_text_boxes=any(
                b.structural_element is StructuralElement.TEXT_BOX for b in document.blocks
            ),
            has_header_footer_text=any(
                b.structural_element in (StructuralElement.HEADER, StructuralElement.FOOTER)
                and b.text.strip()
                for b in document.blocks
            ),
            has_images=bool(document.images),
            has_hyperlinks=bool(document.hyperlinks),
            docx_section_column_counts=document.docx_section_column_counts,
        )


class PageContentDetector(ScannedPageDetector):
    """Classifies pages from text and image measurements (configurable thresholds)."""

    def __init__(self, config: ParsingConfig) -> None:
        self._cfg = config.scanned_detection

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=DETECTOR_NAME, version=DETECTOR_VERSION)

    def classify(self, metrics: PageMetrics) -> PageClassification:
        cfg = self._cfg
        chars = metrics.native_char_count
        big_image = metrics.largest_image_ratio >= cfg.mixed_min_image_ratio
        if chars >= cfg.min_text_chars:
            if big_image:
                return PageClassification(
                    classification=PageContentClass.MIXED,
                    reason=(
                        f"{chars} text characters plus an image covering "
                        f"{metrics.largest_image_ratio:.0%} of the page, which may contain text."
                    ),
                    needs_ocr=True,
                )
            return PageClassification(
                classification=PageContentClass.TEXT,
                reason=f"{chars} text characters in the text layer.",
                needs_ocr=False,
            )
        if metrics.image_coverage >= cfg.scanned_min_image_coverage or big_image:
            return PageClassification(
                classification=PageContentClass.SCANNED,
                reason=(
                    f"Only {chars} text characters; images cover "
                    f"{metrics.image_coverage:.0%} of the page."
                ),
                needs_ocr=True,
            )
        if chars == 0:
            return PageClassification(
                classification=PageContentClass.EMPTY,
                reason=(
                    "No text and no large images"
                    + (" (only decorative images)." if metrics.image_count else ".")
                ),
                needs_ocr=False,
            )
        return PageClassification(
            classification=PageContentClass.INSUFFICIENT_TEXT,
            reason=f"Only {chars} text characters and no large image: little content, not a scan.",
            needs_ocr=False,
        )
