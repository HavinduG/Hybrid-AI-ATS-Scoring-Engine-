from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

from ats_engine import __version__
from ats_engine.api.capabilities import ComponentStatus, detect_capabilities
from ats_engine.core.config import Settings
from ats_engine.scoring.config import ScoringConfig

router = APIRouter(tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    service: str
    version: str
    environment: str


class ReadinessResponse(BaseModel):
    status: Literal["ready"]
    version: str
    scoring_config_version: str
    scoring_algorithm_version: str
    calibration_status: str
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
    """Ready once the scoring configuration is loaded and validated.

    ``components`` reports, honestly, whether each optional pipeline stage is installed,
    enabled, and implemented. In Phase 1 no stage is implemented, so no scores are served.
    """
    settings: Settings = request.app.state.settings
    config: ScoringConfig = request.app.state.scoring_config
    return ReadinessResponse(
        status="ready",
        version=__version__,
        scoring_config_version=config.config_version,
        scoring_algorithm_version=config.algorithm_version,
        calibration_status=config.calibration.status.value,
        components=detect_capabilities(settings),
    )
