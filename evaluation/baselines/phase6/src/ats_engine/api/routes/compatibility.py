"""Document compatibility endpoint (local development only, no authentication).

Needs no job description. The response has no score and judges the file, not the candidate.
"""

from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ats_engine.api.routes.documents import ERROR_RESPONSES, read_limited
from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.logging import get_logger
from ats_engine.core.privacy import fingerprint
from ats_engine.domain.compatibility import ATSCompatibilityReport

router = APIRouter(prefix="/api/v1/compatibility", tags=["compatibility"])
logger = get_logger(__name__)


@router.post(
    "/analyze",
    response_model=ATSCompatibilityReport,
    responses={k: ERROR_RESPONSES[k] for k in (413, 422, 500)},
    summary="Check whether software can read a CV file (PDF or DOCX)",
    description=(
        "Runs deterministic checks of the file, its text, layout, reading order, tables, "
        "headers, graphics, characters, hidden text, sections, contact details and dates. Each "
        "check gives `pass`, `warning` (a risk), `fail` (an observed problem), `unknown`, "
        "`not_applicable` or `not_evaluated`, with evidence. Findings with one cause are grouped "
        "in `issues`, each with one recommendation.\n\n"
        "**No score is produced**, and no commercial applicant tracking system was tested. "
        "Experience, skills and qualifications are never judged.\n\n"
        "A damaged, protected or unsupported document also gives status 200: the report then has "
        "`analysis_status: unavailable` and makes no statement about compatibility. Errors are "
        "for the request itself: 413 for an upload above the size limit, 422 for a missing file "
        "or an unknown configuration version.\n\n"
        "**Privacy:** evidence can quote short passages of the CV. Passages with contact details "
        "or the name are withheld. Local development only (no authentication)."
    ),
)
async def analyze(
    request: Request,
    file: UploadFile = File(..., description="The CV: a PDF or DOCX file."),  # noqa: B008
    config_version: str | None = Form(
        None, pattern=r"^\d{1,4}\.\d{1,4}\.\d{1,4}$", description="Default: the server's version."
    ),
) -> ATSCompatibilityReport:
    analyzer: CompatibilityAnalyzer = request.app.state.compatibility_analyzer
    try:
        config = analyzer.config_for(config_version)
        content = await read_limited(file, analyzer.settings.max_upload_bytes)
    finally:
        await file.close()
    async with request.app.state.parse_semaphore:
        report = await run_in_threadpool(analyzer.analyze_upload, file.filename, content, config)
    logger.info(
        "compatibility analyzed",
        extra={
            "event": "compatibility_analyzed",
            "document_fingerprint": fingerprint(content),
            "duration_ms": report.metadata.duration_ms.get("total"),
        },
    )
    return report
