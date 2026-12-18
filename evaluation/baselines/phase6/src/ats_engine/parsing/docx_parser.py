"""DOCX extraction with python-docx + a document-order XML walk.

Design points:

* **Safe XML.** Before python-docx opens the package, every XML part is size-checked
  and rejected if it declares a DTD or entities (XXE / "billion laughs"). python-docx's
  own lxml parser also has entity resolution disabled.
* **Document order.** Paragraphs, tables (including nested tables), content controls and
  text boxes are walked in the order they appear in ``document.xml``. Tables are *not*
  extracted after all paragraphs.
* **Text boxes** become separate ``text_box`` blocks placed right after their anchor
  paragraph. For ``mc:AlternateContent`` only the first ``mc:Choice`` is read, so a text
  box stored twice (DrawingML + VML fallback) is not duplicated.
* **Headers/footers** are read from the parts referenced by section properties,
  de-duplicated per part, and placed before (headers) / after (footers) the body.
* **Not executed or fetched:** macros, OLE objects, external relationships, linked
  images, alt-chunks. They are reported as unsupported elements.
* **No invented geometry.** DOCX has no rendered pagination, so ``page_number`` and
  ``bbox`` are always ``None``.
"""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from ats_engine.core.config import Settings
from ats_engine.core.errors import (
    ATSEngineError,
    DependencyUnavailableError,
    MalformedDocumentError,
    ResourceLimitExceededError,
    UnsupportedFileTypeError,
)
from ats_engine.domain.common import ComponentInfo, MediaType
from ats_engine.domain.document import (
    BlockType,
    DocumentSource,
    ExtractedDocument,
    ExtractionMethod,
    FindingCategory,
    Hyperlink,
    ImageInfo,
    LayoutFinding,
    RawBlock,
    Severity,
    StructuralElement,
    Table,
    TableCell,
    TableCellRef,
)
from ats_engine.domain.evidence import Evidence, EvidenceOrigin
from ats_engine.interfaces.parsing import DocumentParser
from ats_engine.parsing.config import ParsingConfig

PARSER_NAME: Final = "python-docx-ordered"
PARSER_VERSION: Final = "1.0.0"

W: Final = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R: Final = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
MC: Final = "http://schemas.openxmlformats.org/markup-compatibility/2006"
A: Final = "http://schemas.openxmlformats.org/drawingml/2006/main"
WP: Final = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
V: Final = "urn:schemas-microsoft-com:vml"

_DTD_RE: Final = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)
_HYPERLINK_FIELD_RE: Final = re.compile(r'HYPERLINK\s+"([^"]+)"', re.IGNORECASE)
_HEADING_RE: Final = re.compile(r"^heading\s*(\d)$", re.IGNORECASE)
MACRO_MAIN_TYPE: Final = "application/vnd.ms-word.document.macroEnabled.main+xml"


def _w(tag: str) -> str:
    return f"{{{W}}}{tag}"


def _attr(el: Any, name: str, ns: str = W) -> str | None:
    value = el.get(f"{{{ns}}}{name}")
    return str(value) if value is not None else None


def _local(el: Any) -> str:
    tag = el.tag
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _ns(el: Any) -> str:
    tag = el.tag
    return tag[1:].split("}", 1)[0] if isinstance(tag, str) and tag.startswith("{") else ""


def _to_roman(n: int) -> str:
    out = ""
    for value, sym in (
        (1000, "m"),
        (900, "cm"),
        (500, "d"),
        (400, "cd"),
        (100, "c"),
        (90, "xc"),
        (50, "l"),
        (40, "xl"),
        (10, "x"),
        (9, "ix"),
        (5, "v"),
        (4, "iv"),
        (1, "i"),
    ):
        while n >= value:
            out, n = out + sym, n - value
    return out


def _to_letters(n: int) -> str:
    out = ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("a") + rem) + out
    return out


def _format_number(n: int, fmt: str) -> str:
    if fmt == "lowerLetter":
        return _to_letters(n)
    if fmt == "upperLetter":
        return _to_letters(n).upper()
    if fmt == "lowerRoman":
        return _to_roman(n)
    if fmt == "upperRoman":
        return _to_roman(n).upper()
    return str(n)


def scan_docx_xml_safety(path: Path, settings: Settings) -> list[str]:
    """Reject DTD/entity declarations and oversized XML parts; report active content.

    Returns a list of unsupported/active elements found (never executed).
    """
    notes: list[str] = []
    try:
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                name = info.filename
                lower = name.lower()
                if lower.endswith("vbaproject.bin"):
                    notes.append("macros (VBA project present; not executed)")
                if lower.startswith("word/embeddings/"):
                    notes.append("embedded OLE objects (not executed or extracted)")
                if lower.startswith("word/activex/"):
                    notes.append("ActiveX controls (not executed)")
                if not lower.endswith((".xml", ".rels")):
                    continue
                if info.file_size > settings.max_docx_xml_part_bytes:
                    raise ResourceLimitExceededError("A DOCX XML part exceeds the size limit.")
                data = archive.read(info)
                if _DTD_RE.search(data):
                    raise MalformedDocumentError(
                        "The DOCX file contains DTD or entity declarations, which are not allowed."
                    )
                if name == "[Content_Types].xml" and MACRO_MAIN_TYPE.encode() in data:
                    raise UnsupportedFileTypeError(
                        "Macro-enabled Word documents are not supported."
                    )
    except ATSEngineError:
        raise
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        raise MalformedDocumentError() from exc
    return sorted(set(notes))


@dataclass
class _StyleInfo:
    name: str
    outline_level: int | None
    num_id: str | None
    ilvl: int


@dataclass
class _WalkState:
    blocks: list[RawBlock] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    links: list[Hyperlink] = field(default_factory=list)
    images: list[ImageInfo] = field(default_factory=list)
    unsupported: set[str] = field(default_factory=set)
    text_box_count: int = 0
    table_counter: int = 0
    max_nesting: int = 0
    list_counters: dict[str, list[int]] = field(default_factory=dict)


@dataclass
class _ParaContent:
    parts: list[str] = field(default_factory=list)
    text_boxes: list[Any] = field(default_factory=list)
    links: list[tuple[str, str, bool]] = field(default_factory=list)  # uri, text, internal

    @property
    def text(self) -> str:
        return "".join(self.parts)


class PythonDocxParser(DocumentParser):
    def __init__(self, settings: Settings, config: ParsingConfig) -> None:
        self._settings = settings
        self._extra_heading_styles = {s.lower() for s in config.docx.extra_heading_styles}

    @property
    def info(self) -> ComponentInfo:
        return ComponentInfo(name=PARSER_NAME, version=PARSER_VERSION)

    @property
    def supported_media_types(self) -> frozenset[MediaType]:
        return frozenset({MediaType.DOCX})

    # ------------------------------------------------------------------ entry point

    def extract(self, path: Path, source: DocumentSource) -> ExtractedDocument:
        try:
            import docx
        except ImportError as exc:  # pragma: no cover
            raise DependencyUnavailableError(
                "DOCX parsing requires the 'parsing' extra (python-docx)."
            ) from exc

        notes = scan_docx_xml_safety(path, self._settings)
        try:
            document = docx.Document(str(path))
        except ATSEngineError:
            raise
        except ValueError as exc:
            raise UnsupportedFileTypeError("The file is not a supported Word document.") from exc
        except Exception as exc:
            raise MalformedDocumentError() from exc

        try:
            return self._extract(document, source, notes)
        except ATSEngineError:
            raise
        except Exception as exc:
            raise MalformedDocumentError() from exc

    def _extract(
        self, document: Any, source: DocumentSource, notes: list[str]
    ) -> ExtractedDocument:
        self._doc_part = document.part
        self._styles = self._load_styles(document)
        self._numbering = self._load_numbering(document)
        state = _WalkState()
        state.unsupported.update(notes)
        self._state = state

        body = document.element.body
        sect_prs = body.findall(f".//{_w('sectPr')}")
        header_parts, footer_parts = self._header_footer_parts(sect_prs)
        column_counts = []
        for sp in sect_prs:
            cols = sp.find(_w("cols"))
            num = _attr(cols, "num") if cols is not None else None
            column_counts.append(int(num) if num and num.isdigit() else 1)

        for part in header_parts:
            self._walk(part.element, StructuralElement.HEADER, None, 0, part)
        self._walk(body, StructuralElement.BODY, None, 0, self._doc_part)
        for part in footer_parts:
            self._walk(part.element, StructuralElement.FOOTER, None, 0, part)

        self._detect_unsupported_parts(document)
        findings = self._structure_findings(state, column_counts)
        raw_text = "\n".join(b.text for b in state.blocks)
        return ExtractedDocument(
            document_id=source.document_id,
            source=source,
            page_count=None,
            raw_text=raw_text,
            blocks=state.blocks,
            tables=state.tables,
            hyperlinks=state.links,
            images=state.images,
            pages=[],
            findings=findings,
            docx_section_column_counts=column_counts,
            unsupported_elements=sorted(state.unsupported),
            warnings=[],
            limitations=[
                "DOCX files have no rendered pagination: page numbers and positions are not "
                "available, and the page limit cannot be applied (structural limits are used).",
                "Floating text boxes are placed after the paragraph they are anchored to; "
                "their visual position on the page is not known.",
                "Text inside images, charts and SmartArt is not extracted (OCR of DOCX images "
                "is not supported).",
            ],
            parser=PARSER_NAME,
            parser_version=PARSER_VERSION,
        )

    # ------------------------------------------------------------------ package helpers

    def _header_footer_parts(self, sect_prs: list[Any]) -> tuple[list[Any], list[Any]]:
        headers: list[Any] = []
        footers: list[Any] = []
        seen: set[str] = set()
        rels = self._doc_part.rels
        for sp in sect_prs:
            for ref in sp:
                kind = _local(ref)
                if kind not in ("headerReference", "footerReference"):
                    continue
                rid = _attr(ref, "id", R)
                rel = rels.get(rid) if rid else None
                if rel is None or rel.is_external:
                    continue
                part = rel.target_part
                name = str(part.partname)
                if name in seen:
                    continue
                seen.add(name)
                (headers if kind == "headerReference" else footers).append(part)
        return headers, footers

    def _load_styles(self, document: Any) -> dict[str, _StyleInfo]:
        styles: dict[str, _StyleInfo] = {}
        raw: dict[str, tuple[str, int | None, str | None, int, str | None]] = {}
        try:
            root = document.styles.element
        except Exception:
            return styles
        for st in root.findall(_w("style")):
            sid = _attr(st, "styleId")
            if not sid:
                continue
            name_el = st.find(_w("name"))
            name = (_attr(name_el, "val") or sid) if name_el is not None else sid
            ppr = st.find(_w("pPr"))
            outline = num_id = None
            ilvl = 0
            if ppr is not None:
                ol = ppr.find(_w("outlineLvl"))
                if ol is not None and (_attr(ol, "val") or "").isdigit():
                    outline = int(_attr(ol, "val") or 0)
                num = ppr.find(_w("numPr"))
                if num is not None:
                    nid = num.find(_w("numId"))
                    lvl = num.find(_w("ilvl"))
                    num_id = _attr(nid, "val") if nid is not None else None
                    ilvl = int(_attr(lvl, "val") or 0) if lvl is not None else 0
            based = st.find(_w("basedOn"))
            raw[sid] = (
                name,
                outline,
                num_id,
                ilvl,
                _attr(based, "val") if based is not None else None,
            )

        def resolve(sid: str, depth: int = 0) -> _StyleInfo:
            name, outline, num_id, ilvl, based = raw[sid]
            if depth < 10 and based in raw and (outline is None or num_id is None):
                parent = resolve(based, depth + 1)
                outline = outline if outline is not None else parent.outline_level
                if num_id is None:
                    num_id, ilvl = parent.num_id, parent.ilvl
            return _StyleInfo(name=name, outline_level=outline, num_id=num_id, ilvl=ilvl)

        for sid in raw:
            styles[sid] = resolve(sid)
        return styles

    def _load_numbering(self, document: Any) -> dict[str, dict[int, tuple[str, str, int]]]:
        """numId -> ilvl -> (numFmt, lvlText, start)."""
        try:
            root = document.part.numbering_part.element
        except Exception:
            return {}
        abstract: dict[str, dict[int, tuple[str, str, int]]] = {}
        for an in root.findall(_w("abstractNum")):
            aid = _attr(an, "abstractNumId") or ""
            levels: dict[int, tuple[str, str, int]] = {}
            for lvl in an.findall(_w("lvl")):
                il = int(_attr(lvl, "ilvl") or 0)
                fmt_el, text_el, start_el = (
                    lvl.find(_w("numFmt")),
                    lvl.find(_w("lvlText")),
                    lvl.find(_w("start")),
                )
                fmt = (_attr(fmt_el, "val") if fmt_el is not None else None) or "decimal"
                text = (_attr(text_el, "val") if text_el is not None else None) or ""
                start = int(_attr(start_el, "val") or 1) if start_el is not None else 1
                levels[il] = (fmt, text, start)
            abstract[aid] = levels
        out: dict[str, dict[int, tuple[str, str, int]]] = {}
        for num in root.findall(_w("num")):
            nid = _attr(num, "numId") or ""
            ref = num.find(_w("abstractNumId"))
            ref_id = _attr(ref, "val") if ref is not None else None
            if ref_id is not None and ref_id in abstract:
                out[nid] = abstract[ref_id]
        return out

    def _detect_unsupported_parts(self, document: Any) -> None:
        for rel in self._doc_part.rels.values():
            rt = rel.reltype.rsplit("/", 1)[-1]
            if rel.is_external and rt not in ("hyperlink",):
                self._state.unsupported.add(f"external {rt} relationship (not fetched)")
            elif rt in ("footnotes", "endnotes"):
                if len(rel.target_part.blob) > 2048:  # beyond the default separator notes
                    self._state.unsupported.add(f"{rt} (text not extracted)")
            elif rt == "comments":
                self._state.unsupported.add("comments (not extracted)")

    # ------------------------------------------------------------------ walking

    def _add_block(self, **fields: Any) -> RawBlock:
        state = self._state
        if len(state.blocks) >= self._settings.max_docx_blocks:
            raise ResourceLimitExceededError("The DOCX file contains too many text blocks.")
        index = len(state.blocks)
        block = RawBlock(
            block_id=f"d-b{index:04d}",
            extraction_index=index,
            extraction_method=ExtractionMethod.DOCX_XML,
            **fields,
        )
        state.blocks.append(block)
        return block

    def _walk(
        self,
        container: Any,
        element: StructuralElement,
        cell: TableCellRef | None,
        nesting: int,
        part: Any,
        sink: tuple[list[str], list[str]] | None = None,
    ) -> None:
        """Walk block-level content in document order.

        ``sink`` collects (block_ids, nested_table_ids) when walking a table cell.
        """
        for child in container:
            name, ns = _local(child), _ns(child)
            if ns == W and name == "p":
                ids = self._paragraph(child, element, cell, nesting, part, sink)
                if sink is not None:
                    sink[0].extend(ids)
            elif ns == W and name == "tbl":
                table_id = self._table(child, element, nesting + (1 if cell else 0), cell, part)
                if sink is not None:
                    sink[1].append(table_id)
            elif ns == W and name in ("sdt",):
                content = child.find(_w("sdtContent"))
                if content is not None:
                    self._walk(content, element, cell, nesting, part, sink)
            elif ns == W and name in ("customXml", "ins", "smartTag"):
                self._walk(child, element, cell, nesting, part, sink)
            elif ns == MC and name == "AlternateContent":
                branch = child.find(f"{{{MC}}}Choice")
                if branch is None:
                    branch = child.find(f"{{{MC}}}Fallback")
                if branch is not None:
                    self._walk(branch, element, cell, nesting, part, sink)
            elif ns == W and name == "altChunk":
                self._state.unsupported.add("altChunk imported content (not extracted)")

    def _paragraph(
        self,
        p: Any,
        element: StructuralElement,
        cell: TableCellRef | None,
        nesting: int,
        part: Any,
        sink: tuple[list[str], list[str]] | None,
    ) -> list[str]:
        content = _ParaContent()
        self._collect(p, content, part)
        text = content.text.strip("\n")
        ids: list[str] = []
        block_id: str | None = None
        if text.strip():
            heading, marker, level = self._paragraph_style(p)
            if marker:
                text = f"{marker} {text}"
            block = self._add_block(
                structural_element=(
                    StructuralElement.TABLE_CELL
                    if cell is not None and element is StructuralElement.BODY
                    else element
                ),
                block_type=(
                    BlockType.LIST_ITEM
                    if marker
                    else BlockType.HEADING
                    if heading is not None
                    else BlockType.PARAGRAPH
                ),
                heading_level=heading,
                list_marker=marker,
                list_level=level if marker else None,
                text=text,
                table_cell=cell,
            )
            block_id = block.block_id
            ids.append(block_id)
        for uri, anchor, internal in content.links:
            self._state.links.append(
                Hyperlink(
                    uri=uri, anchor_text=anchor or None, block_id=block_id, is_internal=internal
                )
            )
        for box in content.text_boxes:
            self._state.text_box_count += 1
            box_sink: tuple[list[str], list[str]] = ([], [])
            self._walk(box, StructuralElement.TEXT_BOX, cell, nesting, part, box_sink)
            ids.extend(box_sink[0])
            if sink is not None:
                sink[1].extend(box_sink[1])
        return ids

    def _collect(self, el: Any, out: _ParaContent, part: Any) -> None:
        for child in el:
            name, ns = _local(child), _ns(child)
            if not name:
                continue  # comments / processing instructions
            if ns == W:
                if name == "t":
                    out.parts.append(child.text or "")
                elif name == "tab":
                    out.parts.append("\t")
                elif name in ("br", "cr"):
                    out.parts.append("\n")
                elif name == "noBreakHyphen":
                    out.parts.append("-")
                elif name == "softHyphen":
                    out.parts.append("­")
                elif name == "sym":
                    code = _attr(child, "char") or ""
                    try:
                        out.parts.append(chr(int(code, 16)))
                    except ValueError:
                        out.parts.append("�")
                elif name in ("del", "delText", "moveFrom", "fldData", "rPr", "pPr"):
                    continue  # deleted revisions / formatting
                elif name == "instrText":
                    match = _HYPERLINK_FIELD_RE.search(child.text or "")
                    if match:
                        out.links.append((match.group(1), "", False))
                elif name == "txbxContent":
                    out.text_boxes.append(child)
                elif name == "hyperlink":
                    start = len(out.parts)
                    self._collect(child, out, part)
                    anchor = "".join(out.parts[start:]).strip()
                    rid = _attr(child, "id", R)
                    target = None
                    if rid:
                        rel = part.rels.get(rid)
                        if rel is not None and rel.is_external:
                            target = str(rel.target_ref)
                    bookmark = _attr(child, "anchor")
                    if target:
                        out.links.append((target, anchor, False))
                    elif bookmark:
                        out.links.append((f"#{bookmark}", anchor, True))
                elif name == "fldSimple":
                    match = _HYPERLINK_FIELD_RE.search(_attr(child, "instr") or "")
                    start = len(out.parts)
                    self._collect(child, out, part)
                    if match:
                        out.links.append(
                            (match.group(1), "".join(out.parts[start:]).strip(), False)
                        )
                elif name == "object":
                    self._state.unsupported.add("embedded OLE objects (not executed or extracted)")
                elif name in ("footnoteReference", "endnoteReference"):
                    continue
                else:
                    self._collect(child, out, part)
            elif ns == MC and name == "AlternateContent":
                branch = child.find(f"{{{MC}}}Choice")
                if branch is None:
                    branch = child.find(f"{{{MC}}}Fallback")
                if branch is not None:
                    self._collect(branch, out, part)
            elif ns == A and name == "blip":
                self._image(child, anchored=self._has_anchor_ancestor(child))
            elif ns == A and name == "graphicData":
                uri = child.get("uri") or ""
                if "chart" in uri:
                    self._state.unsupported.add("charts (text not extracted)")
                elif "diagram" in uri:
                    self._state.unsupported.add("SmartArt diagrams (text not extracted)")
                self._collect(child, out, part)
            elif ns == V and name == "imagedata":
                self._image(child, anchored=None)
            else:
                self._collect(child, out, part)

    @staticmethod
    def _has_anchor_ancestor(el: Any) -> bool:
        node = el.getparent()
        while node is not None:
            if _ns(node) == WP:
                return _local(node) == "anchor"
            node = node.getparent()
        return False

    def _image(self, el: Any, *, anchored: bool | None) -> None:
        link = el.get(f"{{{R}}}link")
        if link:
            self._state.unsupported.add("linked external images (not fetched)")
        state = self._state
        state.images.append(ImageInfo(image_id=f"d-img{len(state.images)}", anchored=anchored))

    def _paragraph_style(self, p: Any) -> tuple[int | None, str | None, int]:
        """Return (heading level, list marker, list level) for a paragraph."""
        ppr = p.find(_w("pPr"))
        style: _StyleInfo | None = None
        outline: int | None = None
        num_id: str | None = None
        ilvl = 0
        if ppr is not None:
            ps = ppr.find(_w("pStyle"))
            sid = _attr(ps, "val") if ps is not None else None
            style = self._styles.get(sid or "")
            ol = ppr.find(_w("outlineLvl"))
            if ol is not None and (_attr(ol, "val") or "").isdigit():
                outline = int(_attr(ol, "val") or 0)
            num = ppr.find(_w("numPr"))
            if num is not None:
                nid, lvl = num.find(_w("numId")), num.find(_w("ilvl"))
                num_id = _attr(nid, "val") if nid is not None else None
                ilvl = int(_attr(lvl, "val") or 0) if lvl is not None else 0
        if style is None:
            style = self._styles.get("Normal")
        heading: int | None = None
        if style is not None:
            m = _HEADING_RE.match(style.name)
            if m:
                heading = int(m.group(1))
            elif style.name.lower() in self._extra_heading_styles:
                heading = 0
            elif outline is None and style.outline_level is not None and style.outline_level < 9:
                heading = style.outline_level + 1
            if num_id is None and style.num_id is not None:
                num_id, ilvl = style.num_id, style.ilvl
        if heading is None and outline is not None and outline < 9:
            heading = outline + 1
        marker = self._marker(num_id, ilvl) if num_id and num_id != "0" else None
        return heading, marker, ilvl

    def _marker(self, num_id: str, ilvl: int) -> str | None:
        levels = self._numbering.get(num_id)
        if not levels or ilvl not in levels:
            return None
        fmt, text, start = levels[ilvl]
        counters = self._state.list_counters.setdefault(num_id, [0] * 9)
        if counters[ilvl] == 0:
            counters[ilvl] = start
        else:
            counters[ilvl] += 1
        for deeper in range(ilvl + 1, 9):
            counters[deeper] = 0
        if fmt == "bullet":
            return "•"
        if fmt == "none":
            return None

        def repl(m: re.Match[str]) -> str:
            lvl = int(m.group(1)) - 1
            lvl_fmt = levels.get(lvl, (fmt, "", 1))[0]
            value = (
                counters[lvl]
                if 0 <= lvl < 9 and counters[lvl]
                else levels.get(lvl, (fmt, "", 1))[2]
            )
            return _format_number(value, lvl_fmt)

        return re.sub(r"%(\d)", repl, text).strip() or None

    def _table(
        self,
        tbl: Any,
        element: StructuralElement,
        nesting: int,
        parent: TableCellRef | None,
        part: Any,
    ) -> str:
        state = self._state
        if nesting >= self._settings.max_docx_table_nesting:
            raise ResourceLimitExceededError("The DOCX file nests tables too deeply.")
        state.max_nesting = max(state.max_nesting, nesting)
        table_id = f"d-t{state.table_counter}"
        state.table_counter += 1
        grid = tbl.find(_w("tblGrid"))
        grid_cols = len(grid.findall(_w("gridCol"))) if grid is not None else 0

        rows = [r for r in tbl.iter(_w("tr")) if self._owning_table(r) is tbl]
        cells: list[TableCell] = []
        origin: dict[int, int] = {}  # column -> index in cells of the vMerge origin
        max_col = grid_cols
        for r, tr in enumerate(rows):
            col = 0
            tcs = [tc for tc in tr.iter(_w("tc")) if self._owning_row(tc) is tr]
            for tc in tcs:
                tcpr = tc.find(_w("tcPr"))
                span = 1
                vmerge: str | None = None
                if tcpr is not None:
                    gs = tcpr.find(_w("gridSpan"))
                    if gs is not None and (_attr(gs, "val") or "").isdigit():
                        span = max(1, int(_attr(gs, "val") or 1))
                    vm = tcpr.find(_w("vMerge"))
                    if vm is not None:
                        vmerge = _attr(vm, "val") or "continue"
                if vmerge == "continue" and col in origin:
                    prev = cells[origin[col]]
                    cells[origin[col]] = prev.model_copy(update={"row_span": prev.row_span + 1})
                    col += span
                    continue
                ref = TableCellRef(table_id=table_id, row=r, column=col, nesting_level=nesting)
                sink: tuple[list[str], list[str]] = ([], [])
                self._walk(tc, element, ref, nesting, part, sink)
                text = "\n".join(b.text for b in state.blocks if b.block_id in set(sink[0]))
                cells.append(
                    TableCell(
                        row=r,
                        column=col,
                        col_span=span,
                        text=text,
                        block_ids=sink[0],
                        nested_table_ids=sink[1],
                    )
                )
                origin[col] = len(cells) - 1
                col += span
            max_col = max(max_col, col)
        state.tables.append(
            Table(
                table_id=table_id,
                nesting_level=nesting,
                parent_table_id=parent.table_id if parent is not None and nesting > 0 else None,
                row_count=len(rows),
                column_count=max_col,
                cells=cells,
                extraction_method=ExtractionMethod.DOCX_XML,
            )
        )
        return table_id

    @staticmethod
    def _owning_table(tr: Any) -> Any:
        node = tr.getparent()
        while node is not None and _local(node) != "tbl":
            node = node.getparent()
        return node

    @staticmethod
    def _owning_row(tc: Any) -> Any:
        node = tc.getparent()
        while node is not None and _local(node) != "tr":
            node = node.getparent()
        return node

    # ------------------------------------------------------------------ findings

    def _structure_findings(
        self, state: _WalkState, column_counts: list[int]
    ) -> list[LayoutFinding]:
        findings: list[LayoutFinding] = []
        if state.text_box_count:
            ids = [
                b.block_id
                for b in state.blocks
                if b.structural_element is StructuralElement.TEXT_BOX
            ]
            findings.append(
                LayoutFinding(
                    rule_id="LAY-030",
                    category=FindingCategory.TEXT_BOXES,
                    severity=Severity.WARNING,
                    explanation=(
                        f"{state.text_box_count} text box(es) found. Their text was extracted, "
                        "but many ATS parsers skip text boxes."
                    ),
                    evidence=self._evidence(state, ids),
                    block_ids=ids,
                    confidence=1.0,
                    limitations=(
                        "Reading position follows the anchor paragraph, not the visual position."
                    ),
                )
            )
        if any(n > 1 for n in column_counts):
            findings.append(
                LayoutFinding(
                    rule_id="LAY-001",
                    category=FindingCategory.COLUMNS,
                    severity=Severity.INFO,
                    explanation=(
                        "The document uses multi-column sections. Word flows text column by "
                        "column, so the extracted order follows the column order."
                    ),
                    confidence=1.0,
                )
            )
        if state.max_nesting > 0:
            nested = [t.table_id for t in state.tables if t.nesting_level > 0]
            findings.append(
                LayoutFinding(
                    rule_id="LAY-021",
                    category=FindingCategory.TABLES,
                    severity=Severity.WARNING,
                    explanation=(
                        f"{len(nested)} nested table(s) found; nested tables are often "
                        "misread by ATS parsers."
                    ),
                    confidence=1.0,
                )
            )
        return findings

    @staticmethod
    def _evidence(state: _WalkState, ids: list[str]) -> list[Evidence]:
        texts = [b.text for b in state.blocks if b.block_id in set(ids[:3])]
        return [
            Evidence(
                origin=EvidenceOrigin.DOCUMENT_LAYOUT,
                snippet=" ".join(t.split())[:120] or "(empty)",
            )
            for t in texts
        ]
