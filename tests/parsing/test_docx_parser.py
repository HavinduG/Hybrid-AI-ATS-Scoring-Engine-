"""DOCX extraction: document order, structure, and inert handling of active content."""

from __future__ import annotations

import socket
from collections.abc import Callable
from typing import Any

import pytest

from ats_engine.domain.document import (
    BlockType,
    ExtractionMethod,
    ParsedDocument,
    StructuralElement,
)
from tests.parsing.builders import NS, append_xml, docx_bytes, text_box_run
from tests.security_fixtures import FILLER, build_docx

Parse = Callable[..., ParsedDocument]


def _parse(parse: Parse, build: Callable[[Any], None]) -> ParsedDocument:
    return parse(docx_bytes(build), "cv.docx")


def _pos(doc: ParsedDocument, needle: str) -> int:
    idx = doc.reading_order_text.find(needle)
    assert idx >= 0, f"{needle!r} missing"
    return idx


def test_paragraphs_and_tables_keep_document_order(parse: Parse) -> None:
    def build(d: Any) -> None:
        d.add_heading("Alex Example", level=0)
        d.add_heading("Experience", level=1)
        d.add_paragraph("Paragraph before the table. " + FILLER)
        t = d.add_table(rows=1, cols=2)
        t.cell(0, 0).text = "2020-2024"
        t.cell(0, 1).text = "Platform Lead"
        d.add_paragraph("Paragraph after the table.")

    doc = _parse(parse, build)
    assert _pos(doc, "before the table") < _pos(doc, "Platform Lead") < _pos(doc, "after the table")
    assert doc.page_count is None  # DOCX has no reliable pagination
    assert all(b.bbox is None and b.page_number is None for b in doc.blocks)  # nothing fabricated
    headings = [b for b in doc.blocks if b.block_type is BlockType.HEADING]
    assert [h.heading_level for h in headings] == [0, 1]
    cell = next(b for b in doc.blocks if b.raw_text == "Platform Lead")
    assert cell.structural_element is StructuralElement.TABLE_CELL
    assert cell.extraction_method is ExtractionMethod.DOCX_XML
    assert doc.tables[0].cells[1].text == "Platform Lead"


def test_bullets_and_numbering_markers(parse: Parse) -> None:
    def build(d: Any) -> None:
        d.add_paragraph(FILLER)
        d.add_paragraph("Led migration to ASP.NET", style="List Bullet")
        d.add_paragraph("First numbered", style="List Number")
        d.add_paragraph("Second numbered", style="List Number")

    doc = _parse(parse, build)
    items = [b for b in doc.blocks if b.block_type is BlockType.LIST_ITEM]
    assert [b.list_marker for b in items] == ["•", "1.", "2."]
    assert "• Led migration to ASP.NET" in doc.normalized_text
    assert "2. Second numbered" in doc.normalized_text


def test_nested_tables_are_extracted_once_with_nesting(parse: Parse) -> None:
    def build(d: Any) -> None:
        d.add_paragraph(FILLER)
        outer = d.add_table(rows=1, cols=2)
        outer.cell(0, 0).text = "Outer left"
        inner = outer.cell(0, 1).add_table(rows=1, cols=2)
        inner.cell(0, 0).text = "Inner A"
        inner.cell(0, 1).text = "Inner B"

    doc = _parse(parse, build)
    assert doc.reading_order_text.count("Inner A") == 1
    assert doc.layout.has_nested_tables
    assert max(t.nesting_level for t in doc.tables) == 1
    assert "LAY-021" in {f.rule_id for f in doc.findings}
    assert _pos(doc, "Outer left") < _pos(doc, "Inner A") < _pos(doc, "Inner B")


def test_headers_and_footers_are_extracted_and_labelled(parse: Parse) -> None:
    def build(d: Any) -> None:
        d.sections[0].header.paragraphs[0].text = "alex@example.com | +1 555-0100"
        d.sections[0].footer.paragraphs[0].text = "References on request"
        d.add_paragraph(FILLER)

    doc = _parse(parse, build)
    header = next(b for b in doc.blocks if "alex@example.com" in b.raw_text)
    footer = next(b for b in doc.blocks if "References" in b.raw_text)
    assert header.structural_element is StructuralElement.HEADER
    assert footer.structural_element is StructuralElement.FOOTER
    assert _pos(doc, "alex@example.com") < _pos(doc, "Alex Example") < _pos(doc, "References")
    finding = next(f for f in doc.findings if f.rule_id == "LAY-040")
    assert finding.severity.value == "warning"  # contact details only in a header


@pytest.mark.parametrize("with_fallback", [True, False])
def test_text_box_extracted_once_after_its_anchor(parse: Parse, with_fallback: bool) -> None:
    def build(d: Any) -> None:
        anchor = d.add_paragraph("Anchor paragraph. " + FILLER)
        append_xml(
            anchor,
            text_box_run(["Box line one", "Kubernetes and Terraform"], with_fallback=with_fallback),
        )
        d.add_paragraph("Following paragraph.")

    doc = _parse(parse, build)
    assert doc.reading_order_text.count("Kubernetes and Terraform") == 1
    box = next(b for b in doc.blocks if b.raw_text == "Box line one")
    assert box.structural_element is StructuralElement.TEXT_BOX
    assert (
        _pos(doc, "Anchor paragraph") < _pos(doc, "Box line one") < _pos(doc, "Following paragraph")
    )
    assert "LAY-030" in {f.rule_id for f in doc.findings}


def test_hyperlinks_relationship_and_field(parse: Parse) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT

    def build(d: Any) -> None:
        p = d.add_paragraph("Profile: ")
        rid = p.part.relate_to("https://example.org/alex", RT.HYPERLINK, is_external=True)
        append_xml(
            p,
            f'<w:hyperlink {NS} r:id="{rid}"><w:r><w:t>example.org/alex</w:t></w:r></w:hyperlink>',
        )
        q = d.add_paragraph("Mail: ")
        for xml in (
            '<w:r {ns}><w:fldChar w:fldCharType="begin"/></w:r>',
            '<w:r {ns}><w:instrText xml:space="preserve"> HYPERLINK "mailto:alex@example.com" </w:instrText></w:r>',
            '<w:r {ns}><w:fldChar w:fldCharType="separate"/></w:r>',
            "<w:r {ns}><w:t>alex@example.com</w:t></w:r>",
            '<w:r {ns}><w:fldChar w:fldCharType="end"/></w:r>',
        ):
            append_xml(q, xml.format(ns=NS))
        d.add_paragraph(FILLER)

    doc = _parse(parse, build)
    assert {h.uri for h in doc.hyperlinks} == {
        "https://example.org/alex",
        "mailto:alex@example.com",
    }
    assert "Profile: example.org/alex" in doc.normalized_text
    assert "HYPERLINK" not in doc.reading_order_text  # field codes are not content


def test_deleted_revisions_and_field_codes_excluded(parse: Parse) -> None:
    body = (
        f"<w:p><w:r><w:t>{FILLER}</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Kept </w:t></w:r><w:del><w:r><w:delText>REMOVED</w:delText></w:r></w:del>"
        "<w:ins><w:r><w:t>inserted</w:t></w:r></w:ins></w:p>"
        "<w:p><w:sdt><w:sdtContent><w:r><w:t>Inside content control</w:t></w:r></w:sdtContent></w:sdt></w:p>"
    )
    doc = parse(build_docx(body), "cv.docx")
    assert "REMOVED" not in doc.reading_order_text
    assert "Kept inserted" in doc.normalized_text
    assert "Inside content control" in doc.normalized_text


def test_multi_column_section_reported(parse: Parse) -> None:
    body = (
        f"<w:p><w:r><w:t>{FILLER}</w:t></w:r></w:p>"
        '<w:sectPr><w:cols w:num="2" w:space="720"/></w:sectPr>'
    )
    doc = parse(build_docx(body), "cv.docx")
    assert doc.layout.docx_section_column_counts == [2]
    assert "LAY-001" in {f.rule_id for f in doc.findings}


def test_external_resources_are_never_fetched(
    parse: Parse, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_network(*_: Any, **__: Any) -> None:
        raise AssertionError("network access attempted during parsing")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    rels = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
        'Target="http://198.51.100.7/x.png" TargetMode="External"/></Relationships>'
    )
    body = (
        f"<w:p><w:r><w:t>{FILLER}</w:t></w:r></w:p>"
        '<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml"><v:imagedata r:link="rId9"/>'
        "</v:shape></w:pict></w:r></w:p>"
    )
    doc = parse(build_docx(body, doc_rels=rels), "cv.docx")
    assert "LAY-099" in {f.rule_id for f in doc.findings}
    assert doc.completeness.unsupported_elements
