"""Numerical scoring endpoints (Phase 7.4; local development only, no authentication).

Two independent, uncalibrated scores: ATS compatibility of the file and the match of the CV's
evidence to a job description. They are never combined. Clients send only the CV, the job
description and a few options: never scores, statuses, evidence, paths, models or versions.
"""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any, Final, Literal

from fastapi import APIRouter, File, Form, Request, UploadFile

from ats_engine.api.routes.documents import ERROR_RESPONSES, read_limited
from ats_engine.core.config import Settings
from ats_engine.core.errors import InvalidInputError, ResourceLimitExceededError
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.scoring_response import (
    CombinedScoringResponse,
    CompatibilityScoringResponse,
    JobMatchScoringResponse,
)
from ats_engine.scoring.service import ScoringService

router = APIRouter(prefix="/api/v1/scoring", tags=["scoring"])

_MAX_APPLICABILITY: Final = 400  # the requirement limit of matching policy 1.1.0
_REQUIREMENT_ID: Final = re.compile(r"^[A-Za-z0-9_.:\-]{1,64}$")
_ERRORS: Final[dict[int | str, dict[str, Any]]] = {
    k: ERROR_RESPONSES[k] for k in (413, 415, 422, 500, 503, 504)
}

_COMMON: Final = (
    "**Experimental and uncalibrated.** The value is the arithmetic of the scoring policy "
    "over rule-based findings: not a probability, not measured accuracy, not validated "
    "against any commercial applicant tracking system, and not for hiring, rejection or "
    "ranking decisions. Every score comes with its status (`computed`, `incomplete`, "
    "`insufficient_information`, `unavailable`, `not_applicable`), its criterion coverage, its "
    "bounds (or null when they were withheld) and the contributions of its criteria. "
    "A score without a value is `null`, never zero.\n\n"
    "A file that cannot be read gives status 200 with `document.readable: false` and scores "
    "without values. Errors concern the request: 413 for size and limits, 415 for a file type "
    "other than PDF or DOCX, 422 for missing or invalid fields, unknown fields or options.\n\n"
)
_PRIVACY: Final = (
    "**Privacy:** the scores carry no CV text. The optional semantic advisory quotes CV "
    "passages. Nothing is stored. Local development only (no authentication)."
)
_JD_EXAMPLE: Final = (
    "Requirements\n- 3+ years of experience with Python (required)\n- Experience with Docker "
    "(preferred)\n- Bachelor's degree in Computer Science or a related field"
)

FileField = File(..., description="The CV: one PDF or DOCX file.")
ReferenceDate = Form(
    None, description="Date used for 'present' and durations (default: today).", examples=[None]
)
JobDescription = Form(
    ...,
    min_length=1,
    description="Plain-text job description (untrusted; never executed).",
    examples=[_JD_EXAMPLE],
)
JobTitle = Form(None, max_length=200, description="Optional job title.")
Semantic = Form(
    "off",
    description="`advisory` adds CV passages that a local model finds similar to each "
    "requirement. Off by default, needs the server switch, and never changes a score.",
)
Applicability = Form(
    None,
    max_length=20_000,
    description="Leave empty unless a requirement has a condition you can decide. A JSON object: "
    'requirement id -> whether its condition applies, for example `{"req-004": true}`. '
    "`POST /api/v1/jobs/extract` with the same text lists the ids; use those whose `applicability` "
    "is `unresolved`. The ids belong to one exact text: read them again after any change.",
    examples=[None],
)


def _service(request: Request) -> ScoringService:
    service: ScoringService = request.app.state.scoring_service
    return service


async def _upload(request: Request, file: UploadFile, allowed: set[str]) -> bytes:
    """Reject unknown fields and options, then read the file within the size limit."""
    settings: Settings = request.app.state.settings
    form = await request.form()
    if set(form.keys()) - allowed or request.query_params:
        raise InvalidInputError("The request has fields or options this endpoint does not know.")
    if len(form.getlist("file")) != 1:
        raise InvalidInputError("Send exactly one file.")
    return await read_limited(file, settings.max_upload_bytes)


def _job(request: Request, text: str, title: str | None) -> JobDescriptionInput:
    limit = request.app.state.settings.max_job_description_chars
    if len(text) > limit:
        raise ResourceLimitExceededError(f"The job description exceeds {limit} characters.")
    if not text.strip():
        raise InvalidInputError("The job description is empty.")
    return JobDescriptionInput(text=text, title=title)


def _applicability(raw: str | None) -> dict[str, bool] | None:
    if raw is None:
        return None
    try:
        value: Any = json.loads(raw)
    except ValueError:
        raise InvalidInputError("The applicability must be a JSON object.") from None
    if (
        not isinstance(value, dict)
        or len(value) > _MAX_APPLICABILITY
        or not all(
            isinstance(v, bool) and isinstance(k, str) and _REQUIREMENT_ID.match(k)
            for k, v in value.items()
        )
    ):
        raise InvalidInputError(
            "The applicability must map requirement ids to true or false "
            f"(at most {_MAX_APPLICABILITY})."
        )
    return value


@router.post(
    "/compatibility",
    response_model=CompatibilityScoringResponse,
    responses=_ERRORS,
    summary="Score how well software can read a CV file (no job description)",
    description=(
        "Parses the file once, runs the document compatibility checks and scores them with "
        "the compatibility criteria of the scoring policy. Needs no job description and loads "
        "no language model. The findings behind the score are in `compatibility_issues`.\n\n"
        + _COMMON
        + _PRIVACY
    ),
)
async def score_compatibility(
    request: Request,
    file: UploadFile = FileField,
    reference_date: date | None = ReferenceDate,
) -> CompatibilityScoringResponse:
    try:
        content = await _upload(request, file, {"file", "reference_date"})
    finally:
        await file.close()
    return await _service(request).compatibility(
        file.filename, content, reference_date=reference_date
    )


@router.post(
    "/job-match",
    response_model=JobMatchScoringResponse,
    responses=_ERRORS,
    summary="Score the evidence in a CV against a job description",
    description=(
        "Extracts the job requirements, parses the CV once, matches each requirement and "
        "scores the matches with the job match rules of the scoring policy. The mandatory "
        "summary (`job_match.mandatory`) lists required items that are met, open or not "
        "evidenced; it is information, not a decision.\n\n" + _COMMON + _PRIVACY
    ),
)
async def score_job_match(  # noqa: PLR0917 - FastAPI passes the parameters by name
    request: Request,
    file: UploadFile = FileField,
    job_description: str = JobDescription,
    job_title: str | None = JobTitle,
    reference_date: date | None = ReferenceDate,
    semantic: Literal["off", "advisory"] = Semantic,
    applicability: str | None = Applicability,
) -> JobMatchScoringResponse:
    allowed = {"file", "job_description", "job_title", "reference_date", "semantic"}
    try:
        job = _job(request, job_description, job_title)  # cheap checks first: no parse for a bad JD
        conditions = _applicability(applicability)
        content = await _upload(request, file, allowed | {"applicability"})
    finally:
        await file.close()
    return await _service(request).job_match(
        file.filename,
        content,
        job,
        reference_date=reference_date,
        semantic=semantic == "advisory",
        applicability=conditions,
    )


@router.post(
    "/analyze",
    response_model=CombinedScoringResponse,
    responses=_ERRORS,
    summary="Both scores from one upload: compatibility, and job match if a description is sent",
    description=(
        "One parse and one CV extraction serve both scores. Each score keeps its own status: "
        "an unreadable job description cannot lower the compatibility score, and without a job "
        "description the job match score is `not_applicable` with a null value. **There is no "
        "combined score.**\n\n" + _COMMON + _PRIVACY
    ),
)
async def score_both(  # noqa: PLR0917 - FastAPI passes the parameters by name
    request: Request,
    file: UploadFile = FileField,
    job_description: str | None = Form(
        None, description="Optional plain-text job description.", examples=[_JD_EXAMPLE]
    ),
    job_title: str | None = JobTitle,
    reference_date: date | None = ReferenceDate,
    semantic: Literal["off", "advisory"] = Semantic,
    applicability: str | None = Applicability,
) -> CombinedScoringResponse:
    allowed = {"file", "job_description", "job_title", "reference_date", "semantic"}
    try:
        job = None if job_description is None else _job(request, job_description, job_title)
        conditions = _applicability(applicability)
        if job is None and (conditions is not None or semantic != "off"):
            raise InvalidInputError("Applicability and semantic advisory need a job description.")
        content = await _upload(request, file, allowed | {"applicability"})
    finally:
        await file.close()
    return await _service(request).analyze(
        file.filename,
        content,
        job,
        reference_date=reference_date,
        semantic=semantic == "advisory",
        applicability=conditions,
    )
