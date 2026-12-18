"""Synthetic hostile / malformed documents, built in memory (nothing real, nothing committed).

Each fixture names the stable API error code it must produce, or ``None`` when the
document must be parsed safely, with the hazard reported rather than acted on.
Used by the security tests and by ``evaluation/tools/run_parsing_benchmark.py``.
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

_CT = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" ContentType="{main}"/>'
    "</Types>"
)
_MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"
_MACRO_MAIN = "application/vnd.ms-word.document.macroEnabled.main+xml"
_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
    "</Relationships>"
)
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
FILLER = (
    "Alex Example, Software Engineer. Experienced in Python, C++ and PostgreSQL. "
    "Built reliable services and data pipelines for fictional organisations. "
)


def _paragraphs(n: int = 4) -> str:
    return "".join(f"<w:p><w:r><w:t>{FILLER}</w:t></w:r></w:p>" for _ in range(n))


def build_docx(
    body: str | None = None,
    *,
    main_content_type: str = _MAIN,
    document_xml: str | None = None,
    doc_rels: str | None = None,
    extra: dict[str, bytes] | None = None,
    omit_document: bool = False,
) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CT.format(main=main_content_type))
        z.writestr("_rels/.rels", _RELS)
        if not omit_document:
            xml = document_xml or (
                f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {_W}><w:body>'
                f"{body if body is not None else _paragraphs()}</w:body></w:document>"
            )
            z.writestr("word/document.xml", xml)
        if doc_rels is not None:
            z.writestr("word/_rels/document.xml.rels", doc_rels)
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return buf.getvalue()


def build_pdf(pages: int = 1, *, text: bool = True, encrypt: str | None = None) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4, invariant=1, encrypt=encrypt)
    for i in range(pages):
        if text:
            c.setFont("Helvetica", 11)
            y = 780
            for line in (f"Alex Example - page {i + 1}", *FILLER.split(". ")):
                c.drawString(60, y, line)
                y -= 16
        c.showPage()
    c.save()
    return buf.getvalue()


def _zip_bomb() -> bytes:
    return build_docx(extra={"word/media/padding.bin": b"\0" * (60 * 1024 * 1024)})


def _many_entries() -> bytes:
    return build_docx(extra={f"customXml/item{i}.xml": b"<a/>" for i in range(2_100)})


def _nested_tables(depth: int) -> bytes:
    inner = f"<w:p><w:r><w:t>{FILLER}</w:t></w:r></w:p>"
    for _ in range(depth):
        inner = f"<w:tbl><w:tr><w:tc>{inner}<w:p/></w:tc></w:tr></w:tbl>"
    return build_docx(_paragraphs(2) + inner + "<w:p/>")


_BILLION_LAUGHS = (
    '<?xml version="1.0"?><!DOCTYPE lolz [<!ENTITY lol "lol">'
    '<!ENTITY lol2 "&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;&lol;">'
    '<!ENTITY lol3 "&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;&lol2;">]>'
    f"<w:document {_W}><w:body><w:p><w:r><w:t>&lol3;</w:t></w:r></w:p></w:body></w:document>"
)
_XXE = (
    '<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///C:/Windows/win.ini">]>'
    f"<w:document {_W}><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>"
)
_EXTERNAL_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
    'Target="http://198.51.100.7/tracker.png" TargetMode="External"/>'
    "</Relationships>"
)
_LINKED_IMAGE_BODY = _paragraphs() + (
    '<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="width:10pt;height:10pt">'
    '<v:imagedata r:link="rId9"/></v:shape></w:pict></w:r></w:p>'
)
_OLE_BODY = _paragraphs() + (
    '<w:p><w:r><w:object><v:shape xmlns:v="urn:schemas-microsoft-com:vml" style="width:10pt;height:10pt"/>'
    '<o:OLEObject xmlns:o="urn:schemas-microsoft-com:office:office" Type="Embed" ProgID="Package" r:id="rId8"/>'
    "</w:object></w:r></w:p>"
)


@dataclass(frozen=True)
class SecurityFixture:
    name: str
    filename: str
    build: Callable[[], bytes]
    expected_error: str | None
    description: str
    settings_overrides: dict[str, object] = field(default_factory=dict)
    expected_finding: str | None = None


def security_fixtures(max_upload_bytes: int, max_pages: int) -> list[SecurityFixture]:
    return [
        SecurityFixture("empty_file", "cv.pdf", lambda: b"", "empty_document", "Zero-byte upload."),
        SecurityFixture(
            "oversized",
            "cv.pdf",
            lambda: b"%PDF-1.4\n" + b"0" * max_upload_bytes,
            "file_too_large",
            "One byte over the upload limit.",
        ),
        SecurityFixture(
            "unsupported_extension",
            "cv.exe",
            lambda: b"MZ\x90\x00" + b"\0" * 100,
            "unsupported_file_type",
            "Executable extension.",
        ),
        SecurityFixture(
            "legacy_doc_ole",
            "cv.doc",
            lambda: b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504,
            "unsupported_file_type",
            "Legacy OLE .doc.",
        ),
        SecurityFixture(
            "pdf_signature_mismatch",
            "cv.pdf",
            build_docx,
            "file_content_mismatch",
            "ZIP bytes named .pdf.",
        ),
        SecurityFixture(
            "docx_signature_mismatch",
            "cv.docx",
            build_pdf,
            "file_content_mismatch",
            "PDF bytes named .docx.",
        ),
        SecurityFixture(
            "corrupted_pdf",
            "cv.pdf",
            lambda: b"%PDF-1.7\n1 0 obj << /Type /Catalog >>\ngarbage\n%%EOF",
            "malformed_document",
            "PDF header with no valid structure.",
        ),
        SecurityFixture(
            "truncated_pdf",
            "cv.pdf",
            lambda: build_pdf(2)[:400],
            "malformed_document",
            "Valid PDF cut after 400 bytes.",
        ),
        SecurityFixture(
            "password_protected_pdf",
            "cv.pdf",
            lambda: build_pdf(encrypt="s3cret-fixture"),
            "password_protected",
            "PDF with a user password.",
        ),
        SecurityFixture(
            "page_limit",
            "cv.pdf",
            lambda: build_pdf(max_pages + 1),
            "page_limit_exceeded",
            "One page over the page limit.",
        ),
        SecurityFixture(
            "blank_pdf",
            "cv.pdf",
            lambda: build_pdf(1, text=False),
            "empty_document",
            "PDF whose only page is blank.",
        ),
        SecurityFixture(
            "docx_zip_bomb",
            "cv.docx",
            _zip_bomb,
            "resource_limit_exceeded",
            "60 MiB of zeros compressed ~1000:1.",
        ),
        SecurityFixture(
            "docx_too_many_entries",
            "cv.docx",
            _many_entries,
            "resource_limit_exceeded",
            "2,100 ZIP entries.",
        ),
        SecurityFixture(
            "docx_path_traversal",
            "cv.docx",
            lambda: build_docx(extra={"../../evil.xml": b"<a/>"}),
            "malformed_document",
            "ZIP entry escaping the archive root.",
        ),
        SecurityFixture(
            "docx_missing_document",
            "cv.docx",
            lambda: build_docx(omit_document=True),
            "file_content_mismatch",
            "ZIP with no word/document.xml: not a Word document.",
        ),
        SecurityFixture(
            "docx_billion_laughs",
            "cv.docx",
            lambda: build_docx(document_xml=_BILLION_LAUGHS),
            "malformed_document",
            "Entity-expansion DTD.",
        ),
        SecurityFixture(
            "docx_xxe",
            "cv.docx",
            lambda: build_docx(document_xml=_XXE),
            "malformed_document",
            "External entity pointing at a local file.",
        ),
        SecurityFixture(
            "docx_macro_enabled",
            "cv.docx",
            lambda: build_docx(main_content_type=_MACRO_MAIN),
            "unsupported_file_type",
            "Macro-enabled main document renamed to .docx.",
        ),
        SecurityFixture(
            "docx_nesting_limit",
            "cv.docx",
            lambda: _nested_tables(8),
            "resource_limit_exceeded",
            "Tables nested 8 deep (limit 5).",
        ),
        SecurityFixture(
            "docx_empty_body",
            "cv.docx",
            lambda: build_docx("<w:p/>"),
            "empty_document",
            "Valid DOCX with no text.",
        ),
        SecurityFixture(
            "docx_external_image_link",
            "cv.docx",
            lambda: build_docx(_LINKED_IMAGE_BODY, doc_rels=_EXTERNAL_RELS),
            None,
            "Remote linked image: must not be fetched; reported as unsupported.",
            expected_finding="LAY-099",
        ),
        SecurityFixture(
            "docx_embedded_ole",
            "cv.docx",
            lambda: build_docx(_OLE_BODY),
            None,
            "Embedded OLE object: must not be executed; reported as unsupported.",
            expected_finding="LAY-099",
        ),
        SecurityFixture(
            "parse_timeout",
            "cv.pdf",
            lambda: build_pdf(3),
            "parsing_timeout",
            "Valid PDF with a 0.05 s parse timeout (worker is killed).",
            settings_overrides={"parse_timeout_seconds": 0.05},
        ),
    ]


__all__ = ["FILLER", "SecurityFixture", "build_docx", "build_pdf", "security_fixtures"]
