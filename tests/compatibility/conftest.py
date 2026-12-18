from __future__ import annotations

from collections.abc import Callable
from functools import cache
from pathlib import Path

import pytest

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.domain.compatibility import ATSCompatibilityReport
from ats_engine.extraction.service import ExtractionService


@pytest.fixture(scope="session")
def analyzer(tmp_path_factory: pytest.TempPathFactory) -> CompatibilityAnalyzer:
    """In the test process; the isolated worker is covered by the endpoint tests."""
    folder: Path = tmp_path_factory.mktemp("uploads")
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        temp_dir=folder,
        parser_isolation=ParserIsolation.IN_PROCESS,
    )
    return CompatibilityAnalyzer(settings, ExtractionService(settings))


@pytest.fixture(scope="session")
def analyze(analyzer: CompatibilityAnalyzer) -> Callable[..., ATSCompatibilityReport]:
    """With a cache: many tests look at the same report."""

    @cache
    def run(content: bytes, name: str = "cv.pdf") -> ATSCompatibilityReport:
        return analyzer.analyze_upload(name, content)

    return run
