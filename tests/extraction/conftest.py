"""Shared fixtures for Phase 3 extraction tests. All CV/JD text is synthetic."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from ats_engine.extraction.config import ExtractionConfig, load_extraction_config
from ats_engine.extraction.cv_extractor import CVExtractor
from ats_engine.extraction.jd_extractor import JobRequirementExtractor
from ats_engine.extraction.taxonomy import Taxonomy, load_taxonomy

PROJECT_ROOT = Path(__file__).resolve().parents[2]
REF = date(2026, 6, 1)


@pytest.fixture(scope="session")
def config() -> ExtractionConfig:
    return load_extraction_config(PROJECT_ROOT / "config" / "extraction", "1.0.0")


@pytest.fixture(scope="session")
def taxonomy() -> Taxonomy:
    return load_taxonomy(PROJECT_ROOT / "data" / "taxonomy", "1.0.0")


@pytest.fixture(scope="session")
def cv_extractor(config: ExtractionConfig, taxonomy: Taxonomy) -> CVExtractor:
    return CVExtractor(config, taxonomy)


@pytest.fixture(scope="session")
def jd_extractor(config: ExtractionConfig, taxonomy: Taxonomy) -> JobRequirementExtractor:
    return JobRequirementExtractor(config, taxonomy)
