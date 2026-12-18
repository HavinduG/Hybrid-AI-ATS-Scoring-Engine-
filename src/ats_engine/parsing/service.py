"""Document parsing orchestration (framework-independent).

``DocumentParsingService.parse_upload`` is the single entry point used by the API:

    validate_upload ─► secure_temp_file ─► [worker process] parse ─► ParsedDocument

Inside the worker: parser.extract ─► page classification ─► optional OCR ─►
layout analysis ─► normalization ─► assembly with character spans.
"""

from __future__ import annotations

import statistics
import time
from pathlib import Path
from typing import Final

from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import (
    ATSEngineError,
    EmptyDocumentError,
    InsufficientExtractionError,
    OCRRequiredError,
    OCRUnavailableError,
    ParsingTimeoutError,
    UnsupportedFileTypeError,
)
from ats_engine.domain.common import ComponentInfo, MediaType, TextSource
from ats_engine.domain.document import (
    BoundingBox,
    CompletenessIndicators,
    DocumentSource,
    ExtractedDocument,
    ExtractionMethod,
    FindingCategory,
    ImageClassification,
    LayoutFinding,
    OCRState,
    OCRStatus,
    PageAnalysis,
    PageContentClass,
    ParsedDocument,
    ParseStatus,
    ProcessingInfo,
    RawBlock,
    Severity,
    TextBlock,
    TextLine,
)
from ats_engine.domain.parsing import OCRResult, PageClassification
from ats_engine.interfaces.parsing import (
    DocumentParser,
    LayoutAnalyzer,
    OCREngine,
    ScannedPageDetector,
    TextNormalizer,
)
from ats_engine.parsing.config import ParsingConfig, cached_parsing_config
from ats_engine.parsing.docx_parser import PythonDocxParser
from ats_engine.parsing.isolation import run_isolated
from ats_engine.parsing.layout import PageContentDetector, XYCutLayoutAnalyzer
from ats_engine.parsing.normalization import UnicodeLayoutNormalizer
from ats_engine.parsing.ocr import TesseractOCREngine
from ats_engine.parsing.pdf_parser import PdfPlumberParser
from ats_engine.security.file_validation import validate_upload
from ats_engine.security.temp_files import secure_temp_file

BLOCK_SEPARATOR: Final = "\n\n"
_SUFFIX: Final = {MediaType.PDF: ".pdf", MediaType.DOCX: ".docx"}


class DocumentParsingService:
    def __init__(
        self,
        settings: Settings,
        config: ParsingConfig | None = None,
        *,
        ocr_engine: OCREngine | None = None,
        normalizer: TextNormalizer | None = None,
        analyzer: LayoutAnalyzer | None = None,
        detector: ScannedPageDetector | None = None,
    ) -> None:
        self.settings = settings
        self.config = config or cached_parsing_config(
            str(settings.parsing_config_dir), settings.parsing_config_version
        )
        self._parsers: dict[MediaType, DocumentParser] = {
            MediaType.PDF: PdfPlumberParser(settings, self.config),
            MediaType.DOCX: PythonDocxParser(settings, self.config),
        }
        self._ocr = ocr_engine or TesseractOCREngine(
            tesseract_cmd=settings.tesseract_cmd,
            language=settings.ocr_language,
            page_segmentation_mode=self.config.ocr.page_segmentation_mode,
        )
        self._normalizer = normalizer or UnicodeLayoutNormalizer(
            join_dash_line_breaks=self.config.normalization.join_dash_line_breaks
        )
        self._analyzer = analyzer or XYCutLayoutAnalyzer(self.config)
        self._detector = detector or PageContentDetector(self.config)

    @property
    def components(self) -> list[ComponentInfo]:
        return [
            *(p.info for p in self._parsers.values()),
            self._detector.info,
            self._ocr.info,
            self._analyzer.info,
            self._normalizer.info,
        ]

    # ------------------------------------------------------------------ entry points

    def parse_upload(self, filename: str | None, content: bytes) -> ParsedDocument:
        """Validate, store temporarily, parse (isolated per settings) and clean up."""
        source = validate_upload(filename, content, self.settings)
        with secure_temp_file(
            content, suffix=_SUFFIX[source.media_type], directory=self.settings.temp_dir
        ) as path:
            return self.parse_file(path, source)

    def parse_file(self, path: Path, source: DocumentSource) -> ParsedDocument:
        if self.settings.parser_isolation is ParserIsolation.IN_PROCESS:
            return self.parse(path, source, isolation="in_process")
        payload = run_isolated(
            _worker_parse,
            (str(path), source.model_dump_json(), self.settings.model_dump_json()),
            timeout=self.settings.parse_timeout_seconds,
            memory_limit_mb=self.settings.parser_memory_limit_mb,
        )
        return ParsedDocument.model_validate_json(payload)

    def parse(
        self,
        path: Path,
        source: DocumentSource,
        *,
        isolation: str = "in_process",
        deadline: float | None = None,
    ) -> ParsedDocument:
        """Parse in the current process (the worker calls this)."""
        start = time.perf_counter()
        parser = self._parsers.get(source.media_type)
        if parser is None:
            raise UnsupportedFileTypeError()
        extracted = parser.extract(path, source)
        _check_deadline(deadline)

        classes = {p.page_number: self._detector.classify(p) for p in extracted.pages}
        ocr_blocks, page_ocr, ocr_status = self._apply_ocr(path, extracted, classes, deadline)
        if ocr_blocks:
            extracted = extracted.model_copy(update={"blocks": [*extracted.blocks, *ocr_blocks]})
        _check_deadline(deadline)

        analysis = self._analyzer.analyze(extracted)
        blocks, reading_text, normalized_text, warnings = self._assemble(
            extracted, analysis.ordered_block_ids, analysis.column_index
        )

        pages = [
            PageAnalysis(
                page_number=m.page_number,
                width=m.width,
                height=m.height,
                native_char_count=m.native_char_count,
                image_coverage=m.image_coverage,
                classification=classes[m.page_number].classification,
                classification_reason=classes[m.page_number].reason,
                needs_ocr=classes[m.page_number].needs_ocr,
                ocr_applied=m.page_number in page_ocr,
                ocr_char_count=page_ocr.get(m.page_number, (0, None))[0],
                ocr_mean_confidence=page_ocr.get(m.page_number, (0, None))[1],
                column_count=analysis.page_column_counts.get(m.page_number),
            )
            for m in extracted.pages
        ]
        findings = [*analysis.findings, *self._page_findings(pages, ocr_status)]
        status = self._status(extracted, pages, reading_text, ocr_status)
        completeness = CompletenessIndicators(
            page_count=extracted.page_count,
            pages_with_text=sum(1 for p in pages if p.native_char_count or p.ocr_char_count),
            pages_requiring_ocr=sum(1 for p in pages if p.needs_ocr),
            pages_without_text=sum(
                1 for p in pages if not p.native_char_count and not p.ocr_char_count
            ),
            native_char_count=sum(
                len(b.raw_text) for b in blocks if b.source is TextSource.NATIVE_TEXT
            ),
            ocr_char_count=sum(len(b.raw_text) for b in blocks if b.source is TextSource.OCR),
            replacement_char_count=reading_text.count("�"),
            unsupported_elements=extracted.unsupported_elements,
        )
        return ParsedDocument(
            document_id=extracted.document_id,
            source=source,
            status=status,
            page_count=extracted.page_count,
            raw_text=extracted.raw_text,
            reading_order_text=reading_text,
            normalized_text=normalized_text,
            blocks=blocks,
            tables=extracted.tables,
            hyperlinks=extracted.hyperlinks,
            images=extracted.images,
            pages=pages,
            layout=analysis.summary,
            findings=findings,
            ocr=ocr_status,
            completeness=completeness,
            warnings=[*extracted.warnings, *warnings],
            limitations=extracted.limitations,
            processing=ProcessingInfo(
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
                isolation=isolation,
                parser=parser.info.name,
                parser_version=parser.info.version,
                normalizer_version=self._normalizer.info.version,
                layout_analyzer_version=self._analyzer.info.version,
                parsing_config_version=self.config.config_version,
            ),
        )

    # ------------------------------------------------------------------ assembly

    def _assemble(
        self, extracted: ExtractedDocument, order: list[str], column_index: dict[str, int]
    ) -> tuple[list[TextBlock], str, str, list[str]]:
        by_id = {b.block_id: b for b in extracted.blocks}
        warnings: list[str] = []
        seen: set[str] = set()
        ordered: list[RawBlock] = []
        for block_id in order:
            if block_id in by_id and block_id not in seen:
                seen.add(block_id)
                ordered.append(by_id[block_id])
        missing = [b for b in extracted.blocks if b.block_id not in seen]
        if missing:
            warnings.append(f"{len(missing)} block(s) had no reading position and were appended.")
            ordered.extend(sorted(missing, key=lambda b: b.extraction_index))

        raw_parts: list[str] = []
        norm_parts: list[str] = []
        pos = npos = 0
        blocks: list[TextBlock] = []
        for i, b in enumerate(ordered):
            if i:
                pos += len(BLOCK_SEPARATOR)
                npos += len(BLOCK_SEPARATOR)
            normalized = self._normalizer.normalize(b.text).text
            blocks.append(
                TextBlock(
                    block_id=b.block_id,
                    document_id=extracted.document_id,
                    page_number=b.page_number,
                    structural_element=b.structural_element,
                    block_type=b.block_type,
                    heading_level=b.heading_level,
                    list_marker=b.list_marker,
                    list_level=b.list_level,
                    raw_text=b.text,
                    normalized_text=normalized,
                    bbox=b.bbox,
                    font=b.font,
                    lines=b.lines,
                    extraction_index=b.extraction_index,
                    reading_order=i,
                    column_index=column_index.get(b.block_id),
                    source=b.source,
                    extraction_method=b.extraction_method,
                    ocr_confidence=b.ocr_confidence,
                    table_cell=b.table_cell,
                    char_start=pos,
                    char_end=pos + len(b.text),
                    norm_start=npos,
                    norm_end=npos + len(normalized),
                    parser=extracted.parser,
                    parser_version=extracted.parser_version,
                )
            )
            raw_parts.append(b.text)
            norm_parts.append(normalized)
            pos += len(b.text)
            npos += len(normalized)
        return blocks, BLOCK_SEPARATOR.join(raw_parts), BLOCK_SEPARATOR.join(norm_parts), warnings

    # ------------------------------------------------------------------ OCR

    def _apply_ocr(
        self,
        path: Path,
        extracted: ExtractedDocument,
        classes: dict[int, PageClassification],
        deadline: float | None,
    ) -> tuple[list[RawBlock], dict[int, tuple[int, float | None]], OCRStatus]:
        needed = sorted(n for n, c in classes.items() if c.needs_ocr)
        lang = self.settings.ocr_language
        if extracted.source.media_type is MediaType.DOCX:
            text = sum(len(b.text.strip()) for b in extracted.blocks)
            if extracted.images and text < self.config.scanned_detection.min_text_chars:
                return (
                    [],
                    {},
                    OCRStatus(
                        state=OCRState.NOT_SUPPORTED,
                        message=(
                            "The DOCX contains images but little text; OCR of DOCX images "
                            "is not supported."
                        ),
                    ),
                )
            return [], {}, OCRStatus(state=OCRState.NOT_REQUIRED)
        if not needed:
            return [], {}, OCRStatus(state=OCRState.NOT_REQUIRED)
        if not self.settings.ocr_enabled:
            return (
                [],
                {},
                OCRStatus(
                    state=OCRState.DISABLED,
                    pages_requiring_ocr=needed,
                    message=(
                        f"{len(needed)} page(s) may contain text in images, but OCR is "
                        "disabled (ATS_OCR_ENABLED=false)."
                    ),
                ),
            )
        if not self._ocr.is_available():
            return (
                [],
                {},
                OCRStatus(
                    state=OCRState.UNAVAILABLE,
                    engine=self._ocr.info.name,
                    language=lang,
                    pages_requiring_ocr=needed,
                    message=(
                        "OCR is enabled but the Tesseract binary was not found. Install "
                        "Tesseract or set ATS_TESSERACT_CMD."
                    ),
                ),
            )

        start = time.perf_counter()
        budget_end = start + self.settings.ocr_timeout_seconds
        if deadline is not None:
            budget_end = min(budget_end, deadline)
        to_process = needed[: self.settings.ocr_max_pages]
        native_boxes = _native_boxes(extracted.blocks)
        metrics = {p.page_number: p for p in extracted.pages}
        new_blocks: list[RawBlock] = []
        page_ocr: dict[int, tuple[int, float | None]] = {}
        failed: list[int] = []
        timed_out = False
        next_index = len(extracted.blocks)
        dpi = self.config.ocr.dpi
        mixed_ratio = self.config.scanned_detection.mixed_min_image_ratio
        import io

        import pdfplumber

        with pdfplumber.open(path) as pdf:
            for n in to_process:
                remaining = budget_end - time.perf_counter()
                if remaining <= 0:
                    timed_out = True
                    break
                page = pdf.pages[n - 1]
                cls = classes[n].classification
                m = metrics[n]
                if cls is PageContentClass.SCANNED:
                    regions = [BoundingBox(x0=0, top=0, x1=m.width, bottom=m.height)]
                else:
                    regions = [
                        img.bbox
                        for img in extracted.images
                        if img.page_number == n
                        and img.bbox is not None
                        and (img.area_ratio or 0) >= mixed_ratio
                        and img.classification is not ImageClassification.DECORATIVE
                    ]
                words_total = 0
                confs: list[float] = []
                try:
                    for r_index, region in enumerate(regions):
                        remaining = budget_end - time.perf_counter()
                        if remaining <= 0:
                            raise ParsingTimeoutError()
                        crop = page.crop((region.x0, region.top, region.x1, region.bottom))
                        image = crop.to_image(resolution=dpi).original
                        buffer = io.BytesIO()
                        image.save(buffer, format="PNG")
                        result = self._ocr.recognize(buffer.getvalue(), timeout_seconds=remaining)
                        blocks = _ocr_blocks(
                            result,
                            n,
                            region,
                            dpi,
                            native_boxes.get(n, []),
                            self.config.ocr.dedupe_overlap_ratio,
                            f"p{n}-ocr{r_index}",
                            next_index,
                        )
                        next_index += len(blocks)
                        new_blocks.extend(blocks)
                        for b in blocks:
                            words_total += len(b.text)
                            if b.ocr_confidence is not None:
                                confs.append(b.ocr_confidence)
                except ParsingTimeoutError:
                    timed_out = True
                    break
                except ATSEngineError:
                    failed.append(n)
                    continue
                page_ocr[n] = (words_total, round(statistics.fmean(confs), 4) if confs else None)
        processed = sorted(page_ocr)
        if timed_out and not processed:
            state = OCRState.TIMEOUT
        elif not processed:
            state = OCRState.FAILED
        elif processed == needed:
            state = OCRState.APPLIED
        else:
            state = OCRState.PARTIAL
        all_conf = [c for _, c in page_ocr.values() if c is not None]
        skipped = [n for n in needed if n not in to_process]
        message_parts = []
        if skipped:
            message_parts.append(
                f"{len(skipped)} page(s) exceeded ATS_OCR_MAX_PAGES and were not processed."
            )
        if failed:
            message_parts.append(f"OCR failed on page(s) {failed}.")
        if timed_out:
            message_parts.append("The OCR time budget was exhausted.")
        return (
            new_blocks,
            page_ocr,
            OCRStatus(
                state=state,
                engine=self._ocr.info.name,
                engine_version=self._ocr.engine_version(),
                language=lang,
                pages_requiring_ocr=needed,
                pages_processed=processed,
                mean_confidence=round(statistics.fmean(all_conf), 4) if all_conf else None,
                duration_ms=round((time.perf_counter() - start) * 1000, 2),
                message=" ".join(message_parts),
            ),
        )

    # ------------------------------------------------------------------ status

    def _status(
        self,
        extracted: ExtractedDocument,
        pages: list[PageAnalysis],
        reading_text: str,
        ocr: OCRStatus,
    ) -> ParseStatus:
        chars = sum(1 for c in reading_text if not c.isspace() and c != "�")
        if chars < self.config.scanned_detection.min_text_chars:
            return ParseStatus.INSUFFICIENT_EXTRACTION
        scanned_unread = any(
            p.classification is PageContentClass.SCANNED and not p.ocr_applied for p in pages
        )
        failed = any(f.rule_id == "LAY-090" for f in extracted.findings)
        if scanned_unread or failed or ocr.state is OCRState.NOT_SUPPORTED:
            return ParseStatus.PARTIAL
        return ParseStatus.SUCCESS

    def _page_findings(self, pages: list[PageAnalysis], ocr: OCRStatus) -> list[LayoutFinding]:
        findings: list[LayoutFinding] = []

        def pages_of(cls: PageContentClass) -> list[PageAnalysis]:
            return [p for p in pages if p.classification is cls]

        scanned = pages_of(PageContentClass.SCANNED)
        if scanned:
            unread = [p.page_number for p in scanned if not p.ocr_applied]
            findings.append(
                LayoutFinding(
                    rule_id="LAY-080",
                    category=FindingCategory.SCANNED_CONTENT,
                    severity=Severity.WARNING if unread else Severity.INFO,
                    explanation=(
                        f"{len(scanned)} page(s) appear to be scanned images with no text layer. "
                        + (
                            f"Their text was not extracted (OCR {ocr.state.value})."
                            if unread
                            else "Their text was read with OCR; OCR text may contain "
                            "recognition errors."
                        )
                    ),
                    page_numbers=[p.page_number for p in scanned],
                    confidence=0.85,
                    limitations=(
                        "Detection uses text-layer size and image coverage, not image content."
                    ),
                )
            )
        mixed = pages_of(PageContentClass.MIXED)
        if mixed:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-081",
                    category=FindingCategory.MISSING_TEXT,
                    severity=Severity.INFO,
                    explanation=(
                        "Page(s) combine a text layer with a large image that may contain "
                        "additional text"
                        + (
                            " (OCR applied to the image regions)."
                            if any(p.ocr_applied for p in mixed)
                            else "."
                        )
                    ),
                    page_numbers=[p.page_number for p in mixed],
                    confidence=0.6,
                )
            )
        empty = pages_of(PageContentClass.EMPTY)
        if empty:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-085",
                    category=FindingCategory.EMPTY_PAGE,
                    severity=Severity.INFO,
                    explanation=f"{len(empty)} empty page(s).",
                    page_numbers=[p.page_number for p in empty],
                    confidence=1.0,
                )
            )
        low = pages_of(PageContentClass.INSUFFICIENT_TEXT)
        if low:
            findings.append(
                LayoutFinding(
                    rule_id="LAY-087",
                    category=FindingCategory.MISSING_TEXT,
                    severity=Severity.INFO,
                    explanation=f"{len(low)} page(s) contain very little text.",
                    page_numbers=[p.page_number for p in low],
                    confidence=0.8,
                )
            )
        if (
            ocr.mean_confidence is not None
            and ocr.mean_confidence < self.config.ocr.low_confidence_threshold
        ):
            findings.append(
                LayoutFinding(
                    rule_id="LAY-088",
                    category=FindingCategory.SCANNED_CONTENT,
                    severity=Severity.WARNING,
                    explanation=(
                        f"Mean OCR confidence is low ({ocr.mean_confidence:.2f}); OCR text "
                        "is likely to contain errors."
                    ),
                    page_numbers=ocr.pages_processed,
                    confidence=1.0,
                )
            )
        return findings


def ensure_usable(document: ParsedDocument) -> ParsedDocument:
    """Raise the precise API error for documents that yielded no usable text."""
    if document.status is not ParseStatus.INSUFFICIENT_EXTRACTION:
        return document
    has_text = bool(document.reading_order_text.strip())
    if document.ocr.state is OCRState.UNAVAILABLE:
        raise OCRUnavailableError()
    if document.ocr.state is OCRState.DISABLED and document.is_likely_scanned:
        raise OCRRequiredError()
    if not has_text and (
        not document.pages
        or all(p.classification is PageContentClass.EMPTY for p in document.pages)
    ):
        raise EmptyDocumentError("The document contains no extractable text.")
    raise InsufficientExtractionError()


def _check_deadline(deadline: float | None) -> None:
    if deadline is not None and time.perf_counter() > deadline:
        raise ParsingTimeoutError()


def _native_boxes(blocks: list[RawBlock]) -> dict[int, list[BoundingBox]]:
    out: dict[int, list[BoundingBox]] = {}
    for b in blocks:
        if b.page_number is None:
            continue
        boxes = [line.bbox for line in b.lines] or ([b.bbox] if b.bbox else [])
        out.setdefault(b.page_number, []).extend(boxes)
    return out


def _ocr_blocks(
    result: OCRResult,
    page_number: int,
    region: BoundingBox,
    dpi: int,
    native: list[BoundingBox],
    dedupe_ratio: float,
    prefix: str,
    start_index: int,
) -> list[RawBlock]:
    """Convert OCR words to blocks in PDF coordinates, dropping words that duplicate
    native text (same position)."""
    scale = 72.0 / dpi
    groups: dict[tuple[int, int], dict[int, list[tuple[str, BoundingBox, float | None]]]] = {}
    for w in result.words:
        box = BoundingBox(
            x0=region.x0 + w.left * scale,
            top=region.top + w.top * scale,
            x1=region.x0 + (w.left + w.width) * scale,
            bottom=region.top + (w.top + w.height) * scale,
        )
        if _overlaps_any(box, native, dedupe_ratio):
            continue
        groups.setdefault((w.block_num, w.par_num), {}).setdefault(w.line_num, []).append(
            (w.text, box, w.confidence)
        )
    blocks: list[RawBlock] = []
    for k, key in enumerate(sorted(groups)):
        lines: list[TextLine] = []
        confs: list[float] = []
        for line_num in sorted(groups[key]):
            items = sorted(groups[key][line_num], key=lambda t: t[1].x0)
            confs.extend(c for _, _, c in items if c is not None)
            lines.append(
                TextLine(
                    text=" ".join(t for t, _, _ in items),
                    bbox=BoundingBox(
                        x0=min(b.x0 for _, b, _ in items),
                        top=min(b.top for _, b, _ in items),
                        x1=max(b.x1 for _, b, _ in items),
                        bottom=max(b.bottom for _, b, _ in items),
                    ),
                )
            )
        if not lines:
            continue
        blocks.append(
            RawBlock(
                block_id=f"{prefix}-{k:03d}",
                page_number=page_number,
                text="\n".join(line.text for line in lines),
                bbox=BoundingBox(
                    x0=min(line.bbox.x0 for line in lines),
                    top=min(line.bbox.top for line in lines),
                    x1=max(line.bbox.x1 for line in lines),
                    bottom=max(line.bbox.bottom for line in lines),
                ),
                lines=lines,
                extraction_index=start_index + len(blocks),
                source=TextSource.OCR,
                extraction_method=ExtractionMethod.OCR,
                ocr_confidence=round(statistics.fmean(confs), 4) if confs else None,
            )
        )
    return blocks


def _overlaps_any(box: BoundingBox, others: list[BoundingBox], ratio: float) -> bool:
    area = box.area
    if area <= 0:
        return False
    for o in others:
        ix = min(box.x1, o.x1) - max(box.x0, o.x0)
        iy = min(box.bottom, o.bottom) - max(box.top, o.top)
        if ix > 0 and iy > 0 and ix * iy / area >= ratio:
            return True
    return False


# ---------------------------------------------------------------------- worker


def _worker_parse(path: str, source_json: str, settings_json: str) -> str:
    """Entry point executed inside the isolated worker process."""
    settings = Settings.model_validate_json(settings_json)
    source = DocumentSource.model_validate_json(source_json)
    service = DocumentParsingService(settings)
    deadline = time.perf_counter() + settings.parse_timeout_seconds
    document = service.parse(Path(path), source, isolation="subprocess", deadline=deadline)
    return document.model_dump_json()
