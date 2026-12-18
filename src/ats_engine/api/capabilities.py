"""Reports which optional components are installed/enabled — without importing them."""

from __future__ import annotations

import importlib.util
import shutil

from pydantic import BaseModel

from ats_engine.core.config import Settings
from ats_engine.semantic.config import load_semantic_config
from ats_engine.semantic.models import read_lock, snapshot_folder


class ComponentStatus(BaseModel):
    installed: bool
    enabled: bool
    implemented: bool


def _installed(*modules: str) -> bool:
    return all(importlib.util.find_spec(m) is not None for m in modules)


def detect_capabilities(settings: Settings) -> dict[str, ComponentStatus]:
    """``implemented`` reports whether the stage exists in this engine version."""
    semantic = load_semantic_config(settings.semantic_config_dir, settings.semantic_config_version)
    # Presence only; the hashes are checked when the model is loaded.
    model = snapshot_folder(read_lock(semantic.model.name), settings.model_cache_dir)
    tesseract = bool(settings.tesseract_cmd) or shutil.which("tesseract") is not None
    return {
        "pdf_parsing": ComponentStatus(
            installed=_installed("pdfplumber"), enabled=True, implemented=True
        ),
        "docx_parsing": ComponentStatus(
            installed=_installed("docx"), enabled=True, implemented=True
        ),
        "ocr": ComponentStatus(
            installed=_installed("pytesseract") and tesseract,
            enabled=settings.ocr_enabled,
            implemented=True,
        ),
        # The rule-based extraction engine needs only the standard library; rapidfuzz
        # enables controlled fuzzy matching. spaCy is used by the evaluation baseline.
        "information_extraction": ComponentStatus(installed=True, enabled=True, implemented=True),
        "fuzzy_skill_matching": ComponentStatus(
            installed=_installed("rapidfuzz"), enabled=True, implemented=True
        ),
        "nlp": ComponentStatus(
            installed=_installed("spacy", "rapidfuzz"), enabled=True, implemented=True
        ),
        "requirement_matching": ComponentStatus(installed=True, enabled=True, implemented=True),
        "semantic_matching": ComponentStatus(
            installed=_installed("sentence_transformers") and model.is_dir(),
            enabled=settings.semantic_matching_enabled,
            implemented=True,
        ),
    }
