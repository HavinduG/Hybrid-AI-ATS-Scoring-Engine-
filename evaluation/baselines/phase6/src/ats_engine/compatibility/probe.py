"""File properties that the document parser does not report.

Runs in the parser's isolated worker, on the same file, right after parsing. It extracts no
text for the profile: it counts and locates. PDF: text render mode, fill colour against the
background, drawn paths, permissions. DOCX: text in parts that the parser does not read,
hidden or tiny runs, picture sizes. Nothing is executed or fetched.
"""

from __future__ import annotations

import ctypes
import re
import time
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final

from pydantic import Field

from ats_engine.core.config import Settings
from ats_engine.domain.common import DomainModel, MediaType
from ats_engine.domain.document import BoundingBox, DocumentSource
from ats_engine.parsing.docx_parser import A, V, W
from ats_engine.parsing.service import DocumentParsingService

MC: Final = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WP: Final = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_COPY_PERMISSION: Final = 1 << 4  # PDF 32000-1, table 22, bit 5
_MAX_OBJECTS: Final = 20_000  # per page
_MAX_AREAS: Final = 1_000  # filled shapes and pictures that can be a background
_MAX_ITEMS: Final = 200  # located observations per kind
RGB = tuple[int, int, int]


class TextItem(DomainModel):
    """One piece of text that looks unusual. ``text`` stays inside the engine."""

    kind: str  # "invisible", "same_colour", "low_contrast", "tiny"
    text: str
    page_number: int | None = None
    bbox: BoundingBox | None = None
    contrast: float | None = None


class FileProbe(DomainModel):
    available: bool = True
    encrypted: bool = False
    copy_allowed: bool = True
    path_counts: dict[int, int] = Field(default_factory=dict)  # page -> drawn paths
    nested_text_pages: list[int] = Field(default_factory=list)  # colour was not checked there
    items: list[TextItem] = Field(default_factory=list)
    item_totals: dict[str, int] = Field(default_factory=dict)  # kind -> characters
    unread_parts: dict[str, int] = Field(default_factory=dict)  # DOCX part kind -> characters
    largest_image_ratio: float | None = None  # DOCX: share of the page area


def _luminance(rgb: RGB) -> float:
    def channel(value: int) -> float:
        c = value / 255
        return c / 12.92 if c <= 0.04045 else float(((c + 0.055) / 1.055) ** 2.4)

    r, g, b = (channel(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: RGB, b: RGB) -> float:
    """WCAG 2 contrast ratio, 1 (same) to 21."""
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def probe(path: Path, media_type: MediaType, low_contrast: float, tiny: float) -> FileProbe:
    """Never fails: without a result the rules that need it are not evaluated."""
    try:
        if media_type is MediaType.PDF:
            return _pdf(path, low_contrast)
        return _docx(path, low_contrast, tiny)
    except Exception:  # an odd but parsed file must not lose its whole report
        return FileProbe(available=False)


def parse_and_probe(
    path: str, source_json: str, settings_json: str, low_contrast: float, tiny: float
) -> tuple[str, str, float]:
    """Runs in the isolated process: the normal parse, then the probe of the same file.

    It is here and not beside the analyzer, so that the worker does not load the extraction.
    """
    settings = Settings.model_validate_json(settings_json)
    source = DocumentSource.model_validate_json(source_json)
    deadline = time.perf_counter() + settings.parse_timeout_seconds
    document = DocumentParsingService(settings).parse(
        Path(path), source, isolation="subprocess", deadline=deadline
    )
    start = time.perf_counter()
    found = probe(Path(path), source.media_type, low_contrast, tiny)
    took = (time.perf_counter() - start) * 1000
    return document.model_dump_json(), found.model_dump_json(), took


class _Items:
    def __init__(self) -> None:
        self.found: list[TextItem] = []
        self.totals: dict[str, int] = {}

    def add(self, item: TextItem) -> None:
        size = len("".join(item.text.split()))
        self.totals[item.kind] = self.totals.get(item.kind, 0) + size
        if len(self.found) < _MAX_ITEMS:
            self.found.append(item)


# ---------------------------------------------------------------------- PDF
def _fill(raw: Any, obj: Any) -> tuple[RGB, int] | None:
    parts = [ctypes.c_uint() for _ in range(4)]
    if not raw.FPDFPageObj_GetFillColor(obj.raw, *parts):
        return None
    r, g, b, alpha = (int(p.value) for p in parts)
    return (r, g, b), alpha


def _path_is_filled(raw: Any, obj: Any) -> bool:
    mode, stroke = ctypes.c_int(), ctypes.c_int()
    return bool(raw.FPDFPath_GetDrawMode(obj.raw, mode, stroke)) and mode.value != 0


def _text(raw: Any, obj: Any, textpage: Any) -> str:
    size = raw.FPDFTextObj_GetText(obj.raw, textpage.raw, None, 0)
    buffer = ctypes.create_string_buffer(max(size, 2))
    raw.FPDFTextObj_GetText(
        obj.raw, textpage.raw, ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ushort)), size
    )
    return buffer.raw[: max(0, size - 2)].decode("utf-16-le", errors="replace")


def _pdf(path: Path, low_contrast: float) -> FileProbe:
    import pypdfium2  # type: ignore[import-untyped]
    from pypdfium2 import raw

    # Their colour at one point is not known without rendering.
    unclear = (raw.FPDF_PAGEOBJ_IMAGE, raw.FPDF_PAGEOBJ_SHADING, raw.FPDF_PAGEOBJ_FORM)
    items, paths, nested = _Items(), {}, []
    document = pypdfium2.PdfDocument(path)
    try:
        encrypted = raw.FPDF_GetSecurityHandlerRevision(document.raw) >= 0
        permissions = raw.FPDF_GetDocPermissions(document.raw)
        for number, page in enumerate(document, start=1):
            x_min, _, _, top = page.get_cropbox()
            textpage = page.get_textpage()
            areas: list[tuple[tuple[float, ...], RGB | None]] = []  # None: a picture
            count = 0
            for i, obj in enumerate(page.get_objects(max_depth=4)):
                if i >= _MAX_OBJECTS:
                    break
                if obj.type == raw.FPDF_PAGEOBJ_PATH:
                    count += 1
                    fill = _fill(raw, obj)
                    if obj.level == 0 and fill and fill[1] > 127 and _path_is_filled(raw, obj):
                        areas.append((obj.get_bounds(), fill[0]))
                elif obj.type in unclear:
                    if obj.level == 0:
                        areas.append((obj.get_bounds(), None))
                elif obj.type == raw.FPDF_PAGEOBJ_TEXT:
                    text = _text(raw, obj, textpage)
                    if not text.strip():
                        continue
                    # Positions inside a form are relative to the form.
                    if obj.level > 0 or len(areas) > _MAX_AREAS:
                        if number not in nested:
                            nested.append(number)
                        continue
                    left, bottom, right, upper = obj.get_bounds()
                    box = BoundingBox(
                        x0=left - x_min, x1=right - x_min, top=top - upper, bottom=top - bottom
                    )
                    mode = raw.FPDFTextObj_GetTextRenderMode(obj.raw)
                    if mode == raw.FPDF_TEXTRENDERMODE_INVISIBLE:
                        items.add(
                            TextItem(kind="invisible", text=text, page_number=number, bbox=box)
                        )
                        continue
                    colour = _fill(raw, obj)
                    if colour is None or mode != raw.FPDF_TEXTRENDERMODE_FILL:
                        continue
                    x, y = (left + right) / 2, (bottom + upper) / 2
                    under = [c for (a, b, c2, d), c in areas if a <= x <= c2 and b <= y <= d]
                    background = under[-1] if under else (255, 255, 255)
                    if background is None:
                        continue  # on a picture: only rendering could tell
                    ratio = contrast(colour[0], background)
                    kind = "same_colour" if ratio < 1.05 or colour[1] == 0 else "low_contrast"
                    if ratio < low_contrast or colour[1] == 0:
                        items.add(
                            TextItem(
                                kind=kind,
                                text=text,
                                page_number=number,
                                bbox=box,
                                contrast=round(ratio, 2),
                            )
                        )
            paths[number] = count
            textpage.close()
            page.close()
    finally:
        document.close()
    return FileProbe(
        encrypted=encrypted,
        copy_allowed=not encrypted or bool(permissions & _COPY_PERMISSION),
        path_counts=paths,
        nested_text_pages=nested,
        items=items.found,
        item_totals=items.totals,
    )


# ---------------------------------------------------------------------- DOCX
_PARTS: Final = (
    (re.compile(r"^word/(?:footnotes|endnotes)\.xml$"), "footnotes or endnotes", W),
    (re.compile(r"^word/diagrams/data\d*\.xml$"), "SmartArt diagrams", A),
    (re.compile(r"^word/charts/chart\d*\.xml$"), "charts", A),
)
_BODY_RE: Final = re.compile(r"^word/(?:document|header\d*|footer\d*)\.xml$")
_OFF: Final = {"0", "false", "off", "none"}


def _root(archive: zipfile.ZipFile, name: str) -> Any:
    from lxml import etree  # type: ignore[import-untyped]

    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False)
    return etree.fromstring(archive.read(name), parser)


def _text_of(root: Any, namespace: str) -> Iterator[str]:
    for el in root.iter(f"{{{namespace}}}t"):
        if el.text:
            yield el.text


def _value(properties: Any, tag: str, attribute: str = "val") -> str | None:
    """The attribute of a run property; "" when the property is there without one."""
    el = properties.find(f"{{{W}}}{tag}") if properties is not None else None
    return None if el is None else str(el.get(f"{{{W}}}{attribute}") or "")


def _rgb(value: str | None) -> RGB | None:
    if not value or not re.fullmatch(r"[0-9A-Fa-f]{6}", value):
        return None
    return int(value[:2], 16), int(value[2:4], 16), int(value[4:], 16)


def _background(run: Any) -> RGB | None:
    """Shading of the run, its paragraph or its table cell. White when there is none."""
    node = run
    while node is not None:
        for properties in ("rPr", "pPr", "tcPr"):
            found = node.find(f"{{{W}}}{properties}")
            fill = _value(found, "shd", "fill")
            if fill and fill != "auto":
                return _rgb(fill)
        if node.tag == f"{{{W}}}txbxContent":
            return None  # the fill of a shape is not read
        if node.tag == f"{{{W}}}tbl" and _value(node.find(f"{{{W}}}tblPr"), "tblStyle"):
            return None  # a table style can colour its cells
        node = node.getparent()
    return 255, 255, 255


def _docx(path: Path, low_contrast: float, tiny: float) -> FileProbe:
    items = _Items()
    unread: dict[str, int] = {}
    largest = 0.0
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        styles = {}
        if "word/styles.xml" in names:
            for style in _root(archive, "word/styles.xml").iter(f"{{{W}}}style"):
                styles[style.get(f"{{{W}}}styleId")] = style.find(f"{{{W}}}rPr")
        for name in names:
            for pattern, kind, namespace in _PARTS:
                if pattern.match(name):
                    size = sum(len(t.strip()) for t in _text_of(_root(archive, name), namespace))
                    if size:
                        unread[kind] = unread.get(kind, 0) + size
            if not _BODY_RE.match(name):
                continue
            root = _root(archive, name)
            for copy in list(root.iter(f"{{{MC}}}Fallback")):  # the same content for old programs
                copy.getparent().remove(copy)
            art = sum(len(el.get("string") or "") for el in root.iter(f"{{{V}}}textpath"))
            if art:
                unread["WordArt"] = unread.get("WordArt", 0) + art
            page = _page_area(root) if name == "word/document.xml" else None
            if page:
                for extent in root.iter(f"{{{WP}}}extent"):
                    holder = extent.getparent()
                    if next(holder.iter(f"{{{A}}}blip"), None) is not None:
                        area = int(extent.get("cx", 0)) * int(extent.get("cy", 0))
                        largest = max(largest, min(1.0, area / page))
            for run in root.iter(f"{{{W}}}r"):
                _run(run, styles, items, low_contrast, tiny)
    return FileProbe(
        items=items.found,
        item_totals=items.totals,
        unread_parts=unread,
        largest_image_ratio=round(largest, 4),
    )


def _page_area(root: Any) -> int | None:
    size = next(root.iter(f"{{{W}}}pgSz"), None)
    if size is None:
        return None
    emu_per_twip = 635
    width, height = size.get(f"{{{W}}}w"), size.get(f"{{{W}}}h")
    return int(width) * int(height) * emu_per_twip**2 if width and height else None


def _run(run: Any, styles: dict[Any, Any], items: _Items, low: float, tiny: float) -> None:
    text = "".join(el.text or "" for el in run.findall(f"{{{W}}}t"))
    if not text.strip():
        return
    own = run.find(f"{{{W}}}rPr")
    paragraph = run.getparent()
    while paragraph is not None and paragraph.tag != f"{{{W}}}p":
        paragraph = paragraph.getparent()
    paragraph_style = _value(
        paragraph.find(f"{{{W}}}pPr") if paragraph is not None else None, "pStyle"
    )
    levels = [own, styles.get(_value(own, "rStyle")), styles.get(paragraph_style)]

    def setting(tag: str) -> str | None:
        return next((v for p in levels if (v := _value(p, tag)) is not None), None)

    vanish = setting("vanish")
    if vanish is not None and vanish not in _OFF:
        items.add(TextItem(kind="invisible", text=text))
        return
    colour, background = _rgb(setting("color")), _background(run)
    if colour and background:
        ratio = contrast(colour, background)
        if ratio < low:
            kind = "same_colour" if ratio < 1.05 else "low_contrast"
            items.add(TextItem(kind=kind, text=text, contrast=round(ratio, 2)))
    size = setting("sz")  # half points
    if size and size.isdigit() and int(size) / 2 < tiny:
        items.add(TextItem(kind="tiny", text=text))
