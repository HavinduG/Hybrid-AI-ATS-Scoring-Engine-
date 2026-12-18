"""Candidate-to-job matching endpoint (local development only, no authentication).

The response quotes the CV. It contains no score, ranking or hiring decision.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ats_engine.api.routes.documents import ERROR_RESPONSES, read_limited
from ats_engine.core.config import Settings
from ats_engine.core.errors import InvalidInputError, ResourceLimitExceededError
from ats_engine.core.logging import get_logger
from ats_engine.core.privacy import fingerprint
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport
from ats_engine.matching.service import MatchingService
from ats_engine.parsing.service import DocumentParsingService

router = APIRouter(prefix="/api/v1/matching", tags=["matching"])
logger = get_logger(__name__)


@router.post(
    "/analyze",
    response_model=CandidateJobMatchReport,
    responses=ERROR_RESPONSES,
    summary="Match a CV against a job description, requirement by requirement",
    description=(
        "Parses the CV, extracts both sides and reports, for each job requirement, one of: "
        "`confirmed`, `partial`, `related`, `not_evidenced`, `contradiction`, "
        "`insufficient_information`, `ambiguous`, `not_applicable` — with verbatim evidence, "
        "an explanation and the original priority.\n\n"
        "**No score, percentage, ranking or hiring decision is produced.** Certifications and "
        "qualifications are self-reported and not verified. Pages that could not be read give "
        "`insufficient_information`, not `not_evidenced`.\n\n"
        "**Privacy:** evidence snippets quote the CV. Local development only (no "
        "authentication)."
    ),
)
async def analyze(
    request: Request,
    file: UploadFile = File(..., description="The CV: a PDF or DOCX file."),  # noqa: B008
    job_description: str = Form(..., min_length=1, description="Plain-text job description."),
    job_title: str | None = Form(None, max_length=200),
    reference_date: date | None = Query(  # noqa: B008
        None, description="Date used for 'present' and durations (default: today)."
    ),
) -> CandidateJobMatchReport:
    settings: Settings = request.app.state.settings
    parser: DocumentParsingService = request.app.state.parsing_service
    service: MatchingService = request.app.state.matching_service
    try:
        # Cheap checks first: a bad job description never costs a parse.
        if len(job_description) > settings.max_job_description_chars:
            raise ResourceLimitExceededError(
                f"The job description exceeds {settings.max_job_description_chars} characters."
            )
        if not job_description.strip():
            raise InvalidInputError("The job description is empty.")
        content = await read_limited(file, settings.max_upload_bytes)
    finally:
        await file.close()
    job = JobDescriptionInput(text=job_description, title=job_title)
    async with request.app.state.parse_semaphore:
        document = await run_in_threadpool(parser.parse_upload, file.filename, content)
    async with request.app.state.extract_semaphore:
        report = await run_in_threadpool(service.analyze, document, job, reference_date)
    logger.info(
        "matching completed",
        extra={
            "event": "matching_completed",
            "document_fingerprint": fingerprint(content),
            "text_length": len(job_description),
            "requirement_count": report.summary.requirement_count,
            "group_count": report.summary.group_count,
            "duration_ms": report.metadata.duration_ms,
        },
    )
    return report
