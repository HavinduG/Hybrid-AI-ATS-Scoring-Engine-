"""FastAPI application factory."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from ats_engine import __version__
from ats_engine.api.errors import register_exception_handlers
from ats_engine.api.middleware import RequestContextMiddleware
from ats_engine.api.routes import compatibility, documents, health, jobs, matching, scoring
from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import Settings, get_settings
from ats_engine.core.logging import configure_logging, get_logger
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.parsing.config import load_parsing_config
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.scoring.service import ScoringService, load_api_policy
from ats_engine.semantic.pipeline import HybridMatchingService

logger = get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    # Fail fast: a scoring policy the API cannot serve must prevent startup, not yield odd
    # scores. There is no fallback to another version.
    scoring_policy = load_api_policy(settings)
    parsing_config = load_parsing_config(
        settings.parsing_config_dir, settings.parsing_config_version
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        logger.info(
            "engine started",
            extra={
                "event": "startup",
                "version": __version__,
                "environment": settings.environment.value,
                "scoring_config_version": scoring_policy.config_version,
                "matching_config_version": settings.matching_config_version,
                "compatibility_config_version": settings.compatibility_config_version,
                "extraction_config_version": settings.extraction_config_version,
            },
        )
        yield
        logger.info("engine stopped", extra={"event": "shutdown"})

    docs = settings.expose_docs and not settings.is_production
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.state.scoring_policy = scoring_policy
    app.state.parsing_config = parsing_config
    app.state.parsing_service = DocumentParsingService(settings, parsing_config)
    app.state.parse_semaphore = asyncio.Semaphore(settings.max_concurrent_parses)
    # Loaded once at start-up (fail fast on an invalid extraction config or taxonomy).
    app.state.extraction_service = ExtractionService(settings)
    app.state.matching_service = HybridMatchingService(
        settings, MatchingService(settings, app.state.extraction_service)
    )
    app.state.compatibility_analyzer = CompatibilityAnalyzer(
        settings, app.state.extraction_service, parsing_config
    )
    app.state.extract_semaphore = asyncio.Semaphore(settings.max_concurrent_extractions)
    app.state.scoring_service = ScoringService(
        settings,
        app.state.compatibility_analyzer,
        app.state.matching_service,
        scoring_policy,
        parse_slots=app.state.parse_semaphore,
        extract_slots=app.state.extract_semaphore,
    )

    app.add_middleware(RequestContextMiddleware)
    register_exception_handlers(app)
    app.include_router(health.router)
    app.include_router(documents.router)
    app.include_router(jobs.router)
    app.include_router(matching.router)
    app.include_router(compatibility.router)
    app.include_router(scoring.router)
    return app
