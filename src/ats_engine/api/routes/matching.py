"""Candidate-to-job matching endpoint (local development only, no authentication).

The response quotes the CV. It contains no score, ranking or hiring decision.
"""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, File, Form, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ats_engine.api.routes.documents import ERROR_RESPONSES, read_limited
from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import Settings
from ats_engine.core.errors import InvalidInputError, ResourceLimitExceededError
from ats_engine.core.logging import get_logger
from ats_engine.core.privacy import fingerprint
from ats_engine.domain.compatibility import ATSCompatibilityReport
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport
from ats_engine.domain.semantic import HybridMatchReport, MatchingMode
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.semantic.pipeline import HybridMatchingService

router = APIRouter(prefix="/api/v1/matching", tags=["matching"])
logger = get_logger(__name__)


@router.post(
    "/analyze",
    response_model=HybridMatchReport | CandidateJobMatchReport,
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
        "**Experimental:** `mode=semantic_advisory` adds a `semantic` object with CV passages "
        "that a local model finds similar to each requirement. They are candidates to read, not "
        "proof, and change no status. `mode=validated_hybrid` is an internal diagnostic: it also "
        "shows a separate, unvalidated status that must never be trusted or scored. Both must be "
        "enabled on the server; otherwise `semantic.status` is `unavailable` and the rest of the "
        "report is complete.\n\n"
        "**Privacy:** evidence snippets quote the CV. Local development only (no "
        "authentication)."
    ),
)
async def analyze(  # noqa: PLR0917 - FastAPI passes the parameters by name
    request: Request,
    file: UploadFile = File(..., description="The CV: a PDF or DOCX file."),  # noqa: B008
    job_description: str = Form(..., min_length=1, description="Plain-text job description."),
    job_title: str | None = Form(None, max_length=200),
    reference_date: date | None = Query(  # noqa: B008
        None, description="Date used for 'present' and durations (default: today)."
    ),
    mode: MatchingMode | None = Query(  # noqa: B008
        None, description="Default: `deterministic`, the report without a `semantic` object."
    ),
) -> CandidateJobMatchReport:
    settings: Settings = request.app.state.settings
    parser: DocumentParsingService = request.app.state.parsing_service
    service: HybridMatchingService = request.app.state.matching_service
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
    analyzer: CompatibilityAnalyzer = request.app.state.compatibility_analyzer
    async with request.app.state.parse_semaphore:
        # Parse and probe once, as the scoring endpoints do: the probe shows hidden text.
        read = await run_in_threadpool(analyzer.read_upload, file.filename, content)
        if isinstance(read, ATSCompatibilityReport):
            # Unreadable: the parser raises the same error as before this endpoint had a probe.
            await run_in_threadpool(parser.parse_upload, file.filename, content)
            raise InvalidInputError("The document could not be read.")
    document, found = read[0], read[1]
    async with request.app.state.extract_semaphore:
        report = await run_in_threadpool(
            service.analyze, document, job, reference_date, mode, found
        )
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
