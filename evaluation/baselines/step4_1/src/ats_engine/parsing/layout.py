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

    Config 1.1.0 adds (each switch defaults to the 1.0.0 behaviour when absent):

    * **Row pairing** before any cut: a short single-line item aligned with the region's
      right edge (or a date at its left edge) is joined with the item beside it, when at
      least ``row_pair_min_rows`` such rows exist, one of them is a date, and no other
      (non-heading) content sits in that strip beside them. Title | date and
      organisation | location rows then no longer look like columns.
    * **Gutter support:** merged bands only form columns when some band has content on
      both sides of the gutter, or each side holds ``column_min_support`` blocks.
      A centred line above a left-aligned heading is not a two-column layout.
    * **Unruled grids:** columns made only of short aligned single-line items, with no
      heading among them, are read row by row (like a table).
    * **Reading-order strategy:** ``geometric`` (the above), ``content_stream`` (the
      order the producer drew the text) or ``hybrid`` (the drawing order when it is
      geometrically consistent, otherwise the geometric order).

DOCX (no geometry)
    The document order from the XML walk is the reading order (Word flows section
    columns sequentially). Only structural findings are produced.

All findings are diagnostic only. Nothing here changes a score.
"""

from __future__ import annotations

import itertools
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
from ats_engine.parsing.config import ParsingConfig, ReadingOrderStrategy

ANALYZER_NAME: Final = "xy-cut-layout-analyzer"
ANALYZER_VERSION: Final = "1.2.0"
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
    compound: bool = False  # a paired row (e.g. title | date)

    @classmethod
    def of(cls, block: RawBlock) -> _Unit:
        b = block.bbox
        if b is None:  # callers only pass blocks with geometry
            raise ValueError("block has no bounding box")
        return cls([block], b.x0, b.top, b.x1, b.bottom, max(1, len(block.lines)), block.text)

    @classmethod
    def pair(cls, left: _Unit, right: _Unit) -> _Unit:
        return cls(
            left.blocks + right.blocks,
            min(left.x0, right.x0),
            min(left.top, right.top),
            max(left.x1, right.x1),
            max(left.bottom, right.bottom),
            max(left.lines, right.lines),
            f"{left.text} {right.text}",
            compound=True,
        )

    @property
    def heading(self) -> bool:
        return len(self.blocks) == 1 and self.blocks[0].block_type is BlockType.HEADING

    @property
    def table(self) -> bool:
        return any(b.table_cell is not None for b in self.blocks)

    @property
    def stream(self) -> int | None:
        known = [b.content_order for b in self.blocks if b.content_order is not None]
        return min(known) if len(known) == len(self.blocks) else None


def _v_overlap(a: _Unit, b: _Unit) -> bool:
    """Vertical overlap of more than half the smaller height (same visual row)."""
    return min(a.bottom, b.bottom) - max(a.top, b.top) > 0.5 * max(
        1.0, min(a.bottom - a.top, b.bottom - b.top)
    )


@dataclass
class _PageResult:
    order: list[RawBlock] = field(default_factory=list)
    columns: int = 1
    row_layout: bool = False
    ambiguous: list[str] = field(default_factory=list)
    column_of: dict[str, int] = field(default_factory=dict)
    stream_order: bool = False  # hybrid strategy adopted the content-stream order


class XYCutLayoutAnalyzer(LayoutAnalyzer):
    def __init__(self, config: ParsingConfig) -> None:
        self._min_gap = config.pdf.min_column_gap
        self._layout = config.layout
        self._scan = config.scanned_detection
        self._strategy = config.layout.reading_order_strategy
        self._pair_tol = config.layout.row_pair_alignment_tolerance
        self._support = config.layout.column_min_support
        self._grid = config.layout.grid_detection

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
        stream_pages: list[int] = []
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
            if result.stream_order:
                stream_pages.append(page_number)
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
        if stream_pages:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-004",
                    category=FindingCategory.READING_ORDER,
                    severity=Severity.INFO,
                    explanation=(
                        "The reading order follows the order in which the document draws its "
                        "text, because that order is consistent with the page geometry and "
                        "differs from the purely geometric order."
                    ),
                    page_numbers=stream_pages,
                    confidence=0.7,
                    limitations=(
                        "A producer can draw text in a geometrically plausible but unintended "
                        "order; such cases cannot be detected from the file alone."
                    ),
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
        if self._strategy is not ReadingOrderStrategy.GEOMETRIC:
            ordered = self._apply_strategy(ordered, result)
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
        if self._pair_tol is not None:
            units = self._pair_rows(units, result)
            for u in units:
                u.column = column
            if len(units) <= 1:
                return units
        cols = self._vertical_split(units)
        if len(cols) > 1 and self._grid and self._grid_runs(self._horizontal_split(units)):
            cols = [units]  # an unruled grid spans the gutters: cut into bands instead
        if len(cols) > 1 and self._support is not None:
            top = self._misaligned_top(units, cols)
            if top is not None:  # e.g. name | contact header above a sidebar layout
                rest = [u for u in units if all(u is not v for v in top)]
                return self._order(top, result, column) + self._order(rest, result, column)
        if len(cols) > 1:
            if self._grid and self._is_grid(cols):
                result.row_layout = True
                return self._row_sort(units)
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
            runs = self._grid_runs(bands) if self._grid else []
            if runs:
                # Unruled grids are read row by row and close any column group around them.
                out = []
                start = 0
                for r0, r1 in runs:
                    if r0 > start:
                        for group in self._merge_bands(bands[start:r0]):
                            out.extend(self._order(group, result, column))
                    result.row_layout = True
                    grid = [u for band in bands[r0:r1] for u in band]
                    for u in grid:
                        u.column = column
                    out.extend(self._row_sort(grid))
                    start = r1
                if start < len(bands):
                    for group in self._merge_bands(bands[start:]):
                        out.extend(self._order(group, result, column))
                return out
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
            kept_gutters_here = interior(shared)
            consistent = all(
                any(min(a1, g1) - max(a0, g0) > 0 for g0, g1 in kept_gutters_here)
                # config 1.1.0: a sub-column inside one column (e.g. a date column within
                # the main column) when the band continues both sides of a kept gutter
                or (
                    self._support is not None
                    and any(
                        (a1 <= g0 or a0 >= g1)
                        and any(u.x1 <= g0 + _EPS for u in band)
                        and any(u.x0 >= g1 - _EPS for u in band)
                        for g0, g1 in kept_gutters_here
                    )
                )
                for a0, a1 in own
            )
            if common and keeps_all and consistent:
                groups[-1].append(band)
                shared = intersect(shared, free)
                gutters[-1] = common
            else:
                groups.append([band])
                shared = free
                gutters.append(interior(free))
        if self._support is not None:
            kept: list[list[list[_Unit]]] = []
            kept_gutters: list[list[tuple[float, float]]] = []
            for group, gut in zip(groups, gutters, strict=True):
                if len(group) > 1 and gut and not self._supported(group, gut):
                    for band in group:  # no evidence of columns: bands stay separate
                        kept.append([band])
                        kept_gutters.append(interior(self._free(band, lo, hi)))
                else:
                    kept.append(group)
                    kept_gutters.append(gut)
            groups, gutters = kept, kept_gutters
        # A trailing single-line band set apart from the columns above it, with content
        # on one side of the gutters only, is a heading for what follows (e.g. a section
        # title under a multi-column block), not the end of a column.
        for i in range(len(groups) - 1):
            while len(groups[i]) > 1 and (
                self._detached_heading(groups[i][-1], groups[i][-2], gutters[i])
                or self._section_heading_after_columns(
                    groups[i][-1], groups[i][:-1], gutters[i], groups[i + 1][0]
                )
            ):
                groups[i + 1].insert(0, groups[i].pop())
        return [[u for band in group for u in band] for group in groups]

    def _supported(self, bands: list[list[_Unit]], gutters: list[tuple[float, float]]) -> bool:
        """Evidence that merged bands really form columns: one band has content on both
        sides of each gutter, or each side holds enough blocks (column continuity)."""
        need = self._support or 1
        for g0, g1 in gutters:
            if any(self._straddles(band, [(g0, g1)]) for band in bands):
                continue
            units = [u for band in bands for u in band]
            left = sum(1 for u in units if u.x1 <= g0 + _EPS)
            right = sum(1 for u in units if u.x0 >= g1 - _EPS)
            if left < need or right < need:
                return False
        return True

    # ---- row pairing (config 1.1.0) -------------------------------------------------

    def _short(self, u: _Unit) -> bool:
        return (
            not u.compound
            and not u.table
            and len(u.blocks) == 1
            and u.lines == 1
            and len(u.text) <= self._layout.row_segment_max_chars
        )

    def _pair_rows(self, units: list[_Unit], result: _PageResult) -> list[_Unit]:
        """Join row items (title | date, organisation | location, date | title)."""
        tol = self._pair_tol or 0.0
        right_edge = max(u.x1 for u in units)
        left_edge = min(u.x0 for u in units)

        def partner_ok(v: _Unit) -> bool:
            return not v.compound and not v.table and v.lines <= 2

        right_cands = [u for u in units if self._short(u) and u.x1 >= right_edge - tol]
        right_pairs: list[tuple[_Unit, _Unit]] = []
        for c in right_cands:
            left = [
                v
                for v in units
                if v is not c and partner_ok(v) and v.x1 <= c.x0 - 1.0 and _v_overlap(v, c)
            ]
            if left:
                right_pairs.append((max(left, key=lambda v: v.x1), c))
        pairs: list[tuple[_Unit, _Unit]] = []
        if self._rail_ok(right_pairs, right_cands, units, rail_right=True):
            pairs.extend(right_pairs)
        used = {id(x) for pr in pairs for x in pr}
        left_cands = [
            u
            for u in units
            if self._short(u)
            and id(u) not in used
            and u.x0 <= left_edge + tol
            and _YEAR_RE.search(u.text)
        ]
        left_pairs: list[tuple[_Unit, _Unit]] = []
        for c in left_cands:
            right = [
                v
                for v in units
                if v is not c
                and id(v) not in used
                and partner_ok(v)
                and v.x0 >= c.x1 + 1.0
                and _v_overlap(v, c)
            ]
            if right:
                left_pairs.append((c, min(right, key=lambda v: v.x0)))
        if self._rail_ok(left_pairs, left_cands, units, rail_right=False):
            pairs.extend(left_pairs)
        if not pairs:
            return units
        taken: set[int] = set()
        merged: dict[int, _Unit] = {}
        for a, b in sorted(pairs, key=lambda pr: (pr[0].top, pr[0].x0)):
            if id(a) in taken or id(b) in taken:
                continue
            taken.update((id(a), id(b)))
            merged[id(a)] = _Unit.pair(a, b)
        result.row_layout = True
        out: list[_Unit] = []
        for u in units:
            if id(u) in merged:
                out.append(merged[id(u)])
            elif id(u) not in taken:
                out.append(u)
        return out

    def _rail_ok(
        self,
        pairs: list[tuple[_Unit, _Unit]],
        candidates: list[_Unit],
        units: list[_Unit],
        *,
        rail_right: bool,
    ) -> bool:
        """Pair only repeated, dated rows with nothing else in the strip beside them."""
        if len(pairs) < self._layout.row_pair_min_rows:
            return False
        rail = [b if rail_right else a for a, b in pairs]
        others = [a if rail_right else b for a, b in pairs]
        if not any(_YEAR_RE.search(u.text) for u in rail):
            return False
        ignore = {id(u) for u in candidates} | {id(u) for u in others}
        top = min(u.top for u in rail)
        bottom = max(u.bottom for u in rail)
        for v in units:
            if id(v) in ignore or v.heading or v.bottom < top or v.top > bottom:
                continue
            if rail_right:
                beside = v.x0 > max(u.x1 for u in others) and v.x1 > min(u.x0 for u in rail)
            else:
                beside = v.x1 < min(u.x0 for u in others) and v.x0 < max(u.x1 for u in rail)
            if beside:  # other content in the strip: a real column, not a date rail
                return False
        return True

    def _misaligned_top(self, units: list[_Unit], cols: list[list[_Unit]]) -> list[_Unit] | None:
        """The top band, when it spans several columns but its content beside the first
        column is not aligned with the column below it (a header row, such as a name on
        the left and a right-aligned contact block, rather than the first line of each
        column). None when the top band fits the columns."""
        bands = self._horizontal_split(units)
        if len(bands) < 2:
            return None
        top = bands[0]
        if sum(1 for u in units if not any(u is v for v in top)) < 2:
            return None
        tol = 2.0
        right_edge = max(u.x1 for u in units)
        for col in cols[1:]:
            in_top = [u for u in col if any(u is v for v in top)]
            below = [u for u in col if not any(u is v for v in top)]
            if not in_top or len(below) < 2:
                continue
            column_left = min(u.x0 for u in below)
            if sum(1 for u in below if abs(u.x0 - column_left) <= tol) < 2:
                continue  # the column below has no shared left edge to compare with
            if any(abs(u.x0 - column_left) <= tol for u in in_top):
                continue  # the top band starts the column like the rest of it
            far = min(u.x0 for u in in_top) - column_left > 3 * self._min_gap
            right_aligned = all(abs(u.x1 - right_edge) <= tol for u in in_top) and (
                len(in_top) > 1 or in_top[0].lines > 1
            )
            if far or right_aligned:
                return top
        return None

    def _grid_row(self, band: list[_Unit]) -> bool:
        return all(self._short(u) and not u.heading for u in band) and all(
            _v_overlap(a, b) for a, b in itertools.pairwise(sorted(band, key=lambda u: u.x0))
        )

    def _grid_runs(self, bands: list[list[_Unit]]) -> list[tuple[int, int]]:
        """Runs of bands (start, end) forming an unruled grid: two or more rows of short
        single-line items starting at the same x positions, with no heading above them
        that would make the columns separate lists, plus an aligned partial last row."""
        tol = 2.0
        runs: list[tuple[int, int]] = []
        i = 0
        while i < len(bands) - 1:
            first = bands[i]
            if len(first) < 2 or not self._grid_row(first):
                i += 1
                continue
            xs = sorted(u.x0 for u in first)
            j = i + 1
            while (
                j < len(bands)
                and len(bands[j]) >= 2
                and self._grid_row(bands[j])
                and all(any(abs(u.x0 - x) <= tol for x in xs) for u in bands[j])
            ):
                j += 1
            if j - i >= 2:
                pitch = bands[i + 1][0].top - first[0].top
                last_top = min(u.top for u in bands[j - 1])
                if (
                    j < len(bands)
                    and self._grid_row(bands[j])
                    and all(any(abs(u.x0 - x) <= tol for x in xs) for u in bands[j])
                    and min(u.top for u in bands[j]) - last_top <= 1.5 * pitch
                ):
                    j += 1
                if not self._separate_lists(bands, i, j, xs, pitch):
                    runs.append((i, j))
                i = j
            else:
                i += 1
        return runs

    @staticmethod
    def _separate_lists(
        bands: list[list[_Unit]], i: int, j: int, xs: list[float], pitch: float
    ) -> bool:
        """Side-by-side lists rather than a grid: each column has its own heading above
        it (larger or bolder than the items), or a column continues directly above or
        below the run."""
        tol = 2.0
        items = [u for band in bands[i:j] for u in band]
        sizes = [b.font.size for u in items for b in u.blocks if b.font and b.font.size]
        item_size = sorted(sizes)[len(sizes) // 2] if sizes else None
        item_bold = any(b.font and b.font.bold for u in items for b in u.blocks)

        def styled(u: _Unit) -> bool:
            if u.heading:
                return True
            for b in u.blocks:
                if b.font is None:
                    continue
                if item_size and b.font.size and b.font.size >= 1.1 * item_size:
                    return True
                if b.font.bold and not item_bold:
                    return True
            return False

        if i > 0:
            above = bands[i - 1]
            heads = [u for u in above if any(abs(u.x0 - x) <= tol for x in xs)]
            if sum(1 for u in heads if styled(u)) >= 2:
                return True
            first_top = min(u.top for u in bands[i])
            if first_top - min(u.top for u in above) <= 1.5 * pitch and any(
                not styled(u) for u in heads
            ):
                return True  # the columns already started above the run
        if j < len(bands):
            last_top = min(u.top for u in bands[j - 1])
            nxt = bands[j]
            if min(u.top for u in nxt) - last_top <= 1.5 * pitch and any(
                any(abs(u.x0 - x) <= tol for x in xs) for u in nxt
            ):
                return True
        return False

    def _is_grid(self, cols: list[list[_Unit]]) -> bool:
        """Unruled table: short aligned single-line items in every column, no headings."""
        units = [u for col in cols for u in col]
        if any(len(col) < 2 for col in cols):
            return False
        if any(u.heading or not self._short(u) for u in units):
            return False
        first = cols[0]
        return all(any(_v_overlap(u, o) for o in first) for col in cols[1:] for u in col)

    # ---- reading-order strategy (config 1.1.0) ----------------------------------------

    def _apply_strategy(self, geometric: list[_Unit], result: _PageResult) -> list[_Unit]:
        if any(u.stream is None for u in geometric):
            return geometric  # no drawing order for some content (e.g. OCR): geometric
        stream = sorted(geometric, key=lambda u: (u.stream or 0, u.top, u.x0))
        if stream == geometric:
            return geometric
        if self._strategy is ReadingOrderStrategy.CONTENT_STREAM:
            result.stream_order = True
            return stream
        s_switches, s_violations = self._flow(stream)
        g_switches, _ = self._flow(geometric)
        if s_violations == 0 and s_switches <= g_switches:
            result.stream_order = True
            return stream
        return geometric

    @staticmethod
    def _flow(seq: list[_Unit]) -> tuple[int, int]:
        """(column switches, violations) of a reading sequence. A violation is a step
        back up the same column, up and to the left, or leftwards on the same row."""
        switches = violations = 0
        for a, b in itertools.pairwise(seq):
            h_overlap = min(a.x1, b.x1) - max(a.x0, b.x0) > 0
            if _v_overlap(a, b):
                if b.x0 < a.x0 - _EPS and not h_overlap:
                    violations += 1
                continue
            if b.bottom <= a.top + _EPS:  # b is above a
                if h_overlap or b.x1 <= a.x0 + _EPS:
                    violations += 1
                else:
                    switches += 1  # up and to the right: the next column
            elif not h_overlap:
                switches += 1
        return switches, violations

    def _detached_heading(
        self, band: list[_Unit], above: list[_Unit], gutters: list[tuple[float, float]]
    ) -> bool:
        if len(band) != 1 or band[0].lines != 1 or self._straddles(band, gutters):
            return False
        unit = band[0]
        gap = unit.top - max(u.bottom for u in above)
        return gap > (unit.bottom - unit.top)

    def _section_heading_after_columns(
        self,
        band: list[_Unit],
        prior: list[list[_Unit]],
        gutters: list[tuple[float, float]],
        following: list[_Unit],
    ) -> bool:
        """Config 1.1.0: a heading set apart from the columns above it by more than their
        usual band spacing, followed by content that crosses the gutter (the columns have
        ended), starts the next section rather than ending a column."""
        if self._support is None or len(prior) < 2 or len(band) != 1:
            return False
        unit = band[0]
        if not unit.heading or unit.lines != 1 or self._straddles(band, gutters):
            return False
        spacing = sorted(
            min(u.top for u in lower) - max(u.bottom for u in upper)
            for upper, lower in itertools.pairwise(prior)
        )
        typical = spacing[len(spacing) // 2]
        gap = unit.top - max(u.bottom for u in prior[-1])
        crosses = any(u.x0 < g0 and u.x1 > g1 for u in following for g0, g1 in gutters)
        return gap > 1.5 * max(typical, 1.0) and (crosses or self._straddles(following, gutters))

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
