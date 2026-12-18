"""Document parsing contracts.

Phase 2 replaced the Phase 1 sketch (``parse() -> ParsedDocument``) with separate
stages so extraction, scanned-page detection, OCR, layout analysis and normalization
can each be tested and benchmarked on their own.
"""

from __future__ import annotations

from abc import abstractmethod
from pathlib import Path

from ats_engine.domain.common import MediaType
from ats_engine.domain.document import DocumentSource, ExtractedDocument, PageMetrics
from ats_engine.domain.parsing import (
    LayoutAnalysis,
    NormalizedText,
    OCRResult,
    PageClassification,
)
from ats_engine.interfaces.base import EngineComponent


class DocumentParser(EngineComponent):
    """Extracts text blocks, tables, links, images and page metrics from a file.

    Implementations must:
    * only be called with files that passed ``security.file_validation``;
    * enforce page / structural limits *before* expensive per-page work;
    * never execute embedded content (macros, scripts, OLE objects) and never fetch
      external resources;
    * raise ``ATSEngineError`` subclasses (never library exceptions) with safe messages;
    * never invent geometry or page numbers that the format does not provide.
    """

    @property
    @abstractmethod
    def supported_media_types(self) -> frozenset[MediaType]: ...

    @abstractmethod
    def extract(self, path: Path, source: DocumentSource) -> ExtractedDocument: ...


class ScannedPageDetector(EngineComponent):
    """Classifies a PDF page as text / scanned / mixed / empty / insufficient."""

    @abstractmethod
    def classify(self, metrics: PageMetrics) -> PageClassification: ...


class OCREngine(EngineComponent):
    """Optional local OCR backend (Tesseract). Disabled unless explicitly enabled."""

    @abstractmethod
    def is_available(self) -> bool:
        """True if the OCR binary and Python bindings can be used."""

    @abstractmethod
    def engine_version(self) -> str | None: ...

    @abstractmethod
    def recognize(self, png_image: bytes, *, timeout_seconds: float) -> OCRResult:
        """OCR one image. Must raise ``ParsingTimeoutError`` when the timeout expires."""


class LayoutAnalyzer(EngineComponent):
    """Reconstructs reading order and produces diagnostic layout findings."""

    @abstractmethod
    def analyze(self, document: ExtractedDocument) -> LayoutAnalysis: ...


class TextNormalizer(EngineComponent):
    """Non-destructive normalization with a character-level map back to the source."""

    @abstractmethod
    def normalize(self, text: str) -> NormalizedText: ...
