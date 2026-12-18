"""Layout-aware PDF extraction with pdfplumber.

Per page:

1. Remove duplicate overlapping glyphs (``dedupe_chars``; fake-bold rendering).
2. Detect ruled tables (``find_tables``); words inside a table region are extracted
   once, as table cells, and excluded from free text (no double extraction).
3. Cluster the remaining words into visual lines, split lines at wide horizontal gaps
   into *segments* (so two columns sharing a baseline are not merged), and group
   segments into blocks (paragraphs, list items, headings) by vertical proximity, font
   change and bullet starts.
4. Record images, vector graphics, hyperlinks (never fetched), corrupted glyphs and
   hidden (white / tiny) text as metrics and findings.

Reading order is *not* decided here; see :mod:`ats_engine.parsing.layout`.
"""

from __future__ import annotations

import itertools
import re
import statistics
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from ats_engine.core.config import Settings
from ats_engine.core.errors import (
    ATSEngineError,
    DependencyUnavailableError,
    MalformedDocumentError,
    PageLimitExceededError,
    PasswordProtectedError,
    ResourceLimitExceededError,
)
from ats_engine.domain.common import ComponentInfo, MediaType
from ats_engine.domain.document import (
    BlockType,
    BoundingBox,
    DocumentSource,
    ExtractedDocument,
    ExtractionMethod,
    FindingCategory,
    FontInfo,
    Hyperlink,
    ImageClassification,
    ImageInfo,
    LayoutFinding,
    PageMetrics,
    RawBlock,
    Severity,
    StructuralElement,
    Table,
    TableCell,
    TableCellRef,
    TextLine,
)
from ats_engine.domain.evidence import Evidence, EvidenceOrigin
from ats_engine.interfaces.parsing import DocumentParser
from ats_engine.parsing.config import ParsingConfig
from ats_engine.parsing.normalization import BULLET_CHARS

PARSER_NAME: Final = "pdfplumber-layout"
PARSER_VERSION: Final = "1.2.0"

_CID_RE: Final = re.compile(r"\(cid:\d+\)")
_BOLD_RE: Final = re.compile(r"bold|black|heavy|semibold|demi", re.IGNORECASE)
_NUMBERED_RE: Final = re.compile(r"^(?:\d{1,3}|[a-zA-Z]|[ivxIVX]{1,5})[.)]\s")
_PAGE_NUMBER_RE: Final = re.compile(
    r"^(?:page\s*)?\d{1,3}(?:\s*(?:/|of)\s*\d{1,3})?$", re.IGNORECASE
)
_GRID: Final = 64  # resolution of the coverage raster used for image union area


def _snippet(text: str, limit: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def is_bold_font(fontname: str) -> bool:
    return bool(_BOLD_RE.search(fontname or ""))


@dataclass
class _Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float
    size: float
    fontname: str
    # Index of the word's first glyph in the page's content stream (-1 if unknown).
    stream: int = -1

    @property
    def cy(self) -> float:
        return (self.top + self.bottom) / 2


@dataclass
class _Segment:
    words: list[_Word]
    # True when the segment shares its line with other short segments (e.g. a job
    # title and a right-aligned date). Row cells never merge vertically into blocks.
    row_cell: bool = False

    @property
    def x0(self) -> float:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)

    @property
    def bottom(self) -> float:
        return max(w.bottom for w in self.words)

    @property
    def size(self) -> float:
        return statistics.median(w.size for w in self.words)

    @property
    def bold(self) -> bool:
        return sum(is_bold_font(w.fontname) for w in self.words) * 2 > len(self.words)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    def bbox(self) -> BoundingBox:
        return BoundingBox(x0=self.x0, top=self.top, x1=self.x1, bottom=self.bottom)


def _rejoin_font_splits(words: list[_Word], tolerance: float) -> list[_Word]:
    """Join neighbouring words on one line that pdfplumber separated only because their
    font name or size differs, when they are closer than the word tolerance (no space
    was drawn between them). Geometry and the earliest content-stream index are kept."""
    out: list[_Word] = []
    last: _Word | None = None  # the previous word as pdfplumber returned it
    for w in words:
        prev = out[-1] if out else None
        split_by_font = last is not None and (
            last.fontname != w.fontname or abs(last.size - w.size) > 0.01
        )
        last = w
        if (
            prev is not None
            and split_by_font
            and abs(prev.top - w.top) <= 0.5
            and abs(prev.bottom - w.bottom) <= 0.5
            and -tolerance < w.x0 - prev.x1 < tolerance
        ):
            known = [s for s in (prev.stream, w.stream) if s >= 0]
            out[-1] = _Word(
                text=prev.text + w.text,
                x0=prev.x0,
                x1=max(prev.x1, w.x1),
                top=min(prev.top, w.top),
                bottom=max(prev.bottom, w.bottom),
                size=prev.size if len(prev.text) >= len(w.text) else w.size,
                fontname=prev.fontname if len(prev.text) >= len(w.text) else w.fontname,
                stream=min(known) if known else -1,
            )
        else:
            out.append(w)
    return out


def _is_upper(text: str) -> bool:
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters)


def _heading_like(seg: _Segment) -> bool:
    """A short line set in bold or capitals: typical of section headings."""
    return (
        len(seg.text) <= 40
        and (seg.bold or _is_upper(seg.text))
        and not _starts_list_item(seg.text)
    )


@dataclass
class _Block:
    segments: list[_Segment] = field(default_factory=list)

    @property
    def last(self) -> _Segment:
        return self.segments[-1]

    @property
    def x0(self) -> float:
        return min(s.x0 for s in self.segments)

    @property
    def x1(self) -> float:
        return max(s.x1 for s in self.segments)

    @property
    def top(self) -> float:
        return min(s.top for s in self.segments)

    @property
    def bottom(self) -> float:
        return max(s.bottom for s in self.segments)

    @property
    def stream(self) -> int | None:
        known = [w.stream for s in self.segments for w in s.words if w.stream >= 0]
        return min(known) if known else None


def _starts_list_item(text: str) -> bool:
    stripped = text.lstrip()
    return bool(stripped) and (
        stripped[0] in BULLET_CHARS
        or stripped[:2] in ("- ", "* ", "\u2013 ")
        or bool(_NUMBERED_RE.match(stripped))
    )


def _clip(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class PdfPlumberParser(DocumentParser):
    def __init__(self, settings: Settings, config: ParsingConfig) -> None:
        self._settings = settings
        self._cfg = config.pdf
        self._scan = config.scanned_detection
        self._layout = config.layout

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=PARSER_NAME, version=PARSER_VERSION)

    @property
    def supported_media_types(self) -> frozenset[MediaType]:
        return frozenset({MediaType.PDF})

    # ------------------------------------------------------------------ entry point

    def extract(self, path: Path, source: DocumentSource) -> ExtractedDocument:
        try:
            import pdfplumber
            from pdfplumber.utils.exceptions import PdfminerException
        except ImportError as exc:  # pragma: no cover - depends on installed extras
            raise DependencyUnavailableError(
                "PDF parsing requires the 'parsing' extra (pdfplumber)."
            ) from exc

        try:
            pdf = pdfplumber.open(path)
        except PdfminerException as exc:
            raise self._map_pdfminer_error(exc) from exc
        except ATSEngineError:
            raise
        except Exception as exc:
            raise MalformedDocumentError() from exc

        state = _DocState(document_id=source.document_id)
        try:
            with pdf:
                page_count = self._page_count(pdf)
                if page_count == 0:
                    raise MalformedDocumentError("The PDF contains no pages.")
                if page_count > self._settings.max_pages:
                    raise PageLimitExceededError(
                        f"The document has {page_count} pages; the maximum is "
                        f"{self._settings.max_pages}.",
                        context={"page_count": page_count},
                    )
                raw_pages: list[str] = []
                for page_number in range(1, page_count + 1):
                    page = pdf.pages[page_number - 1]
                    try:
                        raw_pages.append(self._extract_page(page, page_number, state))
                    except ATSEngineError:
                        raise
                    except Exception:
                        state.failed_pages.append(page_number)
                        raw_pages.append("")
                        state.warnings.append(f"Page {page_number} could not be parsed.")
                    finally:
                        page.close()
        except PdfminerException as exc:
            raise self._map_pdfminer_error(exc) from exc
        except ATSEngineError:
            raise
        except Exception as exc:
            raise MalformedDocumentError() from exc

        self._mark_running_headers_footers(state, page_count)
        blocks = self._finalize_blocks(state)
        self._attach_link_blocks(state, blocks)
        findings = state.findings
        if state.failed_pages:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-090",
                    category=FindingCategory.MISSING_TEXT,
                    severity=Severity.ERROR,
                    explanation="Some pages could not be parsed; their text is missing.",
                    page_numbers=state.failed_pages,
                    confidence=1.0,
                )
            )
        return ExtractedDocument(
            document_id=source.document_id,
            source=source,
            page_count=page_count,
            raw_text="\n\n".join(raw_pages),
            blocks=blocks,
            tables=state.tables,
            hyperlinks=state.links,
            images=state.images,
            pages=state.pages,
            findings=findings,
            warnings=state.warnings,
            limitations=[
                "Only ruled (line-bordered) tables are detected as tables in PDFs; borderless "
                "layout tables are handled as columns or rows by layout analysis.",
                "Running headers/footers are identified only when repeated across pages or "
                "when they are page numbers.",
            ],
            parser=PARSER_NAME,
            parser_version=PARSER_VERSION,
        )

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _map_pdfminer_error(exc: Exception) -> ATSEngineError:
        inner = exc.args[0] if exc.args else exc
        name = type(inner).__name__
        if "Password" in name or "Encryption" in name:
            return PasswordProtectedError()
        return MalformedDocumentError()

    def _page_count(self, pdf: Any) -> int:
        """Page count from the page tree *before* any page is processed."""
        from pdfminer.pdfpage import PDFPage
        from pdfminer.pdftypes import resolve1

        try:
            count = resolve1(resolve1(pdf.doc.catalog["Pages"])["Count"])
            if isinstance(count, int) and count >= 0:
                return count
        except Exception:  # noqa: S110 - fall back to walking the page tree
            pass
        limit = self._settings.max_pages
        n = 0
        for _ in PDFPage.create_pages(pdf.doc):
            n += 1
            if n > limit:
                break
        return n

    def _extract_page(self, page: Any, page_number: int, state: _DocState) -> str:
        cfg = self._cfg
        width, height = float(page.width), float(page.height)
        if len(page.chars) > cfg.max_chars_per_page:
            raise ResourceLimitExceededError(
                "A page contains more characters than the allowed maximum."
            )
        raw_text = page.extract_text(use_text_flow=True) or ""
        clean = page.dedupe_chars(tolerance=1)

        hidden = self._hidden_text(clean.chars, page_number)
        if hidden:
            state.findings.append(hidden)

        # ---- tables first: their regions are excluded from free-text extraction
        table_regions: list[BoundingBox] = []
        for t_index, table in enumerate(self._find_tables(clean)):
            region = self._add_table(table, t_index, page_number, state, clean.chars)
            if region is not None:
                table_regions.append(region)

        # Content-stream position of every glyph: the order in which the producer drew it.
        stream_index = {id(c): i for i, c in enumerate(clean.chars)}
        words = [
            _Word(
                text=_CID_RE.sub("�", w["text"]),
                x0=float(w["x0"]),
                x1=float(w["x1"]),
                top=float(w["top"]),
                bottom=float(w["bottom"]),
                size=float(w.get("size") or 10.0),
                fontname=str(w.get("fontname") or ""),
                stream=min((stream_index.get(id(c), -1) for c in w.get("chars", ())), default=-1),
            )
            for w in clean.extract_words(
                x_tolerance=cfg.word_x_tolerance,
                y_tolerance=cfg.word_y_tolerance,
                keep_blank_chars=False,
                use_text_flow=False,
                extra_attrs=["fontname", "size"],
                return_chars=True,
            )
        ]
        if cfg.rejoin_font_splits:
            words = _rejoin_font_splits(words, cfg.word_x_tolerance)
        words = [w for w in words if w.text.strip()]
        free_words = [w for w in words if not any(_center_in(w, r) for r in table_regions)]

        overlap = self._overlapping_words(free_words, page_number)
        if overlap:
            state.findings.append(overlap)

        segments = self._segments(self._lines(free_words))
        spaced = self._letter_spaced(segments, page_number)
        if spaced:
            state.findings.append(spaced)
        for block in self._blocks(segments):
            state.add_free_block(page_number, block)

        replacement = sum(w.text.count("�") for w in words)
        native_chars = sum(1 for c in clean.chars if c["text"].strip())
        coverage, largest, images = self._images(page, page_number, width, height)
        state.images.extend(images)
        state.pages.append(
            PageMetrics(
                page_number=page_number,
                width=width,
                height=height,
                native_char_count=native_chars,
                native_word_count=len(words),
                image_count=len(images),
                image_coverage=coverage,
                largest_image_ratio=largest,
                vector_graphics_count=len(page.rects) + len(page.lines) + len(page.curves),
                replacement_char_count=replacement,
            )
        )
        for link in page.hyperlinks:
            uri = link.get("uri")
            if not uri:
                continue
            box = BoundingBox(
                x0=_clip(float(link["x0"]), 0, width),
                top=_clip(float(link["top"]), 0, height),
                x1=_clip(float(link["x1"]), 0, width),
                bottom=_clip(float(link["bottom"]), 0, height),
            )
            anchor = " ".join(w.text for w in words if _center_in(w, box)) or None
            state.links.append(
                Hyperlink(uri=str(uri), anchor_text=anchor, page_number=page_number, bbox=box)
            )
        return raw_text

    # ---- tables -----------------------------------------------------------------

    def _find_tables(self, page: Any) -> list[Any]:
        try:
            tables = page.find_tables()
        except Exception:
            return []
        out = []
        for table in tables:
            rows = table.rows
            n_cols = max((len(r.cells) for r in rows), default=0)
            if len(rows) >= self._cfg.table_min_rows and n_cols >= self._cfg.table_min_columns:
                out.append(table)
        return out

    def _add_table(
        self,
        table: Any,
        t_index: int,
        page_number: int,
        state: _DocState,
        chars: list[dict[str, Any]],
    ) -> BoundingBox | None:
        table_id = f"p{page_number}-t{t_index}"
        try:
            content = table.extract()
        except Exception:
            return None
        x0, top, x1, bottom = (float(v) for v in table.bbox)
        region = BoundingBox(x0=x0, top=top, x1=x1, bottom=bottom)
        n_rows = len(table.rows)
        n_cols = max(len(r.cells) for r in table.rows)
        cells: list[TableCell] = []
        for r, row in enumerate(table.rows):
            for c, cell_box in enumerate(row.cells):
                text = content[r][c] if r < len(content) and c < len(content[r]) else None
                if cell_box is None or text is None:
                    continue  # merged / spanned cell
                text = _CID_RE.sub("�", text).strip()
                block_ids: list[str] = []
                if text:
                    cx0, ctop, cx1, cbottom = (float(v) for v in cell_box)
                    inside = [
                        i
                        for i, ch in enumerate(chars)
                        if cx0 <= (float(ch["x0"]) + float(ch["x1"])) / 2 <= cx1
                        and ctop <= (float(ch["top"]) + float(ch["bottom"])) / 2 <= cbottom
                    ]
                    block_id = f"{table_id}-r{r}-c{c}"
                    state.table_blocks.append(
                        (
                            page_number,
                            RawBlock(
                                block_id=block_id,
                                page_number=page_number,
                                structural_element=StructuralElement.TABLE_CELL,
                                text=text,
                                bbox=BoundingBox(x0=cx0, top=ctop, x1=cx1, bottom=cbottom),
                                extraction_index=0,  # re-numbered in _finalize_blocks
                                content_order=min(inside) if inside else None,
                                extraction_method=ExtractionMethod.PDF_TABLE,
                                table_cell=TableCellRef(table_id=table_id, row=r, column=c),
                            ),
                        )
                    )
                    block_ids.append(block_id)
                cells.append(TableCell(row=r, column=c, text=text, block_ids=block_ids))
        state.tables.append(
            Table(
                table_id=table_id,
                page_number=page_number,
                bbox=region,
                row_count=n_rows,
                column_count=n_cols,
                cells=cells,
                extraction_method=ExtractionMethod.PDF_TABLE,
            )
        )
        return region

    # ---- geometry: words -> lines -> segments -> blocks ----------------------------

    def _lines(self, words: list[_Word]) -> list[list[_Word]]:
        lines: list[list[_Word]] = []
        centers: list[float] = []
        for word in sorted(words, key=lambda w: (w.top, w.x0)):
            tol = self._cfg.line_merge_ratio * max(word.size, 1.0)
            for i in range(len(lines) - 1, max(-1, len(lines) - 6), -1):
                if abs(centers[i] - word.cy) <= tol:
                    lines[i].append(word)
                    centers[i] = statistics.fmean(w.cy for w in lines[i])
                    break
            else:
                lines.append([word])
                centers.append(word.cy)
        return [sorted(line, key=lambda w: w.x0) for line in lines]

    def _segments(self, lines: list[list[_Word]]) -> list[_Segment]:
        segments: list[_Segment] = []
        for line in lines:
            start = len(segments)
            current = [line[0]]
            for prev, word in itertools.pairwise(line):
                gap = word.x0 - prev.x1
                if gap > self._cfg.segment_gap_ratio * max(prev.size, word.size):
                    segments.append(_Segment(current))
                    current = [word]
                else:
                    current.append(word)
            segments.append(_Segment(current))
            line_segments = segments[start:]
            if len(line_segments) > 1 and all(
                len(s.text) <= self._layout.row_segment_max_chars for s in line_segments
            ):
                for s in line_segments:
                    s.row_cell = True
        return sorted(segments, key=lambda s: (s.top, s.x0))

    def _blocks(self, segments: list[_Segment]) -> list[_Block]:
        cfg = self._cfg
        blocks: list[_Block] = []
        for seg in segments:
            target: _Block | None = None
            best_gap = float("inf")
            starts_item = _starts_list_item(seg.text)
            for block in blocks:
                last = block.last
                gap = seg.top - last.bottom
                size = max(seg.size, last.size)
                if gap < -0.5 * size or gap > cfg.block_gap_ratio * size:
                    continue
                overlap = min(seg.x1, block.x1) - max(seg.x0, block.x0)
                if overlap <= 0:
                    continue
                if abs(seg.size - last.size) > cfg.font_change_ratio * size:
                    continue
                if seg.bold != last.bold:
                    continue
                if seg.row_cell or last.row_cell:
                    continue  # side-by-side row items (title | date) stay separate
                if _heading_like(last) and last.size > 1.03 * seg.size:
                    continue  # a section heading does not absorb the line below it
                if _heading_like(last) and _is_upper(last.text) and not _is_upper(seg.text):
                    continue
                if starts_item:
                    continue  # every bullet / numbered item starts its own block
                if _starts_list_item(block.segments[0].text) and seg.x0 < block.x0 - 1.0:
                    continue  # outdented line after a list item is not a continuation
                if gap < best_gap:
                    best_gap, target = gap, block
            if target is None:
                blocks.append(_Block([seg]))
            else:
                target.segments.append(seg)
        return blocks

    # ---- findings / metrics ----------------------------------------------------

    def _hidden_text(self, chars: list[dict[str, Any]], page_number: int) -> LayoutFinding | None:
        hidden: list[str] = []
        for ch in chars:
            if not ch["text"].strip():
                continue
            color = ch.get("non_stroking_color")
            white = (
                isinstance(color, tuple | list)
                and len(color) in (1, 3)
                and all(
                    isinstance(v, int | float) and v >= self._cfg.white_text_threshold
                    for v in color
                )
            )
            tiny = float(ch.get("size") or 10.0) < self._cfg.tiny_font_size
            if white or tiny:
                hidden.append(ch["text"])
        if not hidden:
            return None
        sample = _snippet("".join(hidden), 80)
        return LayoutFinding(
            rule_id="LAY-070",
            category=FindingCategory.HIDDEN_TEXT,
            severity=Severity.WARNING,
            explanation=(
                f"{len(hidden)} characters are white or smaller than "
                f"{self._cfg.tiny_font_size}pt and may be invisible to a human reader while "
                "still being extracted (possible keyword stuffing)."
            ),
            evidence=[
                Evidence(
                    origin=EvidenceOrigin.DOCUMENT_LAYOUT, snippet=sample, page_number=page_number
                )
            ],
            page_numbers=[page_number],
            confidence=0.7,
            limitations="Assumes a white page background; text over dark shapes is not checked.",
        )

    def _overlapping_words(self, words: list[_Word], page_number: int) -> LayoutFinding | None:
        ratio = self._layout.overlap_min_ratio
        ordered = sorted(words, key=lambda w: w.x0)
        pairs: list[str] = []
        for i, a in enumerate(ordered):
            for b in ordered[i + 1 :]:
                if b.x0 >= a.x1:
                    break
                ix = min(a.x1, b.x1) - max(a.x0, b.x0)
                iy = min(a.bottom, b.bottom) - max(a.top, b.top)
                if ix <= 0 or iy <= 0:
                    continue
                smaller = min(
                    (a.x1 - a.x0) * (a.bottom - a.top), (b.x1 - b.x0) * (b.bottom - b.top)
                )
                if smaller > 0 and ix * iy / smaller >= ratio:
                    pairs.append(f"{a.text} / {b.text}")
        if not pairs:
            return None
        return LayoutFinding(
            rule_id="LAY-060",
            category=FindingCategory.OVERLAPPING_TEXT,
            severity=Severity.WARNING,
            explanation=(
                f"{len(pairs)} pairs of words overlap on the page; extracted text may be garbled."
            ),
            evidence=[
                Evidence(
                    origin=EvidenceOrigin.DOCUMENT_LAYOUT,
                    snippet=_snippet(p, 80),
                    page_number=page_number,
                )
                for p in pairs[:3]
            ],
            page_numbers=[page_number],
            confidence=0.8,
        )

    def _letter_spaced(self, segments: list[_Segment], page_number: int) -> LayoutFinding | None:
        hits = [
            s.text
            for s in segments
            if len(s.words) >= 4 and sum(len(w.text) == 1 for w in s.words) >= 0.8 * len(s.words)
        ]
        if not hits:
            return None
        return LayoutFinding(
            rule_id="LAY-050",
            category=FindingCategory.SPACING,
            severity=Severity.WARNING,
            explanation=(
                "Letter-spaced text was found; it is extracted as separate letters "
                "(e.g. 'S K I L L S'), which hides the word from keyword search."
            ),
            evidence=[
                Evidence(
                    origin=EvidenceOrigin.DOCUMENT_LAYOUT,
                    snippet=_snippet(h, 80),
                    page_number=page_number,
                )
                for h in hits[:3]
            ],
            page_numbers=[page_number],
            confidence=0.75,
        )

    def _images(
        self, page: Any, page_number: int, width: float, height: float
    ) -> tuple[float, float, list[ImageInfo]]:
        grid = [[False] * _GRID for _ in range(_GRID)]
        page_area = width * height
        infos: list[ImageInfo] = []
        largest = 0.0
        for i, img in enumerate(page.images):
            x0, x1 = _clip(float(img["x0"]), 0, width), _clip(float(img["x1"]), 0, width)
            top, bottom = (
                _clip(float(img["top"]), 0, height),
                _clip(float(img["bottom"]), 0, height),
            )
            if x1 <= x0 or bottom <= top:
                continue
            ratio = min(1.0, (x1 - x0) * (bottom - top) / page_area)
            largest = max(largest, ratio)
            if ratio >= self._scan.scanned_min_image_coverage:
                cls = ImageClassification.FULL_PAGE
            elif ratio <= self._scan.decorative_max_image_ratio:
                cls = ImageClassification.DECORATIVE
            else:
                cls = ImageClassification.CONTENT
            infos.append(
                ImageInfo(
                    image_id=f"p{page_number}-img{i}",
                    page_number=page_number,
                    bbox=BoundingBox(x0=x0, top=top, x1=x1, bottom=bottom),
                    area_ratio=ratio,
                    classification=cls,
                )
            )
            gx0, gx1 = int(x0 / width * _GRID), int(min(_GRID - 1, x1 / width * _GRID))
            gy0, gy1 = int(top / height * _GRID), int(min(_GRID - 1, bottom / height * _GRID))
            for gy in range(gy0, gy1 + 1):
                for gx in range(gx0, gx1 + 1):
                    grid[gy][gx] = True
        covered = sum(sum(row) for row in grid) / (_GRID * _GRID) if infos else 0.0
        return min(1.0, covered), largest, infos

    # ---- document-level passes --------------------------------------------------

    def _mark_running_headers_footers(self, state: _DocState, page_count: int) -> None:
        """Label blocks repeated near the same position on 2+ pages, and page numbers."""
        heights = {p.page_number: p.height for p in state.pages}

        def key(block: _Block) -> str:
            return re.sub(r"\d+", "#", " ".join(s.text for s in block.segments)).lower()

        occurrences: dict[tuple[str, int], set[int]] = {}
        for page_number, block in state.free_blocks:
            occurrences.setdefault((key(block), round(block.top / 6)), set()).add(page_number)
        for page_number, block in state.free_blocks:
            h = heights.get(page_number, 842.0)
            in_top = block.bottom <= h * self._cfg.header_band_ratio * 1.5
            in_bottom = block.top >= h * (1 - self._cfg.footer_band_ratio * 1.5)
            text = " ".join(s.text for s in block.segments).strip()
            repeated = page_count >= 2 and len(occurrences[(key(block), round(block.top / 6))]) >= 2
            page_no = bool(_PAGE_NUMBER_RE.match(text)) and (in_top or in_bottom)
            if (repeated and (in_top or in_bottom)) or page_no:
                state.running[id(block)] = (
                    StructuralElement.HEADER if block.top < h / 2 else StructuralElement.FOOTER
                )

    def _finalize_blocks(self, state: _DocState) -> list[RawBlock]:
        body_sizes = [s.size for _, b in state.free_blocks for s in b.segments for _ in s.words]
        body_size = statistics.median(body_sizes) if body_sizes else 10.0
        out: list[RawBlock] = []
        index = 0
        by_page: dict[int, list[RawBlock]] = {}
        for page_number, block in state.free_blocks:
            lines = [TextLine(text=s.text, bbox=s.bbox()) for s in block.segments]
            text = "\n".join(line.text for line in lines)
            words = [w for s in block.segments for w in s.words]
            size = statistics.median(w.size for w in words)
            bold = sum(is_bold_font(w.fontname) for w in words) * 2 > len(words)
            first = lines[0].text
            if _starts_list_item(first):
                block_type, marker = BlockType.LIST_ITEM, first.split(maxsplit=1)[0]
            elif (
                len(lines) <= 2
                and len(text.split()) <= 8
                and not text.rstrip().endswith((".", ",", ";"))
                and (
                    size >= body_size * 1.15
                    or (bold and text.upper() == text and any(c.isalpha() for c in text))
                )
            ):
                block_type, marker = BlockType.HEADING, None
            else:
                block_type, marker = BlockType.PARAGRAPH, None
            element = state.running.get(id(block), StructuralElement.BODY)
            n = len(by_page.setdefault(page_number, []))
            by_page[page_number].append(
                RawBlock(
                    block_id=f"p{page_number}-b{n:04d}",
                    page_number=page_number,
                    structural_element=element,
                    block_type=block_type,
                    list_marker=marker,
                    text=text,
                    bbox=BoundingBox(x0=block.x0, top=block.top, x1=block.x1, bottom=block.bottom),
                    font=FontInfo(
                        names=sorted({w.fontname for w in words if w.fontname}),
                        size=round(size, 2),
                        bold=bold,
                    ),
                    lines=lines,
                    extraction_index=0,
                    content_order=block.stream,
                    extraction_method=ExtractionMethod.PDF_TEXT_LAYER,
                )
            )
        for page_number, cell_block in state.table_blocks:
            by_page.setdefault(page_number, []).append(cell_block)
        for page_number in sorted(by_page):
            # Extraction order: top-to-bottom, left-to-right (the naive geometric order).
            for raw in sorted(
                by_page[page_number],
                key=lambda b: (b.bbox.top if b.bbox else 0.0, b.bbox.x0 if b.bbox else 0.0),
            ):
                out.append(raw.model_copy(update={"extraction_index": index}))
                index += 1
        return out

    @staticmethod
    def _attach_link_blocks(state: _DocState, blocks: list[RawBlock]) -> None:
        linked: list[Hyperlink] = []
        for link in state.links:
            target = None
            best = 0.0
            lb = link.bbox
            if lb is not None:
                for block in blocks:
                    b = block.bbox
                    if block.page_number != link.page_number or b is None:
                        continue
                    ix = min(lb.x1, b.x1) - max(lb.x0, b.x0)
                    iy = min(lb.bottom, b.bottom) - max(lb.top, b.top)
                    if ix > 0 and iy > 0 and ix * iy > best:
                        best, target = ix * iy, block.block_id
            linked.append(link.model_copy(update={"block_id": target}))
        state.links[:] = linked


@dataclass
class _DocState:
    document_id: str
    free_blocks: list[tuple[int, _Block]] = field(default_factory=list)
    table_blocks: list[tuple[int, RawBlock]] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    links: list[Hyperlink] = field(default_factory=list)
    images: list[ImageInfo] = field(default_factory=list)
    pages: list[PageMetrics] = field(default_factory=list)
    findings: list[LayoutFinding] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failed_pages: list[int] = field(default_factory=list)
    running: dict[int, StructuralElement] = field(default_factory=dict)

    def add_free_block(self, page_number: int, block: _Block) -> None:
        self.free_blocks.append((page_number, block))


def _center_in(word: _Word, box: BoundingBox) -> bool:
    cx = (word.x0 + word.x1) / 2
    return box.x0 <= cx <= box.x1 and box.top <= word.cy <= box.bottom
