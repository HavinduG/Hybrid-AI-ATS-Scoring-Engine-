"""Optional local OCR with Tesseract (via pytesseract).

OCR is off by default (``ATS_OCR_ENABLED=false``). Tesseract is a separate binary that
must be installed by the operator; nothing is downloaded automatically. When it is
missing, :meth:`TesseractOCREngine.is_available` returns ``False`` and the parsing
service reports ``ocr.state = "unavailable"`` instead of failing silently.
"""

from __future__ import annotations

import io
from typing import Any, Final

from ats_engine.core.errors import ParsingFailedError, ParsingTimeoutError
from ats_engine.domain.common import ComponentInfo
from ats_engine.domain.parsing import OCRResult, OCRWord
from ats_engine.interfaces.parsing import OCREngine

ENGINE_NAME: Final = "tesseract"
ADAPTER_VERSION: Final = "1.0.0"


class TesseractOCREngine(OCREngine):
    def __init__(
        self, *, tesseract_cmd: str | None, language: str, page_segmentation_mode: int
    ) -> None:
        self._cmd = tesseract_cmd
        self._lang = language
        self._psm = page_segmentation_mode
        self._version: str | None = None
        self._checked = False

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=ENGINE_NAME, version=ADAPTER_VERSION)

    def _module(self) -> Any:
        import pytesseract

        if self._cmd:
            pytesseract.pytesseract.tesseract_cmd = self._cmd
        return pytesseract

    def is_available(self) -> bool:
        if not self._checked:
            self._checked = True
            try:
                self._version = str(self._module().get_tesseract_version())
            except Exception:
                self._version = None
        return self._version is not None

    def engine_version(self) -> str | None:
        self.is_available()
        return self._version

    def recognize(self, png_image: bytes, *, timeout_seconds: float) -> OCRResult:
        from PIL import Image

        pytesseract = self._module()
        with Image.open(io.BytesIO(png_image)) as image:
            image.load()
            width, height = image.size
            try:
                data = pytesseract.image_to_data(
                    image,
                    lang=self._lang,
                    config=f"--psm {self._psm}",
                    output_type=pytesseract.Output.DICT,
                    timeout=max(1, int(timeout_seconds)),
                )
            except RuntimeError as exc:
                if "timeout" in str(exc).lower():
                    raise ParsingTimeoutError("OCR exceeded its time limit.") from exc
                raise ParsingFailedError("OCR failed.") from exc
            except Exception as exc:
                raise ParsingFailedError("OCR failed.") from exc
        words: list[OCRWord] = []
        for i, raw in enumerate(data.get("text", [])):
            text = (raw or "").strip()
            try:
                conf = float(data["conf"][i])
            except (TypeError, ValueError):
                conf = -1.0
            if not text or conf < 0:
                continue
            words.append(
                OCRWord(
                    text=text,
                    left=float(data["left"][i]),
                    top=float(data["top"][i]),
                    width=float(data["width"][i]),
                    height=float(data["height"][i]),
                    confidence=max(0.0, min(1.0, conf / 100.0)),
                    block_num=int(data["block_num"][i]),
                    par_num=int(data["par_num"][i]),
                    line_num=int(data["line_num"][i]),
                )
            )
        return OCRResult(words=words, image_width=width, image_height=height)
