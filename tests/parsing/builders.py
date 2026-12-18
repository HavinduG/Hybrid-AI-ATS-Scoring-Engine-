"""Small synthetic PDF/DOCX builders for parser tests (all content fictional)."""

from __future__ import annotations

import io
from collections.abc import Callable
from pathlib import Path
from typing import Any

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

W, H = A4
FONT_DIR = Path(r"C:\Windows\Fonts")


def pdf_bytes(*pages: Callable[[Any], None]) -> bytes:
    """Each callable draws one page on a reportlab canvas (origin bottom-left)."""
    buf = io.BytesIO()
    c = rl_canvas.Canvas(buf, pagesize=A4, invariant=1)
    for draw in pages:
        draw(c)
        c.showPage()
    c.save()
    return buf.getvalue()


def text_at(
    c: Any, x: float, y_from_top: float, text: str, size: float = 10, font: str = "Helvetica"
) -> None:
    c.setFont(font, size)
    c.drawString(x, H - y_from_top, text)


def right_at(
    c: Any, x: float, y_from_top: float, text: str, size: float = 10, font: str = "Helvetica"
) -> None:
    c.setFont(font, size)
    c.drawRightString(x, H - y_from_top, text)


def lines_at(
    c: Any, x: float, y_from_top: float, lines: list[str], size: float = 10, leading: float = 13
) -> float:
    for i, line in enumerate(lines):
        text_at(c, x, y_from_top + i * leading, line, size)
    return y_from_top + len(lines) * leading


def unicode_font() -> str | None:
    """Register Arial for non-Latin-1 text; None when the font is unavailable."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    path = FONT_DIR / "arial.ttf"
    if not path.exists():
        return None
    if "ArialTest" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("ArialTest", str(path)))
    return "ArialTest"


def docx_bytes(build: Callable[[Any], None]) -> bytes:
    import docx

    d = docx.Document()
    build(d)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def append_xml(paragraph: Any, xml: str) -> None:
    from docx.oxml import parse_xml

    paragraph._p.append(parse_xml(xml))


NS = (
    'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
    'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:wps="http://schemas.microsoft.com/office/word/2010/wordprocessingShape" '
    'xmlns:v="urn:schemas-microsoft-com:vml"'
)


def text_box_run(lines: list[str], *, with_fallback: bool = True) -> str:
    paras = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in lines)
    fallback = (
        f"<mc:Fallback><w:pict><v:shape><v:textbox><w:txbxContent>{paras}</w:txbxContent>"
        "</v:textbox></v:shape></w:pict></mc:Fallback>"
        if with_fallback
        else ""
    )
    return (
        f'<w:r {NS}><mc:AlternateContent><mc:Choice Requires="wps"><w:drawing><wp:anchor>'
        '<wp:docPr id="7" name="Text Box 7"/><a:graphic><a:graphicData '
        'uri="http://schemas.microsoft.com/office/word/2010/wordprocessingShape"><wps:wsp>'
        f"<wps:txbx><w:txbxContent>{paras}</w:txbxContent></wps:txbx></wps:wsp></a:graphicData>"
        f"</a:graphic></wp:anchor></w:drawing></mc:Choice>{fallback}</mc:AlternateContent></w:r>"
    )
