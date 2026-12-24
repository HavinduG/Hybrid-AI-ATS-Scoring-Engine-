"""Diagnostic job description extraction endpoint (local development only).

The job description is untrusted text. It is analysed by rules and never executed or
forwarded anywhere. Requirements are not matched or weighted in this phase.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from ats_engine.core.config import Settings
from ats_engine.core.errors import InvalidInputError, ResourceLimitExceededError
from ats_engine.core.logging import get_logger
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult
from ats_engine.extraction.service import ExtractionService

router = APIRouter(prefix="/api/v1/jobs", tags=["jobs"])
logger = get_logger(__name__)


class JobExtractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Field(min_length=1, description="Plain-text job description.")]
    title: Annotated[str | None, Field(max_length=200)] = None
    reference_date: date | None = None


@router.post(
    "/extract",
    response_model=JobExtractionResult,
    summary="Extract structured requirements from a job description (diagnostic)",
    description=(
        "Splits the job description into sections, ignores company, benefits and application "
        "text, and returns requirements with category, priority (required / preferred / "
        "optional / unspecified / ambiguous, with the basis), experience constraints, logical "
        "groups (all-of / any-of / minimum count / alternative qualification) and evidence "
        "offsets into the original text.\n\nA requirement with a `condition` has `applicability: "
        "unresolved`. Its `requirement_id` is what the `applicability` field of the scoring "
        "endpoints expects; ids count the requirements of exactly this text. `completeness` lists "
        "the statements that were not, or only partly, understood.\n\n"
        "**No matching or scoring is performed.**"
    ),
    responses={
        413: {
            "description": "`resource_limit_exceeded`: text exceeds ATS_MAX_JOB_DESCRIPTION_CHARS."
        },
        422: {"description": "`invalid_input`: blank text or an invalid request body."},
    },
)
async def extract_job(request: Request, body: JobExtractionRequest) -> JobExtractionResult:
    settings: Settings = request.app.state.settings
    service: ExtractionService = request.app.state.extraction_service
    if len(body.text) > settings.max_job_description_chars:
        raise ResourceLimitExceededError(
            f"The job description exceeds {settings.max_job_description_chars} characters."
        )
    if not body.text.strip():
        raise InvalidInputError("The job description is empty.")
    job = JobDescriptionInput(text=body.text, title=body.title)
    async with request.app.state.extract_semaphore:
        result = await run_in_threadpool(service.extract_job, job, body.reference_date)
    logger.info(
        "job description extracted",
        extra={
            "event": "job_extracted",
            "text_length": len(body.text),
            "requirement_count": len(result.profile.requirements),
            "group_count": len(result.profile.groups),
            "duration_ms": result.metadata.duration_ms,
        },
    )
    return result
