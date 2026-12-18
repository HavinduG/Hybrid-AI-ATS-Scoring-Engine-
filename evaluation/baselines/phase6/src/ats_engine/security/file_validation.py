"""Validation of untrusted uploads *before* any parser touches them.

Checks (in order): non-empty, size limit, extension allow-list, magic bytes matching the
extension, and for DOCX a structural/zip-bomb inspection of the ZIP central directory.
Nothing is extracted or executed; only ZIP metadata is read.
"""

from __future__ import annotations

import hashlib
import io
import re
import unicodedata
import zipfile
from pathlib import PurePath
from typing import Final

from ats_engine.core.config import Settings
from ats_engine.core.errors import (
    EmptyDocumentError,
    FileContentMismatchError,
    FileTooLargeError,
    MalformedDocumentError,
    ResourceLimitExceededError,
    UnsupportedFileTypeError,
)
from ats_engine.domain.common import MediaType
from ats_engine.domain.document import DocumentSource

PDF_MAGIC: Final = b"%PDF-"
ZIP_MAGIC: Final = b"PK\x03\x04"
# Legacy binary Office (.doc) — explicitly rejected.
OLE_MAGIC: Final = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
PDF_HEADER_SEARCH_WINDOW: Final = 1024  # spec allows leading junk before %PDF-
DOCX_REQUIRED_ENTRIES: Final = frozenset({"[Content_Types].xml", "word/document.xml"})
MAX_FILENAME_LENGTH: Final = 255

_EXTENSION_TO_MEDIA_TYPE: Final = {".pdf": MediaType.PDF, ".docx": MediaType.DOCX}
_UNSAFE_FILENAME_CHARS: Final = re.compile(r"[^\w.\- ]")


def sanitize_filename(filename: str | None) -> str:
    """Return a safe basename: no directories, control chars or path tricks."""
    if not filename:
        return "document"
    normalized = unicodedata.normalize("NFKC", filename).replace("\\", "/")
    name = PurePath(normalized).name
    name = _UNSAFE_FILENAME_CHARS.sub("_", name).strip(" .")
    if not name:
        return "document"
    if len(name) > MAX_FILENAME_LENGTH:
        stem, dot, ext = name.rpartition(".")
        name = (stem[: MAX_FILENAME_LENGTH - len(ext) - 1] + dot + ext) if dot else name[:255]
    return name


def _detect_media_type(content: bytes) -> MediaType | None:
    if PDF_MAGIC in content[:PDF_HEADER_SEARCH_WINDOW]:
        return MediaType.PDF
    if content.startswith(ZIP_MAGIC):
        return MediaType.DOCX  # confirmed structurally in _inspect_docx
    return None


def _inspect_docx(content: bytes, settings: Settings) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
    except (zipfile.BadZipFile, zipfile.LargeZipFile, ValueError, EOFError) as exc:
        raise MalformedDocumentError("The DOCX file is not a valid ZIP container.") from exc

    if len(infos) > settings.max_docx_entries:
        raise ResourceLimitExceededError("The DOCX file contains too many internal parts.")

    names = {info.filename for info in infos}
    if not DOCX_REQUIRED_ENTRIES.issubset(names):
        raise FileContentMismatchError("The file is a ZIP archive but not a Word document.")

    total_uncompressed = 0
    for info in infos:
        if info.filename.startswith("/") or ".." in PurePath(info.filename).parts:
            raise MalformedDocumentError("The DOCX file contains unsafe internal paths.")
        if info.flag_bits & 0x1:
            raise MalformedDocumentError("Encrypted DOCX files are not supported.")
        total_uncompressed += info.file_size
        if info.compress_size > 0:
            ratio = info.file_size / info.compress_size
            if ratio > settings.max_docx_compression_ratio and info.file_size > 1024 * 1024:
                raise ResourceLimitExceededError(
                    "The DOCX file has a suspicious compression ratio."
                )
    if total_uncompressed > settings.max_docx_uncompressed_bytes:
        raise ResourceLimitExceededError("The DOCX file expands beyond the allowed size.")


def validate_upload(filename: str | None, content: bytes, settings: Settings) -> DocumentSource:
    """Validate an untrusted upload and return its content-free metadata.

    Raises a subclass of ``ATSEngineError`` on any violation.
    """
    if not content:
        raise EmptyDocumentError()
    if len(content) > settings.max_upload_bytes:
        raise FileTooLargeError(
            f"The file exceeds the maximum size of {settings.max_upload_bytes} bytes.",
            context={"size_bytes": len(content)},
        )

    safe_name = sanitize_filename(filename)
    extension = PurePath(safe_name).suffix.lower()
    if extension not in settings.allowed_extensions:
        raise UnsupportedFileTypeError()
    declared = _EXTENSION_TO_MEDIA_TYPE[extension]

    if content.startswith(OLE_MAGIC):
        raise UnsupportedFileTypeError(
            "Legacy .doc (OLE) files are not supported. Please upload PDF or DOCX."
        )
    detected = _detect_media_type(content)
    if detected is None or detected is not declared:
        raise FileContentMismatchError()

    if detected is MediaType.DOCX:
        _inspect_docx(content, settings)

    return DocumentSource(
        filename=safe_name,
        media_type=detected,
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
    )
