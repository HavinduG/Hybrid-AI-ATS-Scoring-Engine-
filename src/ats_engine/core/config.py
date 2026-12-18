"""Environment-based application configuration.

All settings are read from environment variables prefixed with ``ATS_`` (or a ``.env``
file). Nothing here contacts external services; ML model names are only identifiers
that later phases will resolve against a *local* model cache.
"""

from __future__ import annotations

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogFormat(StrEnum):
    JSON = "json"
    CONSOLE = "console"


class ParserIsolation(StrEnum):
    SUBPROCESS = "subprocess"
    IN_PROCESS = "in_process"  # development / evaluation only: no hard timeout


MiB = 1024 * 1024


class Settings(BaseSettings):
    """Typed runtime configuration. Construct via :func:`get_settings`."""

    model_config = SettingsConfigDict(
        env_prefix="ATS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
    )

    # --- application -------------------------------------------------------
    app_name: str = "ATS Scoring Engine"
    environment: Environment = Environment.DEVELOPMENT
    host: str = "127.0.0.1"
    port: Annotated[int, Field(ge=1, le=65535)] = 8000
    expose_docs: bool = True

    # --- logging -----------------------------------------------------------
    log_level: str = "INFO"
    log_format: LogFormat = LogFormat.JSON

    # --- input limits (untrusted documents) --------------------------------
    max_upload_bytes: Annotated[int, Field(gt=0, le=100 * MiB)] = 10 * MiB
    max_pages: Annotated[int, Field(gt=0, le=500)] = 30
    max_job_description_chars: Annotated[int, Field(gt=0, le=500_000)] = 50_000
    parse_timeout_seconds: Annotated[float, Field(gt=0, le=600)] = 30.0
    # DOCX files are ZIP containers: guard against decompression bombs.
    max_docx_uncompressed_bytes: Annotated[int, Field(gt=0)] = 50 * MiB
    max_docx_entries: Annotated[int, Field(gt=0)] = 2_000
    max_docx_compression_ratio: Annotated[float, Field(gt=1)] = 100.0
    # Structural DOCX limits (DOCX has no reliable page count without rendering).
    max_docx_blocks: Annotated[int, Field(gt=0, le=1_000_000)] = 20_000
    max_docx_table_nesting: Annotated[int, Field(ge=1, le=50)] = 5
    max_docx_xml_part_bytes: Annotated[int, Field(gt=0)] = 25 * MiB
    # Parser worker isolation. ``subprocess`` runs each parse in a killable child process.
    parser_isolation: ParserIsolation = ParserIsolation.SUBPROCESS
    # Address-space limit for the parser worker (POSIX only; not enforceable on Windows).
    parser_memory_limit_mb: Annotated[int, Field(ge=0)] = 1024
    # Parses running at once (each uses one worker process); further requests wait.
    max_concurrent_parses: Annotated[int, Field(ge=1, le=64)] = 2
    allowed_extensions: tuple[str, ...] = (".pdf", ".docx")

    # --- filesystem --------------------------------------------------------
    temp_dir: Path | None = None  # None -> OS default temp dir
    scoring_config_dir: Path = PROJECT_ROOT / "config" / "scoring"
    # The scoring policy of the API (Phase 7.4). Older files stay for the reports made with them.
    scoring_config_version: str = "2.2.0"
    parsing_config_dir: Path = PROJECT_ROOT / "config" / "parsing"
    parsing_config_version: str = "1.1.0"
    model_cache_dir: Path = PROJECT_ROOT / ".models"
    # --- information extraction (Phase 3) -----------------------------------
    extraction_config_dir: Path = PROJECT_ROOT / "config" / "extraction"
    extraction_config_version: str = "1.0.0"
    matching_config_dir: Path = PROJECT_ROOT / "config" / "matching"
    matching_config_version: str = "1.1.0"
    compatibility_config_dir: Path = PROJECT_ROOT / "config" / "compatibility"
    compatibility_config_version: str = "1.1.0"
    taxonomy_dir: Path = PROJECT_ROOT / "data" / "taxonomy"
    taxonomy_version: str = "1.1.0"
    # Imported taxonomies to load next to the curated one, e.g. ("esco/1.2.0",).
    taxonomy_extra_sources: tuple[str, ...] = ()
    max_concurrent_extractions: Annotated[int, Field(ge=1, le=64)] = 4

    # --- optional components (disabled until implemented & installed) ------
    ocr_enabled: bool = False
    tesseract_cmd: str | None = None
    ocr_language: Annotated[str, Field(pattern=r"^[a-z_]{3,8}(\+[a-z_]{3,8})*$")] = "eng"
    ocr_timeout_seconds: Annotated[float, Field(gt=0, le=600)] = 60.0
    ocr_max_pages: Annotated[int, Field(gt=0, le=100)] = 10
    # Semantic evidence retrieval (experimental, off). The model is named in the versioned config.
    semantic_matching_enabled: bool = False
    semantic_hybrid_enabled: bool = False  # the unvalidated mode; needs the switch above as well
    semantic_config_dir: Path = PROJECT_ROOT / "config" / "semantic"
    semantic_config_version: str = "1.0.0"

    @field_validator("log_level")
    @classmethod
    def _normalise_log_level(cls, value: str) -> str:
        level = value.upper()
        if level not in {"CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG"}:
            raise ValueError(f"invalid log level: {value!r}")
        return level

    @field_validator("allowed_extensions")
    @classmethod
    def _normalise_extensions(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        supported = {".pdf", ".docx"}
        normalised = tuple(
            sorted({e.lower() if e.startswith(".") else f".{e.lower()}" for e in value})
        )
        unknown = set(normalised) - supported
        if unknown:
            raise ValueError(f"unsupported extensions configured: {sorted(unknown)}")
        return normalised

    @property
    def is_production(self) -> bool:
        return self.environment is Environment.PRODUCTION


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide settings (cached). Tests can call ``cache_clear``."""
    return Settings()
