"""OCR orchestration with a scripted engine (Tesseract itself is optional and usually absent)."""

from __future__ import annotations

import io
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ats_engine.core.config import Settings
from ats_engine.core.errors import (
    OCRRequiredError,
    OCRUnavailableError,
    ParsingFailedError,
    ParsingTimeoutError,
)
from ats_engine.domain.common import TextSource
from ats_engine.domain.document import ExtractionMethod, OCRState, ParsedDocument, ParseStatus
from ats_engine.domain.parsing import OCRResult, OCRWord
from ats_engine.interfaces.base import ComponentInfo
from ats_engine.interfaces.parsing import OCREngine
from ats_engine.parsing.ocr import TesseractOCREngine
from ats_engine.parsing.service import DocumentParsingService, ensure_usable
from ats_engine.security.file_validation import validate_upload
from tests.parsing.builders import H, W, lines_at, pdf_bytes

DPI = 300  # config/parsing/v1.0.0.yaml ocr.dpi
PX = DPI / 72


def _image(width_pt: float, height_pt: float) -> Any:
    from PIL import Image

    img = Image.new("RGB", (int(width_pt), int(height_pt)), (235, 235, 235))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    from reportlab.lib.utils import ImageReader

    return ImageReader(buf)


def scanned_pdf(pages: int = 1) -> bytes:
    def page(c: Any) -> None:
        c.drawImage(_image(W, H), 0, 0, W, H)

    return pdf_bytes(*([page] * pages))


NATIVE = "Native text line that is long enough to make this page readable as text."


def mixed_pdf() -> bytes:
    def page(c: Any) -> None:
        lines_at(
            c, 50, 50, [NATIVE, "Second native line with the same purpose of adding characters."]
        )
        c.drawImage(_image(500, 400), 50, H - 600, 500, 400)  # top=200pt, covers ~40% of the page
        lines_at(c, 60, 225, ["Overlay caption"])  # native text drawn on top of the image

    return pdf_bytes(page)


def word(
    text: str, x: float, y: float, conf: float = 0.93, line: int = 1, block: int = 1
) -> OCRWord:
    """A word at (x, y) PDF points relative to the OCR region."""
    return OCRWord(
        text=text,
        left=int(x * PX),
        top=int(y * PX),
        width=int(len(text) * 6 * PX),
        height=int(10 * PX),
        confidence=conf,
        block_num=block,
        par_num=1,
        line_num=line,
    )


class ScriptedOCR(OCREngine):
    def __init__(
        self,
        words: list[OCRWord] | None = None,
        *,
        available: bool = True,
        error: Exception | None = None,
    ) -> None:
        self.words = words or []
        self.available = available
        self.error = error
        self.calls = 0

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name="scripted-ocr", version="test")

    def is_available(self) -> bool:
        return self.available

    def engine_version(self) -> str | None:
        return "test"

    def recognize(self, png_image: bytes, *, timeout_seconds: float) -> OCRResult:
        self.calls += 1
        assert png_image.startswith(b"\x89PNG")
        assert timeout_seconds > 0
        if self.error is not None:
            raise self.error
        return OCRResult(words=self.words, image_width=1, image_height=1)


SCANNED_WORDS = [
    word("Jordan", 60, 60),
    word("Example", 110, 60),
    word("Senior", 60, 90, line=2),
    word("Engineer", 110, 90, line=2),
    word("C++", 180, 90, line=2),
    *[
        word(f"Experience{i}", 60 + (i % 5) * 80, 130 + (i // 5) * 15, line=3 + i // 5)
        for i in range(15)
    ],
]


@pytest.fixture
def run(parse_settings: Settings, tmp_path: Path) -> Callable[..., ParsedDocument]:
    def _run(content: bytes, engine: OCREngine | None = None, **overrides: Any) -> ParsedDocument:
        settings = parse_settings.model_copy(update=overrides)
        service = DocumentParsingService(settings, ocr_engine=engine)
        path = tmp_path / "scan.pdf"
        path.write_bytes(content)
        return service.parse(path, validate_upload("scan.pdf", content, settings))

    return _run


def test_ocr_disabled_by_default_reports_ocr_required(run: Callable[..., ParsedDocument]) -> None:
    engine = ScriptedOCR(SCANNED_WORDS)
    doc = run(scanned_pdf(), engine)
    assert engine.calls == 0
    assert doc.ocr.state is OCRState.DISABLED
    assert doc.ocr.pages_requiring_ocr == [1]
    assert doc.status is ParseStatus.INSUFFICIENT_EXTRACTION
    assert doc.pages[0].classification.value == "scanned"
    assert "LAY-080" in {f.rule_id for f in doc.findings}
    with pytest.raises(OCRRequiredError):
        ensure_usable(doc)


def test_ocr_enabled_but_unavailable(run: Callable[..., ParsedDocument]) -> None:
    doc = run(scanned_pdf(), ScriptedOCR(available=False), ocr_enabled=True)
    assert doc.ocr.state is OCRState.UNAVAILABLE
    with pytest.raises(OCRUnavailableError):
        ensure_usable(doc)


def test_missing_tesseract_binary_is_handled() -> None:
    engine = TesseractOCREngine(
        tesseract_cmd="C:/definitely/missing/tesseract.exe",
        language="eng",
        page_segmentation_mode=3,
    )
    assert engine.is_available() is False


def test_scanned_page_ocr_applied_with_source_and_confidence(
    run: Callable[..., ParsedDocument],
) -> None:
    engine = ScriptedOCR(SCANNED_WORDS)
    doc = run(scanned_pdf(), engine, ocr_enabled=True)
    assert engine.calls == 1
    assert doc.ocr.state is OCRState.APPLIED
    assert doc.ocr.pages_processed == [1]
    assert doc.ocr.mean_confidence == pytest.approx(0.93)
    assert doc.status is ParseStatus.SUCCESS
    assert "Jordan Example" in doc.normalized_text and "C++" in doc.normalized_text
    ocr_blocks = [b for b in doc.blocks if b.source is TextSource.OCR]
    assert ocr_blocks and all(b.extraction_method is ExtractionMethod.OCR for b in ocr_blocks)
    assert all(b.ocr_confidence is not None and b.bbox is not None for b in ocr_blocks)
    # OCR coordinates are mapped back into PDF points
    first = next(b for b in ocr_blocks if b.raw_text.startswith("Jordan"))
    assert first.bbox is not None and first.bbox.x0 == pytest.approx(60, abs=1)
    assert doc.pages[0].ocr_applied and doc.pages[0].ocr_char_count > 0
    assert doc.completeness.ocr_char_count > 0


def test_low_confidence_ocr_is_flagged(run: Callable[..., ParsedDocument]) -> None:
    words = [w.model_copy(update={"confidence": 0.3}) for w in SCANNED_WORDS]
    doc = run(scanned_pdf(), ScriptedOCR(words), ocr_enabled=True)
    assert "LAY-088" in {f.rule_id for f in doc.findings}


def test_mixed_page_ocr_only_image_region_and_no_duplicates(
    run: Callable[..., ParsedDocument],
) -> None:
    # Region = the image (x0=50, top=200). OCR also reads the native caption drawn over
    # the image (same position): that would be a duplicate and must be dropped.
    words = [
        word("Overlay", 10, 17, block=2),
        word("caption", 55, 17, block=2),
        word("Certified", 20, 60),
        word("Kubernetes", 80, 60),
        word("Administrator", 160, 60),
    ]
    engine = ScriptedOCR(words)
    doc = run(mixed_pdf(), engine, ocr_enabled=True)
    assert doc.pages[0].classification.value == "mixed"
    assert engine.calls == 1
    assert doc.ocr.state is OCRState.APPLIED
    assert "Certified Kubernetes Administrator" in doc.normalized_text
    assert doc.normalized_text.count("Native text line") == 1
    assert doc.normalized_text.count("Overlay caption") == 1
    ocr_text = " ".join(b.raw_text for b in doc.blocks if b.source is TextSource.OCR)
    assert "Overlay" not in ocr_text


def test_ocr_timeout_and_failure_are_reported(run: Callable[..., ParsedDocument]) -> None:
    doc = run(scanned_pdf(), ScriptedOCR(error=ParsingTimeoutError()), ocr_enabled=True)
    assert doc.ocr.state is OCRState.TIMEOUT
    assert doc.status is ParseStatus.INSUFFICIENT_EXTRACTION
    doc = run(scanned_pdf(), ScriptedOCR(error=ParsingFailedError()), ocr_enabled=True)
    assert doc.ocr.state is OCRState.FAILED
    assert "failed" in doc.ocr.message


def test_ocr_page_limit_gives_partial(run: Callable[..., ParsedDocument]) -> None:
    doc = run(scanned_pdf(3), ScriptedOCR(SCANNED_WORDS), ocr_enabled=True, ocr_max_pages=2)
    assert doc.ocr.state is OCRState.PARTIAL
    assert doc.ocr.pages_processed == [1, 2]
    assert "ATS_OCR_MAX_PAGES" in doc.ocr.message


def test_real_tesseract_when_installed(run: Callable[..., ParsedDocument]) -> None:
    engine = TesseractOCREngine(
        tesseract_cmd=os.environ.get("ATS_TESSERACT_CMD"), language="eng", page_segmentation_mode=3
    )
    if not engine.is_available():
        pytest.skip("Tesseract is not installed on this machine (OCR is optional)")
    from PIL import Image, ImageDraw, ImageFont
    from reportlab.lib.utils import ImageReader

    img = Image.new("L", (int(W * 2), int(H * 2)), 255)
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("arial.ttf", 40)
    except OSError:
        font = ImageFont.load_default()
    draw.text((120, 120), "Jordan Example Senior Software Engineer", fill=0, font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    content = pdf_bytes(lambda c: c.drawImage(ImageReader(buf), 0, 0, W, H))
    doc = run(content, engine, ocr_enabled=True)
    assert doc.ocr.state is OCRState.APPLIED
    assert "Engineer" in doc.normalized_text
