from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from ats_engine.core.config import Environment, LogFormat, ParserIsolation, Settings
from ats_engine.domain.document import ParsedDocument
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.security.file_validation import validate_upload
from tests.conftest import SCORING_CONFIG_DIR


@pytest.fixture
def parse_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        log_format=LogFormat.CONSOLE,
        scoring_config_dir=SCORING_CONFIG_DIR,
        temp_dir=tmp_path,
        parser_isolation=ParserIsolation.IN_PROCESS,
    )


@pytest.fixture
def service(parse_settings: Settings) -> DocumentParsingService:
    return DocumentParsingService(parse_settings)


@pytest.fixture
def parse(
    service: DocumentParsingService, tmp_path: Path
) -> Callable[[bytes, str], ParsedDocument]:
    """Parse bytes in-process (no isolation) and return the ParsedDocument."""

    def _parse(content: bytes, filename: str = "cv.pdf") -> ParsedDocument:
        path = tmp_path / filename
        path.write_bytes(content)
        source = validate_upload(filename, content, service.settings)
        return service.parse(path, source)

    return _parse
