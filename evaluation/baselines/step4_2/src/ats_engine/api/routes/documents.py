"""Diagnostic document parsing endpoint.

WARNING: the response contains the full CV text (personal data). There is no
authentication yet, so this endpoint is intended for local development only. Do not
expose it on a network until access control is in place (planned for integration).
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

from fastapi import APIRouter, File, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from ats_engine.core.config import Settings
from ats_engine.core.errors import FileTooLargeError
from ats_engine.core.logging import get_logger
from ats_engine.core.privacy import fingerprint
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.document import ParsedDocument
from ats_engine.extraction.contact import redact
from ats_engine.extraction.service import ExtractionService
from ats_engine.parsing.service import DocumentParsingService, ensure_usable

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])
logger = get_logger(__name__)

_CHUNK = 1024 * 1024


def _error(code: str, description: str) -> dict[str, Any]:
    return {
        "description": f"`{code}`: {description}",
        "content": {
            "application/json": {
                "example": {"error": {"code": code, "message": description, "request_id": "…"}}
            }
        },
    }


ERROR_RESPONSES: dict[int | str, dict[str, Any]] = {
    413: _error(
        "file_too_large | page_limit_exceeded | resource_limit_exceeded",
        "Size, page or structural limit exceeded.",
    ),
    415: _error(
        "unsupported_file_type | file_content_mismatch",
        "Not a PDF/DOCX, or the file signature does not match the extension.",
    ),
    422: _error(
        "empty_document | malformed_document | password_protected | ocr_required | "
        "insufficient_extraction | invalid_input",
        "The document could not be read or yielded no usable text.",
    ),
    500: _error("internal_error", "Unexpected error (details are never returned)."),
    503: _error("ocr_unavailable", "OCR is enabled but Tesseract is not installed."),
    504: _error(
        "parsing_timeout", "Parsing exceeded ATS_PARSE_TIMEOUT_SECONDS; the worker was killed."
    ),
}


async def read_limited(upload: UploadFile, limit: int) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        chunk = await upload.read(_CHUNK)
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise FileTooLargeError(f"The file exceeds the maximum size of {limit} bytes.")
        chunks.append(chunk)
    return b"".join(chunks)


@router.post(
    "/parse",
    response_model=ParsedDocument,
    responses=ERROR_RESPONSES,
    summary="Parse a CV (PDF or DOCX) and return its structured content (diagnostic)",
    description=(
        "Extracts text, reading order, normalized text, structured blocks with source "
        "references, tables, hyperlinks, images, page classification (text / scanned / "
        "mixed / empty), OCR status and layout diagnostics.\n\n"
        "**No score is produced.** Layout findings are diagnostic only.\n\n"
        "**Privacy:** the response contains the full document text. This endpoint has no "
        "authentication and is intended for local development only."
    ),
)
async def parse_document(
    request: Request,
    file: UploadFile = File(..., description="A PDF or DOCX file."),  # noqa: B008
) -> ParsedDocument:
    settings: Settings = request.app.state.settings
    service: DocumentParsingService = request.app.state.parsing_service
    semaphore: asyncio.Semaphore = request.app.state.parse_semaphore
    try:
        content = await read_limited(file, settings.max_upload_bytes)
    finally:
        await file.close()
    async with semaphore:
        document = await run_in_threadpool(service.parse_upload, file.filename, content)
    logger.info(
        "document parsed",
        extra={
            "event": "document_parsed",
            "document_fingerprint": fingerprint(content),
            "file_size_bytes": len(content),
            "media_type": document.source.media_type.value,
            "page_count": document.page_count,
            "duration_ms": document.processing.duration_ms,
        },
    )
    return ensure_usable(document)


@router.post(
    "/extract",
    response_model=CVExtractionResult,
    responses=ERROR_RESPONSES,
    summary="Parse a CV and extract structured information (diagnostic)",
    description=(
        "Runs the secure parsing pipeline, then rule-based information extraction: sections, "
        "skills (with context and evidence), employment, education, certifications, projects, "
        "achievements, languages and overlap-aware durations.\n\n"
        "**No score is produced.** Extracted items are evidence found in the document, not "
        "verified qualifications. Unreadable pages make the result `partial`/`unavailable` "
        "instead of an error.\n\n"
        "**Privacy:** contact details are redacted unless `include_contact=true`. Evidence "
        "snippets quote the document. Local development only (no authentication)."
    ),
)
async def extract_document(
    request: Request,
    file: UploadFile = File(..., description="A PDF or DOCX file."),  # noqa: B008
    reference_date: date | None = Query(  # noqa: B008
        None, description="Date used for 'present' and durations (default: today)."
    ),
    include_contact: bool = Query(False, description="Return contact details unredacted."),
) -> CVExtractionResult:
    settings: Settings = request.app.state.settings
    parser: DocumentParsingService = request.app.state.parsing_service
    extractor: ExtractionService = request.app.state.extraction_service
    try:
        content = await read_limited(file, settings.max_upload_bytes)
    finally:
        await file.close()
    async with request.app.state.parse_semaphore:
        document = await run_in_threadpool(parser.parse_upload, file.filename, content)
    async with request.app.state.extract_semaphore:
        result = await run_in_threadpool(extractor.extract_cv, document, reference_date)
    if not include_contact and result.contact is not None:
        result = result.model_copy(update={"contact": redact(result.contact)})
    logger.info(
        "document extracted",
        extra={
            "event": "document_extracted",
            "document_fingerprint": fingerprint(content),
            "extraction_status": result.status.value,
            "skill_count": len(result.profile.skills),
            "employment_count": len(result.profile.employment),
            "duration_ms": result.metadata.duration_ms,
        },
    )
    return result
