from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ats_engine import __version__
from ats_engine.api.capabilities import ComponentStatus, detect_capabilities
from ats_engine.core.config import Settings
from ats_engine.scoring.policy import ScoringPolicy

router = APIRouter(tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    version: str
    scoring_config_version: str  # the scoring policy of the scoring endpoints
    scoring_algorithm_version: str
    matching_config_version: str
    compatibility_config_version: str
    extraction_config_version: str
    calibration_status: str
    human_reviewed: bool
    experimental: Literal[True] = True
    components: dict[str, ComponentStatus]


@router.get("/health", response_model=LivenessResponse, summary="Liveness probe")
async def health(request: Request) -> LivenessResponse:
    settings: Settings = request.app.state.settings
    return LivenessResponse(
        status="ok",
        service=settings.app_name,
        version=__version__,
        environment=settings.environment.value,
    )


@router.get("/health/ready", response_model=ReadinessResponse, summary="Readiness probe")
async def readiness(request: Request) -> ReadinessResponse:
    """Ready once the scoring policy and configurations are loaded and validated.

    ``components`` reports, honestly, whether each optional pipeline stage is installed,
    enabled, and implemented. No path and no model is loaded or shown.
    """
    settings: Settings = request.app.state.settings
    config: ScoringPolicy = request.app.state.scoring_policy
    return ReadinessResponse(
        status="ready",
        version=__version__,
        scoring_config_version=config.config_version,
        scoring_algorithm_version=config.algorithm_version,
        matching_config_version=settings.matching_config_version,
        compatibility_config_version=settings.compatibility_config_version,
        extraction_config_version=settings.extraction_config_version,
        calibration_status=config.calibration.status.value,
        human_reviewed=config.calibration.human_reviewed,
        components=detect_capabilities(settings),
    )
