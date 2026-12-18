from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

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
from ats_engine.security.file_validation import sanitize_filename, validate_upload

MINIMAL_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def make_docx(extra: dict[str, bytes] | None = None, *, minimal: bool = True) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        if minimal:
            zf.writestr("[Content_Types].xml", "<Types/>")
            zf.writestr("word/document.xml", "<w:document/>")
        for name, data in (extra or {}).items():
            zf.writestr(name, data)
    return buffer.getvalue()


def test_valid_pdf_accepted(settings: Settings) -> None:
    source = validate_upload("My CV.pdf", MINIMAL_PDF, settings)
    assert source.media_type is MediaType.PDF
    assert source.size_bytes == len(MINIMAL_PDF)
    assert source.sha256 == hashlib.sha256(MINIMAL_PDF).hexdigest()
    assert source.filename == "My CV.pdf"


def test_valid_docx_accepted(settings: Settings) -> None:
    source = validate_upload("cv.DOCX", make_docx(), settings)
    assert source.media_type is MediaType.DOCX


def test_empty_rejected(settings: Settings) -> None:
    with pytest.raises(EmptyDocumentError):
        validate_upload("cv.pdf", b"", settings)


def test_too_large_rejected(settings: Settings) -> None:
    with pytest.raises(FileTooLargeError):
        validate_upload("cv.pdf", MINIMAL_PDF + b"0" * settings.max_upload_bytes, settings)


@pytest.mark.parametrize("name", ["cv.exe", "cv.txt", "cv", "cv.pdf.js", "cv.doc"])
def test_disallowed_extension_rejected(settings: Settings, name: str) -> None:
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload(name, MINIMAL_PDF, settings)


def test_extension_content_mismatch_rejected(settings: Settings) -> None:
    with pytest.raises(FileContentMismatchError):
        validate_upload("cv.pdf", make_docx(), settings)
    with pytest.raises(FileContentMismatchError):
        validate_upload("cv.docx", MINIMAL_PDF, settings)
    with pytest.raises(FileContentMismatchError):
        validate_upload("cv.pdf", b"MZ\x90\x00 executable", settings)


def test_legacy_doc_renamed_to_docx_rejected(settings: Settings) -> None:
    ole = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100
    with pytest.raises(UnsupportedFileTypeError, match="Legacy"):
        validate_upload("cv.docx", ole, settings)


def test_non_word_zip_rejected(settings: Settings) -> None:
    with pytest.raises(FileContentMismatchError):
        validate_upload("cv.docx", make_docx({"payload.txt": b"x"}, minimal=False), settings)


def test_truncated_zip_rejected(settings: Settings) -> None:
    with pytest.raises(MalformedDocumentError):
        validate_upload("cv.docx", b"PK\x03\x04garbage", settings)


def test_zip_path_traversal_rejected(settings: Settings) -> None:
    with pytest.raises(MalformedDocumentError, match="unsafe"):
        validate_upload("cv.docx", make_docx({"../evil.xml": b"x"}), settings)


def test_zip_bomb_rejected(settings: Settings) -> None:
    bomb = make_docx({"word/media/big.bin": b"\x00" * (8 * 1024 * 1024)})
    assert len(bomb) < settings.max_upload_bytes  # small on disk...
    with pytest.raises(ResourceLimitExceededError):  # ...but huge when expanded
        validate_upload("cv.docx", bomb, settings)


def test_too_many_entries_rejected(settings: Settings) -> None:
    tight = settings.model_copy(update={"max_docx_entries": 5})
    entries = {f"word/part{i}.xml": b"<x/>" for i in range(10)}
    with pytest.raises(ResourceLimitExceededError, match="too many"):
        validate_upload("cv.docx", make_docx(entries), tight)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\x\\cv.pdf", "cv.pdf"),
        ("cv<script>.pdf", "cv_script_.pdf"),
        ("", "document"),
        (None, "document"),
        ("...", "document"),
    ],
)
def test_sanitize_filename(raw: str | None, expected: str) -> None:
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_truncates_long_names() -> None:
    name = sanitize_filename("a" * 400 + ".pdf")
    assert len(name) <= 255
    assert name.endswith(".pdf")
