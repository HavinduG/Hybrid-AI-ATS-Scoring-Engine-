"""Structured, privacy-safe error hierarchy.

Every engine error carries a stable machine-readable ``code`` and a *safe* message that
never includes document content or personal data. Internal diagnostic detail may be
attached via ``context`` but only with non-sensitive values (sizes, counts, enum names).
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Any


class ErrorCode(StrEnum):
    INVALID_INPUT = "invalid_input"
    EMPTY_DOCUMENT = "empty_document"
    UNSUPPORTED_FILE_TYPE = "unsupported_file_type"
    FILE_TOO_LARGE = "file_too_large"
    FILE_CONTENT_MISMATCH = "file_content_mismatch"
    MALFORMED_DOCUMENT = "malformed_document"
    RESOURCE_LIMIT_EXCEEDED = "resource_limit_exceeded"
    PARSING_FAILED = "parsing_failed"
    PASSWORD_PROTECTED = "password_protected"  # noqa: S105 - an error code, not a secret
    PAGE_LIMIT_EXCEEDED = "page_limit_exceeded"
    PARSING_TIMEOUT = "parsing_timeout"
    OCR_REQUIRED = "ocr_required"
    OCR_UNAVAILABLE = "ocr_unavailable"
    INSUFFICIENT_EXTRACTION = "insufficient_extraction"
    INSUFFICIENT_INFORMATION = "insufficient_information"
    CONFIGURATION_ERROR = "configuration_error"
    DEPENDENCY_UNAVAILABLE = "dependency_unavailable"
    NOT_FOUND = "not_found"
    INTERNAL_ERROR = "internal_error"


class ATSEngineError(Exception):
    """Base class for all expected engine errors."""

    code: ErrorCode = ErrorCode.INTERNAL_ERROR
    http_status: int = 500
    default_message: str = "An internal error occurred."

    def __init__(self, message: str | None = None, *, context: Mapping[str, Any] | None = None):
        self.message = message or self.default_message
        self.context: dict[str, Any] = dict(context or {})
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "message": self.message}


class InvalidInputError(ATSEngineError):
    code = ErrorCode.INVALID_INPUT
    http_status = 422
    default_message = "The request input is invalid."


class EmptyDocumentError(InvalidInputError):
    code = ErrorCode.EMPTY_DOCUMENT
    default_message = "The uploaded document is empty."


class UnsupportedFileTypeError(ATSEngineError):
    code = ErrorCode.UNSUPPORTED_FILE_TYPE
    http_status = 415
    default_message = "Unsupported file type. Only PDF and DOCX documents are accepted."


class FileTooLargeError(ATSEngineError):
    code = ErrorCode.FILE_TOO_LARGE
    http_status = 413
    default_message = "The uploaded file exceeds the maximum allowed size."


class FileContentMismatchError(ATSEngineError):
    code = ErrorCode.FILE_CONTENT_MISMATCH
    http_status = 415
    default_message = "The file content does not match its declared file type."


class MalformedDocumentError(ATSEngineError):
    code = ErrorCode.MALFORMED_DOCUMENT
    http_status = 422
    default_message = "The document is malformed or corrupted and cannot be processed."


class ResourceLimitExceededError(ATSEngineError):
    code = ErrorCode.RESOURCE_LIMIT_EXCEEDED
    http_status = 413
    default_message = "The document exceeds a processing resource limit."


class ParsingFailedError(ATSEngineError):
    code = ErrorCode.PARSING_FAILED
    http_status = 422
    default_message = "The document could not be parsed."


class InsufficientInformationError(ATSEngineError):
    """Raised when a score cannot be produced without inventing information."""

    code = ErrorCode.INSUFFICIENT_INFORMATION
    http_status = 422
    default_message = "Insufficient information to produce a reliable result."


class ConfigurationError(ATSEngineError):
    code = ErrorCode.CONFIGURATION_ERROR
    http_status = 500
    default_message = "The engine is misconfigured."


class DependencyUnavailableError(ATSEngineError):
    code = ErrorCode.DEPENDENCY_UNAVAILABLE
    http_status = 503
    default_message = "A required optional component is not installed or not enabled."


class PasswordProtectedError(ATSEngineError):
    code = ErrorCode.PASSWORD_PROTECTED
    http_status = 422
    default_message = "The document is password-protected and cannot be read."


class PageLimitExceededError(ResourceLimitExceededError):
    code = ErrorCode.PAGE_LIMIT_EXCEEDED
    default_message = "The document has more pages than the allowed maximum."


class ParsingTimeoutError(ATSEngineError):
    code = ErrorCode.PARSING_TIMEOUT
    http_status = 504
    default_message = "Document parsing exceeded the time limit and was stopped."


class OCRRequiredError(ATSEngineError):
    """The document has no extractable text layer and OCR is disabled."""

    code = ErrorCode.OCR_REQUIRED
    http_status = 422
    default_message = (
        "The document appears to be scanned (image-only) and OCR is disabled, so no text "
        "could be extracted."
    )


class OCRUnavailableError(ATSEngineError):
    code = ErrorCode.OCR_UNAVAILABLE
    http_status = 503
    default_message = "OCR is enabled but the Tesseract OCR engine is not available."


class InsufficientExtractionError(ATSEngineError):
    code = ErrorCode.INSUFFICIENT_EXTRACTION
    http_status = 422
    default_message = "Too little text could be extracted from the document to analyse it."
