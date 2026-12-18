"""Exception handlers producing a uniform, privacy-safe error envelope.

Envelope: ``{"error": {"code": str, "message": str, "request_id": str | None, "details": [...]}}``
Request bodies (CV text, job descriptions) are never echoed back in errors.
"""

from __future__ import annotations

from typing import Any, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from ats_engine.core.errors import ATSEngineError, ErrorCode
from ats_engine.core.logging import get_logger, request_id_var

logger = get_logger(__name__)


def _envelope(
    status_code: int, code: str, message: str, details: list[dict[str, Any]] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": code, "message": message, "request_id": request_id_var.get()}
    }
    if details:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


async def handle_engine_error(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(ATSEngineError, exc)
    level = logger.error if exc.http_status >= 500 else logger.info
    level(
        "engine error",
        extra={
            "event": "engine_error",
            "error_code": exc.code.value,
            "status_code": exc.http_status,
        },
    )
    return _envelope(exc.http_status, exc.code.value, exc.message)


async def handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(RequestValidationError, exc)
    # Pydantic errors include the offending ``input``; drop it to avoid echoing PII.
    details = [
        {
            "loc": [str(p) for p in err.get("loc", ())],
            "msg": err.get("msg", ""),
            "type": err.get("type", ""),
        }
        for err in exc.errors()
    ]
    return _envelope(422, ErrorCode.INVALID_INPUT.value, "The request input is invalid.", details)


async def handle_http_error(_: Request, exc: Exception) -> JSONResponse:
    exc = cast(StarletteHTTPException, exc)
    code = ErrorCode.NOT_FOUND.value if exc.status_code == 404 else f"http_{exc.status_code}"
    message = exc.detail if isinstance(exc.detail, str) else "HTTP error."
    return _envelope(exc.status_code, code, message)


async def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
    # Log the exception type only: messages/tracebacks may contain document content.
    logger.error(
        "unhandled exception",
        extra={"event": "unhandled_exception", "error_type": type(exc).__name__},
    )
    return _envelope(500, ErrorCode.INTERNAL_ERROR.value, "An internal error occurred.")


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ATSEngineError, handle_engine_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, handle_http_error)
    app.add_exception_handler(Exception, handle_unexpected_error)
