"""Structured, privacy-safe logging.

* JSON (production) or human-readable console output.
* A request-id context variable is attached to every record.
* All messages and string ``extra`` fields pass through :func:`redact_pii`.
* Only whitelisted ``extra`` keys are emitted, so ad-hoc objects (e.g. parsed text)
  cannot accidentally reach the log sink.
"""

from __future__ import annotations

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any, Final

from ats_engine.core.config import LogFormat
from ats_engine.core.privacy import redact_pii

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)

# Only these structured fields may be emitted via ``extra=``.
SAFE_EXTRA_KEYS: Final[frozenset[str]] = frozenset(
    {
        "event",
        "method",
        "path",
        "status_code",
        "duration_ms",
        "error_code",
        "error_type",
        "file_size_bytes",
        "media_type",
        "page_count",
        "document_fingerprint",
        "component",
        "component_version",
        "scoring_config_version",
        "matching_config_version",
        "compatibility_config_version",
        "extraction_config_version",
        "compatibility_status",
        "job_match_status",
        "environment",
        "version",
    }
)


def _sanitise(value: Any) -> Any:
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, int | float | bool) or value is None:
        return value
    return redact_pii(str(value))


class RequestContextFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_pii(record.getMessage()),
            "request_id": getattr(record, "request_id", None),
        }
        for key in SAFE_EXTRA_KEYS:
            if key in record.__dict__:
                payload[key] = _sanitise(record.__dict__[key])
        if record.exc_info and record.exc_info[0] is not None:
            # Exception *type* only: messages/tracebacks may embed document content.
            payload["exception_type"] = record.exc_info[0].__name__
        return json.dumps(payload, ensure_ascii=False)


class ConsoleFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=UTC).strftime("%H:%M:%S")
        extras = " ".join(
            f"{k}={_sanitise(record.__dict__[k])}"
            for k in sorted(SAFE_EXTRA_KEYS)
            if k in record.__dict__
        )
        rid = getattr(record, "request_id", None)
        line = f"{ts} {record.levelname:<8} {record.name}: {redact_pii(record.getMessage())}"
        if rid:
            line += f" request_id={rid}"
        if extras:
            line += f" {extras}"
        if record.exc_info and record.exc_info[0] is not None:
            line += f" exception_type={record.exc_info[0].__name__}"
        return line


_CONFIGURED_MARKER: Final = "_ats_engine_handler"


# Document-processing libraries log raw document tokens/text at DEBUG/INFO (pdfminer
# echoes parsed PDF objects). They are capped regardless of the application log level
# so CV content can never reach the logs.
_DOCUMENT_LIBRARY_LOG_LEVELS: dict[str, int] = {
    "pdfminer": logging.ERROR,
    "pdfplumber": logging.ERROR,
    "pypdfium2": logging.ERROR,
    "docx": logging.WARNING,
    "PIL": logging.WARNING,
    "pytesseract": logging.WARNING,
    "multipart": logging.WARNING,
    "python_multipart": logging.WARNING,
}


def silence_document_libraries() -> None:
    for name, lib_level in _DOCUMENT_LIBRARY_LOG_LEVELS.items():
        logging.getLogger(name).setLevel(lib_level)


def configure_logging(level: str = "INFO", fmt: LogFormat = LogFormat.JSON) -> None:
    """Configure the root logger idempotently."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _CONFIGURED_MARKER, False):
            root.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    setattr(handler, _CONFIGURED_MARKER, True)
    handler.addFilter(RequestContextFilter())
    handler.setFormatter(JsonFormatter() if fmt is LogFormat.JSON else ConsoleFormatter())
    root.addHandler(handler)
    root.setLevel(level)

    # Uvicorn's access log prints full URLs (incl. query strings); we log requests ourselves.
    logging.getLogger("uvicorn.access").disabled = True
    silence_document_libraries()


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
