"""Document schemas: validated uploads, raw extraction output and the parsed document.

Pipeline data flow::

    DocumentSource ─► DocumentParser ─► ExtractedDocument (blocks in extraction order)
                   ─► ScannedPageDetector / OCR ─► LayoutAnalyzer (reading order, findings)
                   ─► TextNormalizer ─► ParsedDocument (final, traceable output)

Rules encoded here:

* Geometry (``bbox``) and ``page_number`` are optional because DOCX files carry no
  rendered pagination. Parsers must leave them ``None``, never invent them.
* Every block keeps its original text (``raw_text``) next to ``normalized_text`` and
  character spans into both document-level texts, so later evidence can point back to
  the exact source.
* Completeness indicators are heuristics, explicitly marked as estimates. They are not
  measured accuracy.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import Field, model_validator

from ats_engine.domain.common import DomainModel, MediaType, NonEmptyStr, TextSource, UnitInterval
from ats_engine.domain.evidence import Evidence

PageNumber = Annotated[int, Field(ge=1)]
NonNegInt = Annotated[int, Field(ge=0)]


class DocumentSource(DomainModel):
    """Metadata of an upload that passed security validation. Holds no content."""

    filename: NonEmptyStr  # sanitised basename only
    media_type: MediaType
    size_bytes: Annotated[int, Field(gt=0)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]

    @property
    def document_id(self) -> str:
        """Deterministic id derived from content, independent of filename and time."""
        return f"doc-{self.sha256[:16]}"


class BoundingBox(DomainModel):
    """Position on a page in PDF points (1/72 inch), origin top-left."""

    x0: float
    top: float
    x1: float
    bottom: float

    @model_validator(mode="after")
    def _check_order(self) -> BoundingBox:
        if self.x1 < self.x0 or self.bottom < self.top:
            raise ValueError("bounding box coordinates are inverted")
        return self

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.bottom - self.top

    @property
    def area(self) -> float:
        return self.width * self.height


# ----------------------------------------------------------------------------- blocks


class StructuralElement(StrEnum):
    BODY = "body"
    HEADER = "header"
    FOOTER = "footer"
    TABLE_CELL = "table_cell"
    TEXT_BOX = "text_box"


class BlockType(StrEnum):
    PARAGRAPH = "paragraph"
    HEADING = "heading"
    LIST_ITEM = "list_item"
    OTHER = "other"


class ExtractionMethod(StrEnum):
    PDF_TEXT_LAYER = "pdf_text_layer"
    PDF_TABLE = "pdf_table"
    DOCX_XML = "docx_xml"
    OCR = "ocr"


class FontInfo(DomainModel):
    names: list[str] = Field(default_factory=list)  # distinct font names, sorted
    size: Annotated[float, Field(gt=0)] | None = None  # median size in points
    bold: bool | None = None  # None when unknown


class TextLine(DomainModel):
    """A visual line (PDF/OCR only)."""

    text: str
    bbox: BoundingBox


class TableCellRef(DomainModel):
    table_id: NonEmptyStr
    row: NonNegInt
    column: NonNegInt
    nesting_level: NonNegInt = 0


class RawBlock(DomainModel):
    """A block of text as produced by a parser, before layout analysis."""

    block_id: NonEmptyStr  # deterministic, e.g. "p1-b0007" or "d-body-0012"
    page_number: PageNumber | None = None
    structural_element: StructuralElement = StructuralElement.BODY
    block_type: BlockType = BlockType.PARAGRAPH
    heading_level: NonNegInt | None = None
    list_marker: str | None = None
    list_level: NonNegInt | None = None
    text: str
    bbox: BoundingBox | None = None
    font: FontInfo | None = None
    lines: list[TextLine] = Field(default_factory=list)
    extraction_index: NonNegInt
    # PDF only: position of the block's first glyph in the page's content stream (the
    # order in which the producer drew the text). None when unknown (DOCX, OCR).
    content_order: NonNegInt | None = None
    source: TextSource = TextSource.NATIVE_TEXT
    extraction_method: ExtractionMethod
    ocr_confidence: UnitInterval | None = None
    table_cell: TableCellRef | None = None

    @model_validator(mode="after")
    def _check(self) -> RawBlock:
        if self.source is TextSource.NATIVE_TEXT and self.ocr_confidence is not None:
            raise ValueError("ocr_confidence is only valid for OCR text")
        if (self.extraction_method is ExtractionMethod.OCR) != (self.source is TextSource.OCR):
            raise ValueError("OCR extraction method and OCR source must agree")
        if self.table_cell is not None and self.structural_element not in {
            StructuralElement.TABLE_CELL,
            StructuralElement.HEADER,
            StructuralElement.FOOTER,
            StructuralElement.TEXT_BOX,
        }:
            raise ValueError("table_cell reference requires a table-capable structural element")
        return self


class TextBlock(DomainModel):
    """Final, traceable block. Spans index into the ParsedDocument's texts."""

    block_id: NonEmptyStr
    document_id: NonEmptyStr
    page_number: PageNumber | None = None
    structural_element: StructuralElement
    block_type: BlockType
    heading_level: NonNegInt | None = None
    list_marker: str | None = None
    list_level: NonNegInt | None = None
    raw_text: str
    normalized_text: str
    bbox: BoundingBox | None = None
    font: FontInfo | None = None
    lines: list[TextLine] = Field(default_factory=list)
    extraction_index: NonNegInt
    reading_order: NonNegInt
    column_index: NonNegInt | None = None
    source: TextSource
    extraction_method: ExtractionMethod
    ocr_confidence: UnitInterval | None = None
    table_cell: TableCellRef | None = None
    char_start: NonNegInt  # span of raw_text within ParsedDocument.reading_order_text
    char_end: NonNegInt
    norm_start: NonNegInt  # span of normalized_text within ParsedDocument.normalized_text
    norm_end: NonNegInt
    parser: NonEmptyStr
    parser_version: NonEmptyStr

    @model_validator(mode="after")
    def _check(self) -> TextBlock:
        if self.char_end - self.char_start != len(self.raw_text):
            raise ValueError("char span length must equal raw_text length")
        if self.norm_end - self.norm_start != len(self.normalized_text):
            raise ValueError("normalized span length must equal normalized_text length")
        return self


# ----------------------------------------------------------------------------- structure


class TableCell(DomainModel):
    row: NonNegInt
    column: NonNegInt
    row_span: Annotated[int, Field(ge=1)] = 1
    col_span: Annotated[int, Field(ge=1)] = 1
    text: str
    block_ids: list[str] = Field(default_factory=list)
    nested_table_ids: list[str] = Field(default_factory=list)


class Table(DomainModel):
    table_id: NonEmptyStr
    page_number: PageNumber | None = None
    bbox: BoundingBox | None = None
    nesting_level: NonNegInt = 0
    parent_table_id: str | None = None
    row_count: NonNegInt
    column_count: NonNegInt
    cells: list[TableCell] = Field(default_factory=list)
    extraction_method: ExtractionMethod

    @model_validator(mode="after")
    def _check(self) -> Table:
        if (self.nesting_level == 0) != (self.parent_table_id is None):
            raise ValueError("nested tables need a parent_table_id and vice versa")
        for cell in self.cells:
            if cell.row >= self.row_count or cell.column >= self.column_count:
                raise ValueError("table cell lies outside the table dimensions")
        return self


class Hyperlink(DomainModel):
    """A link found in the document. Links are recorded, never fetched."""

    uri: NonEmptyStr
    anchor_text: str | None = None
    page_number: PageNumber | None = None
    bbox: BoundingBox | None = None
    block_id: str | None = None
    is_internal: bool = False  # bookmark / in-document anchor


class ImageClassification(StrEnum):
    DECORATIVE = "decorative"  # small icons, separators, logos
    CONTENT = "content"  # a sizeable picture (e.g. a photo or a chart)
    FULL_PAGE = "full_page"  # page-sized image, typical of scans


class ImageInfo(DomainModel):
    image_id: NonEmptyStr
    page_number: PageNumber | None = None
    bbox: BoundingBox | None = None
    area_ratio: UnitInterval | None = None  # share of page area (PDF only)
    classification: ImageClassification | None = None  # None when geometry is unknown
    anchored: bool | None = None  # DOCX: floating (anchored) vs inline


# ----------------------------------------------------------------------------- pages


class PageMetrics(DomainModel):
    """Measurements a parser takes per PDF page (inputs to scanned-page detection)."""

    page_number: PageNumber
    width: Annotated[float, Field(gt=0)]
    height: Annotated[float, Field(gt=0)]
    native_char_count: NonNegInt
    native_word_count: NonNegInt
    image_count: NonNegInt
    image_coverage: UnitInterval  # union-approximated share of page area covered by images
    largest_image_ratio: UnitInterval
    vector_graphics_count: NonNegInt
    replacement_char_count: NonNegInt  # U+FFFD and "(cid:N)" glyphs


class PageContentClass(StrEnum):
    TEXT = "text"  # readable text layer
    SCANNED = "scanned"  # image-only (or nearly) page: text needs OCR
    MIXED = "mixed"  # readable text plus a large image region that may contain text
    EMPTY = "empty"  # nothing on the page
    INSUFFICIENT_TEXT = "insufficient_text"  # little text, no large image: not a scan


class PageAnalysis(DomainModel):
    page_number: PageNumber
    width: float
    height: float
    native_char_count: NonNegInt
    image_coverage: UnitInterval
    classification: PageContentClass
    classification_reason: NonEmptyStr
    needs_ocr: bool
    ocr_applied: bool = False
    ocr_char_count: NonNegInt = 0
    ocr_mean_confidence: UnitInterval | None = None
    column_count: NonNegInt | None = None


# ----------------------------------------------------------------------------- findings


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class FindingCategory(StrEnum):
    COLUMNS = "columns"
    READING_ORDER = "reading_order"
    TABLES = "tables"
    TEXT_BOXES = "text_boxes"
    IMAGES = "images"
    HEADER_FOOTER = "header_footer"
    OVERLAPPING_TEXT = "overlapping_text"
    EMPTY_PAGE = "empty_page"
    SPACING = "spacing"
    DECORATIVE = "decorative"
    MISSING_TEXT = "missing_text"
    CORRUPTED_CHARACTERS = "corrupted_characters"
    HIDDEN_TEXT = "hidden_text"
    STRUCTURE = "structure"
    SCANNED_CONTENT = "scanned_content"
    UNSUPPORTED_ELEMENT = "unsupported_element"
    HYPERLINKS = "hyperlinks"


class LayoutFinding(DomainModel):
    """A diagnostic observation. Phase 2 findings never change any score."""

    rule_id: Annotated[str, Field(pattern=r"^LAY-\d{3}$")]
    category: FindingCategory
    severity: Severity
    explanation: NonEmptyStr
    evidence: list[Evidence] = Field(default_factory=list)
    page_numbers: list[PageNumber] = Field(default_factory=list)
    block_ids: list[str] = Field(default_factory=list)
    confidence: UnitInterval | None = None  # heuristic detection confidence, not accuracy
    limitations: str = ""


class LayoutType(StrEnum):
    SINGLE_COLUMN = "single_column"
    MULTI_COLUMN = "multi_column"
    UNKNOWN = "unknown"  # e.g. no text, or DOCX without geometry


class LayoutSummary(DomainModel):
    layout_type: LayoutType
    max_column_count: NonNegInt | None = None
    has_tables: bool = False
    has_nested_tables: bool = False
    has_text_boxes: bool = False
    has_header_footer_text: bool = False
    has_images: bool = False
    has_hyperlinks: bool = False
    docx_section_column_counts: list[int] = Field(default_factory=list)


# ----------------------------------------------------------------------------- OCR / status


class OCRState(StrEnum):
    DISABLED = "disabled"  # OCR switched off in settings
    NOT_REQUIRED = "not_required"  # every page has a readable text layer
    APPLIED = "applied"  # every page that needed OCR was processed
    PARTIAL = "partial"  # some pages processed, some failed / over limit
    UNAVAILABLE = "unavailable"  # enabled but Tesseract not installed
    FAILED = "failed"
    TIMEOUT = "timeout"
    NOT_SUPPORTED = "not_supported"  # e.g. images inside DOCX


class OCRStatus(DomainModel):
    state: OCRState
    engine: str | None = None
    engine_version: str | None = None
    language: str | None = None
    pages_requiring_ocr: list[PageNumber] = Field(default_factory=list)
    pages_processed: list[PageNumber] = Field(default_factory=list)
    mean_confidence: UnitInterval | None = None
    duration_ms: Annotated[float, Field(ge=0)] | None = None
    message: str = ""


class ParseStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL = "partial"  # text extracted, but some content could not be (e.g. scanned page)
    FAILED = "failed"
    UNSUPPORTED = "unsupported"
    INSUFFICIENT_EXTRACTION = "insufficient_extraction"


class CompletenessIndicators(DomainModel):
    """Heuristic signals about how complete the extraction is likely to be."""

    is_estimate: Literal[True] = True
    note: str = (
        "Heuristic indicators computed from the document itself. They are not measured "
        "extraction accuracy; see the evaluation reports for measured results."
    )
    page_count: NonNegInt | None = None
    pages_with_text: NonNegInt = 0
    pages_requiring_ocr: NonNegInt = 0
    pages_without_text: NonNegInt = 0
    native_char_count: NonNegInt = 0
    ocr_char_count: NonNegInt = 0
    replacement_char_count: NonNegInt = 0
    unsupported_elements: list[str] = Field(default_factory=list)


class ProcessingInfo(DomainModel):
    """Variable metadata: excluded from repeatability comparisons."""

    duration_ms: Annotated[float, Field(ge=0)]
    isolation: str
    parser: NonEmptyStr
    parser_version: NonEmptyStr
    normalizer_version: NonEmptyStr
    layout_analyzer_version: NonEmptyStr
    parsing_config_version: NonEmptyStr


# ----------------------------------------------------------------------------- documents


class ExtractedDocument(DomainModel):
    """Parser output: content in extraction order, no reading order, no normalization."""

    document_id: NonEmptyStr
    source: DocumentSource
    page_count: NonNegInt | None = None
    raw_text: str  # parser's native extraction order (PDF: content-stream order)
    blocks: list[RawBlock] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    hyperlinks: list[Hyperlink] = Field(default_factory=list)
    images: list[ImageInfo] = Field(default_factory=list)
    pages: list[PageMetrics] = Field(default_factory=list)
    findings: list[LayoutFinding] = Field(default_factory=list)
    docx_section_column_counts: list[int] = Field(default_factory=list)
    unsupported_elements: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    parser: NonEmptyStr
    parser_version: NonEmptyStr

    @model_validator(mode="after")
    def _check(self) -> ExtractedDocument:
        ids = [b.block_id for b in self.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("block ids must be unique")
        if self.page_count is not None:
            for block in self.blocks:
                if block.page_number is not None and block.page_number > self.page_count:
                    raise ValueError("block references a page beyond page_count")
        return self


class ParsedDocument(DomainModel):
    document_id: NonEmptyStr
    source: DocumentSource
    status: ParseStatus
    page_count: NonNegInt | None = None  # None for DOCX: no reliable pagination
    raw_text: str
    reading_order_text: str
    normalized_text: str
    blocks: list[TextBlock] = Field(default_factory=list)  # sorted by reading_order
    tables: list[Table] = Field(default_factory=list)
    hyperlinks: list[Hyperlink] = Field(default_factory=list)
    images: list[ImageInfo] = Field(default_factory=list)
    pages: list[PageAnalysis] = Field(default_factory=list)
    layout: LayoutSummary
    findings: list[LayoutFinding] = Field(default_factory=list)
    ocr: OCRStatus
    completeness: CompletenessIndicators
    warnings: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    processing: ProcessingInfo

    @model_validator(mode="after")
    def _check(self) -> ParsedDocument:
        ids = [b.block_id for b in self.blocks]
        if len(ids) != len(set(ids)):
            raise ValueError("block ids must be unique")
        if [b.reading_order for b in self.blocks] != list(range(len(self.blocks))):
            raise ValueError("blocks must be sorted by a contiguous reading_order")
        for block in self.blocks:
            if self.reading_order_text[block.char_start : block.char_end] != block.raw_text:
                raise ValueError(f"block {block.block_id} span does not match reading_order_text")
            if self.normalized_text[block.norm_start : block.norm_end] != block.normalized_text:
                raise ValueError(f"block {block.block_id} span does not match normalized_text")
        return self

    @property
    def is_likely_scanned(self) -> bool:
        return any(p.classification is PageContentClass.SCANNED for p in self.pages)

    def deterministic_view(self) -> dict[str, object]:
        """Content used for repeatability checks: everything except processing metadata."""
        return self.model_dump(mode="json", exclude={"processing": True, "ocr": {"duration_ms"}})
