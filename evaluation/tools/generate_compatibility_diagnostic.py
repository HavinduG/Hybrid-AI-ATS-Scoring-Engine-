"""Generate the Phase 6.1 diagnostic set: pictures, scans, overlaps and unsupported layouts.

Every label states what this file PUT INTO a document and which answer is honest for it. The
labels are written by the author of the engine and the files are synthetic, so this is a
diagnostic set and no independent validation. No label was made by running the engine.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_compatibility_diagnostic.py

Splits: ``development`` was used while working. ``heldout`` has other people, fonts and pictures.
``corrected`` holds the repaired soft-hyphen file; it belongs to an exposed case and is never
part of a held-out number. Labels on top of those of ``generate_compatibility_dataset.py``:

``expect``       rule -> outcomes that are honest for this file
``checks``       unsupported check -> the state that the report has to show
``page_kinds``   kind of every PDF page
``eligible``     root causes that may count for a later score, and no others
``unsupported``  problems that really are in the file although the engine says that it cannot see them
"""

from __future__ import annotations

import io
import json
import random
from dataclasses import replace
from pathlib import Path
from typing import Any

import generate_compatibility_dataset as v1
from generate_compatibility_dataset import (
    Canvas,
    Color,
    Flow,
    Group,
    H,
    Spec,
    Style,
    W,
    add,
    columns_side_by_side,
    concrete,
    critical,
    every,
    flat,
    font,
    next_page,
    one_column,
    pdf,
    risk,
    scan,
    second_layer,
    then,
    without,
    word,
)
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader

OUT = Path(__file__).resolve().parents[1] / "datasets" / "compatibility_v2"
VERSION = "2.0.0"


# ---------------------------------------------------------------------- pictures
def reader(image: Image.Image) -> ImageReader:
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    buffer.seek(0)
    return ImageReader(buffer)


def full(image: Image.Image) -> v1.Draw:
    return lambda c, s: c.drawImage(reader(image), 0, 0, W, H) and None


def placed(image: Image.Image, x: float, y: float, w: float, h: float) -> v1.Draw:
    """``y`` is the distance from the top of the page to the top of the picture."""
    return lambda c, s: c.drawImage(reader(image), x, H - y - h, w, h) and None


def face(name: str, size: int) -> Any:
    return ImageFont.truetype(str(v1.FONTS / f"{name}.ttf"), size)


def bars(seed: int) -> Image.Image:
    r, im = random.Random(seed), Image.new("RGB", (1240, 1754), "white")
    d, f = ImageDraw.Draw(im), face("arial", 24)
    d.text((200, 150), "Visitors by month in thousands", fill=0, font=face("arial", 40))
    for i in range(9):
        d.line((130, 400 + i * 120, 1150, 400 + i * 120), fill=(200, 200, 200), width=2)
        d.text((60, 388 + i * 120), str(80 - i * 10), fill=0, font=f)
    for i, month in enumerate(v1.MONTHS):
        x, h = 160 + i * 82, r.randint(150, 900)
        d.rectangle((x, 1360 - h, x + 50, 1360), fill=(200, 90, 40))
        d.text((x, 1375), month, fill=0, font=f)
    return im


def pie(seed: int) -> Image.Image:
    """A pie and a legend, as on the last page of a portfolio."""
    r, im = random.Random(seed), Image.new("RGB", (1240, 1754), (252, 250, 245))
    d, at = ImageDraw.Draw(im), 0
    for i, part in enumerate((110, 90, 70, 50, 40)):
        colour = tuple(r.randint(40, 200) for _ in range(3))
        d.pieslice((270, 300, 970, 1000), at, at + part, fill=colour, outline="white", width=6)
        d.rectangle((300, 1120 + i * 70, 340, 1160 + i * 70), fill=colour)
        label = ("Museums", "Offices", "Housing", "Schools", "Other")[i]
        d.text(
            (370, 1120 + i * 70),
            f"{label} {part * 100 // 360} %",
            fill=30,
            font=face("verdana", 30),
        )
        at += part
    return im


def line_chart(seed: int) -> Image.Image:
    r, im = random.Random(seed), Image.new("RGB", (1500, 900), "white")
    d = ImageDraw.Draw(im)
    d.line((90, 60, 90, 820, 1450, 820), fill=0, width=4)
    for colour in ((30, 110, 180), (200, 80, 40)):
        y = 600
        points = []
        for i in range(24):
            y = max(100, min(780, y + r.randint(-70, 60)))
            points.append((100 + i * 58, y))
        d.line(points, fill=colour, width=7)
    for i in range(6):
        d.text((90 + i * 250, 835), str(2019 + i), fill=0, font=face("arial", 30))
    return im


def landscape(seed: int) -> Image.Image:
    """Sky, hills and grain, smoothed like a photograph."""
    r = random.Random(seed)
    small = Image.new("RGB", (310, 438))
    d = ImageDraw.Draw(small)
    for y in range(438):
        d.line((0, y, 310, y), fill=(120 + y // 5, 160 + y // 8, 225 - y // 6))
    for layer in range(4):
        ridge = [(x, 200 + layer * 60 + r.randint(-25, 25)) for x in range(0, 341, 20)]
        shade = 90 - layer * 18
        d.polygon([*ridge, (340, 438), (0, 438)], fill=(shade, shade + 40, shade))
    for _ in range(5000):
        x, y, v = r.randrange(310), r.randrange(438), r.randint(-30, 30)
        pixel = small.getpixel((x, y))
        small.putpixel((x, y), tuple(max(0, min(255, p + v)) for p in pixel))
    return small.resize((1240, 1754), Image.Resampling.BICUBIC).filter(ImageFilter.GaussianBlur(1))


def portrait(seed: int) -> Image.Image:
    """Head and shoulders as plain shapes. No real person."""
    r = random.Random(seed)
    im = Image.new("RGB", (900, 1272), (205, 212, 220))
    d = ImageDraw.Draw(im)
    d.ellipse((280, 250, 620, 690), fill=(r.randint(110, 220), 150, 120))
    d.pieslice((120, 720, 780, 1700), 180, 360, fill=(40, 50, 80))
    return im.filter(ImageFilter.GaussianBlur(6))


def halftone(_: int) -> Image.Image:
    im = Image.new("RGB", (1240, 1754), "white")
    d = ImageDraw.Draw(im)
    for x in range(46):
        for y in range(60):
            size = 4 + (x + y) % 5
            d.ellipse(
                (40 + x * 26, 40 + y * 28, 40 + x * 26 + size, 40 + y * 28 + size),
                fill=(70, 70, 160),
            )
    return im


def scanned(
    *parts: str,
    tilt: float = 0,
    grain: float = 0,
    paper: int = 247,
    size: int = 21,
    name: str = "times",
    photo: bool = False,
    lines: int = 99,
) -> v1.Draw:
    """Like paper from a scanner: a little tilted, grey and noisy."""

    def draw(c: Canvas, s: Spec) -> None:
        im = Image.new("L", (1240, 1754), paper)
        d, f, y = ImageDraw.Draw(im), face(name, size), 110
        rows = [x for i in flat(s.parts, *parts) for x in Flow._wrap(i.text, font(name), 10, 440)]
        for row in rows[:lines]:
            d.text((120, y), row, fill=35, font=f)
            y += round(size * 1.6)
        if photo:
            im.paste(portrait(3).convert("L").resize((210, 280)), (950, 100))
        if tilt:
            im = im.rotate(tilt, Image.Resampling.BICUBIC, fillcolor=paper)
        if grain:
            r = random.Random(11)
            small = Image.frombytes(
                "L", (620, 877), bytes(r.randrange(90, 166) for _ in range(620 * 877))
            )
            im = Image.blend(im, small.resize(im.size), grain)
        c.drawImage(reader(im), 0, 0, W, H)

    return draw  # fmt: skip


# ---------------------------------------------------------------------- drawings and text
def drawn_chart(x: float, y: float, w: float, h: float, n: int, labels: bool = True) -> v1.Draw:
    """Bars as vector shapes with native labels."""

    def draw(c: Canvas, s: Spec) -> None:
        r = random.Random(n)
        c.setFont(font(s.style.font), 8)
        for i in range(n):
            at, tall = x + i * w / n, h * r.uniform(0.2, 1)
            c.setFillColor(Color(0.2, 0.4 + 0.4 * (i % 2), 0.6))
            c.rect(at, H - y - h, w / n * 0.7, tall, stroke=0, fill=1)
            if labels:
                c.setFillColor(Color(0, 0, 0))
                c.drawString(at, H - y - h - 10, v1.MONTHS[i % 12])
        c.setFillColor(Color(0, 0, 0))

    return draw


def radar(c: Canvas, s: Spec) -> None:
    """A large drawing without any text."""
    for k in range(1, 16):
        for i in range(24):
            c.setStrokeColor(Color(0.5, 0.5, 0.6))
            c.arc(W / 2 - k * 15, H / 2 - k * 15, W / 2 + k * 15, H / 2 + k * 15, i * 15, 13)


def body(*names: str) -> v1.Draw:
    return lambda c, s: Flow(c, s.style, 56, W - 112).put(flat(s.parts, *names)) and None


def fine_typography(c: Canvas, s: Spec) -> None:
    """Kerned capitals, raised and lowered figures, ligatures, tight lines and a bold overprint."""
    regular, bold = font(s.style.font), font(s.style.bold)
    t = c.beginText(56, H - 700)
    t.setFont(bold, 13)
    t.setCharSpace(-0.6)
    t.textOut("AWARDS, TALKS AND VOLUNTARY WORK")
    t.setCharSpace(0)  # it would stay set for the rest of the page
    c.drawText(t)
    c.setFont(regular, 10)
    for i, line in enumerate(
        (
            "First prize for the office of the future, 1200 m  reused, CO  halved",
            "Talk on daylight, ﬁnished ﬂoors and eﬀective shading",
            "Judge for young planners, every year at the city hall",
        )
    ):
        c.drawString(56, H - 718 - i * 10.5, line)
    c.setFont(regular, 6)
    at = 56 + c.stringWidth("First prize for the office of the future, 1200 m", regular, 10)
    c.drawString(at, H - 714, "2")
    at = 56 + c.stringWidth(
        "First prize for the office of the future, 1200 m  reused, CO", regular, 10
    )
    c.drawString(at, H - 720, "2")
    c.setFont(regular, 10)
    for dx in (0, 0.25):
        c.drawString(56 + dx, H - 760, "Languages of the talks: English and Spanish")


def slanted(c: Canvas, s: Spec) -> None:
    """A pale slanted stamp behind the text."""
    c.saveState()
    c.translate(120, 250)
    c.rotate(50)
    c.setFillColor(Color(0.72, 0.72, 0.72))
    c.setFont(font(s.style.bold), 90)
    c.drawString(0, 0, "PORTFOLIO")
    c.restoreState()


def on_gradient(c: Canvas, s: Spec) -> None:
    """White text on a colour gradient: readable for people, not checkable from colours."""
    c.saveState()
    path = c.beginPath()
    path.rect(0, 40, W, 40)
    c.clipPath(path, stroke=0)
    c.linearGradient(0, 40, W, 40, (Color(0.1, 0.1, 0.4), Color(0.4, 0.1, 0.3)))
    c.restoreState()
    c.setFillColor(Color(1, 1, 1))
    c.setFont(font(s.style.font), 10)
    c.drawString(56, 56, "Available from the second quarter, also for work abroad")


SKILLS = ["Skills and tools", "Planning of large sites", "Cost control", "Public tenders",
          "Work with residents", "Drawing by hand", "Model making", "Site supervision"]  # fmt: skip


def skills_picture() -> Image.Image:
    im = Image.new("RGB", (900, 620), (235, 240, 245))
    d = ImageDraw.Draw(im)
    for i, line in enumerate(SKILLS):
        d.text((60, 40 + i * 70), line, fill=20, font=face("arial", 34))
    return im


def soft(text: str) -> str:
    """A soft hyphen in the middle of every long word, as hyphenation programs store it."""
    return " ".join(f"{w[: len(w) // 2]}­{w[len(w) // 2 :]}" if len(w) > 8 else w for w in text.split())  # fmt: skip


# ---------------------------------------------------------------------- documents
S = Spec
FIRST = ("name", "contact", "summary", "experience")
REST = ("education", "skills")
SHORT = without("certifications", "languages")
OPEN_PICTURE = {"TEXT-002": ["unknown"]}
NO_SCAN = {"TEXT-001": ["pass"], "TEXT-002": ["pass"]}
Extra = dict[str, Any]

# A line that is drawn twice to look bold is stored twice: naming that is neither right nor wrong.
# Split, people and documents; then the additional labels by document name.
SET: tuple[tuple[Group, dict[str, Extra]], ...] = (
    # ================================================================== development
    (Group("development", "pharm", 401, Style(), (
        S("plain", pdf(one_column)),
        S("bar_chart_page", pdf(then(one_column, next_page, full(bars(1)))), same_as=None, features={"pages": 2, "images": 1}),
        S("dots_page", pdf(then(one_column, next_page, full(halftone(0)))), features={"pages": 2, "images": 1}),
        S("scan_second_page", pdf(then(body(*FIRST), next_page, scan(*REST))), edit=SHORT, problems=(concrete("scanned_page"),), features={"pages": 2, "images": 1}),
        S("overlap", pdf(then(one_column, add("Open to part time work in the region", 56, 124, 10))), problems=(risk("overlap"),), consequences=("stored_order", "sections")),
        S("typography", pdf(then(body(*FIRST), fine_typography)), edit=SHORT, consequences=("duplicate_text",)),
    )), {
        "plain": {"page_kinds": ["text"], "expect": NO_SCAN},
        "bar_chart_page": {"page_kinds": ["text", "picture"], "expect": {"TEXT-001": ["pass"], **OPEN_PICTURE}, "checks": {"text_in_pictures": "unknown"}},
        "dots_page": {"page_kinds": ["text", "picture"], "expect": OPEN_PICTURE},
        "scan_second_page": {"page_kinds": ["text", "scan"], "eligible": ["scanned_pages"]},
    }),
    # ================================================================== held-out
    (Group("heldout", "arch", 421, Style("georgia", "georgiab", bullet="-"), (
        S("plain", pdf(one_column)),
        S("chart_in_text", pdf(then(body(*FIRST), drawn_chart(56, 560, 300, 120, 8))), edit=SHORT, controls=("decorative chart",)),
        S("pie_page", pdf(then(one_column, next_page, full(pie(5)))), controls=("chart page",), features={"pages": 2, "images": 1}),
        S("line_chart_page", pdf(then(one_column, next_page, placed(line_chart(8), 50, 120, 495, 300))), controls=("chart page",), features={"pages": 2, "images": 1}),
        S("drawing_page", pdf(then(one_column, next_page, radar)), controls=("vector drawing page",), features={"pages": 2}),
        S("landscape_page", pdf(then(one_column, next_page, full(landscape(4)))), controls=("photo page",), features={"pages": 2, "images": 1}),
        S("portrait_page", pdf(then(full(portrait(9)), next_page, one_column)), controls=("photo page",), features={"pages": 2, "images": 1}),
    )), {
        "plain": {"page_kinds": ["text"], "expect": NO_SCAN, "checks": {"text_in_pictures": "not_applicable", "lost_letters": "not_evaluated"}},
        "chart_in_text": {"page_kinds": ["text"], "expect": {**NO_SCAN, "TEXT-003": ["pass"]}},
        "pie_page": {"page_kinds": ["text", "picture"], "expect": {"TEXT-001": ["pass"], **OPEN_PICTURE, "CON-001": ["pass"]}, "checks": {"text_in_pictures": "unknown"}},
        "line_chart_page": {"page_kinds": ["text", "picture"], "expect": {"TEXT-001": ["pass"], **OPEN_PICTURE}, "checks": {"text_in_pictures": "unknown"}},
        "drawing_page": {"page_kinds": ["text", "drawing"], "expect": {"TEXT-001": ["pass"], "TEXT-003": ["unknown"]}, "checks": {"text_in_pictures": "unknown"}},
        "landscape_page": {"page_kinds": ["text", "picture"], "expect": {"TEXT-001": ["pass"], **OPEN_PICTURE}},
        "portrait_page": {"page_kinds": ["picture", "text"], "expect": {"TEXT-001": ["pass"], **OPEN_PICTURE}},
    }),
    (Group("heldout", "support", 422, Style("trebuc", "trebucbd", dash=" – "), (
        S("scan_tilted", pdf(then(scanned(*FIRST, tilt=1.2, grain=0.12), next_page, scanned(*REST, tilt=-0.8, grain=0.12))), edit=SHORT, problems=(critical("no_readable_text"),), features={"pages": 2, "images": 2}),
        S("scan_with_photo", pdf(scanned(*FIRST, paper=225, name="verdana", size=19, photo=True)), edit=SHORT, problems=(critical("no_readable_text"),), features={"images": 1}),
        S("scan_text_layer", pdf(scan(text_layer=True)), controls=("invisible text layer of a scan",), features={"images": 1}),
        S("text_then_scan", pdf(then(body(*FIRST), next_page, scanned(*REST, tilt=0.5))), edit=SHORT, problems=(concrete("scanned_page"),), features={"pages": 2, "images": 1}),
        S("text_chart_scan", pdf(then(body(*FIRST), next_page, full(bars(6)), next_page, scanned(*REST, name="calibri", size=24))), edit=SHORT, problems=(concrete("scanned_page"),), features={"pages": 3, "images": 2}),
        S("scan_few_lines", pdf(then(one_column, next_page, scanned("certifications", "languages", lines=4, size=30))), problems=(concrete("scanned_page"),), features={"pages": 2, "images": 1}),
    )), {
        "scan_tilted": {"page_kinds": ["scan", "scan"], "eligible": ["scanned_pages"], "expect": {"CON-001": ["unknown"], "STR-001": ["unknown"], "ORD-001": ["unknown"]}},
        "scan_with_photo": {"page_kinds": ["scan"], "eligible": ["scanned_pages"], "expect": {"CON-001": ["unknown"]}},
        "scan_text_layer": {"page_kinds": ["scan_with_text_layer"], "expect": {"TEXT-002": ["pass"], "HID-001": ["pass"]}, "checks": {"ocr_quality": "not_evaluated"}},
        "text_then_scan": {"page_kinds": ["text", "scan"], "eligible": ["scanned_pages"]},
        "text_chart_scan": {"page_kinds": ["text", "picture", "scan"], "eligible": ["scanned_pages"]},
        # The limits say that a scan with very few lines stays unknown. A pass would be wrong.
        "scan_few_lines": {"expect": {"TEXT-002": ["fail", "unknown"]}, "eligible": ["scanned_pages"], "unsupported": ["scanned_page"]},
    }),
    (Group("heldout", "design", 423, Style("segoeui", "segoeuib", caps=False), (
        S("plain", pdf(one_column)),
        S("paragraph_over_text", pdf(then(one_column, add("Please contact my present employer only after a first interview.", 60, 136, 10))), problems=(risk("overlap"),), consequences=("stored_order", "sections")),
        S("half_covered_line", pdf(then(one_column, add("Open to travel and to work at weekends, with own transport", 56, 138.5, 9.5))), problems=(risk("overlap"),), consequences=("stored_order", "sections")),
        S("large_over_small", pdf(then(one_column, add("Freelance", 140, 99, 20))), problems=(risk("overlap"),), consequences=("stored_order", "sections", "contact_missing", "contact_unreadable")),
        S("fine_typography", pdf(then(body(*FIRST), fine_typography)), edit=SHORT, controls=("kerning", "raised figures", "ligatures", "bold overprint", "tight lines"), consequences=("duplicate_text",)),
        S("slanted_stamp", pdf(then(slanted, one_column)), controls=("background stamp",)),
        S("two_layers", pdf(then(one_column, second_layer(2.2))), problems=(concrete("duplicate_text"),), consequences=("overlap", "sections", "dates", "contact_unreadable", "contact_missing", "broken_words", "missing_spaces", "stored_order", "repeated_content", "letter_spacing")),
        S("scan_and_mixed_columns", pdf(then(columns_side_by_side(False, 3.5), next_page, scanned(*REST))), edit=without("certifications"), other=v1.OTHER, problems=(concrete("columns_mixed"), concrete("scanned_page")), consequences=("sections", "dates", "stored_order"), features={"pages": 2, "images": 1, "columns": 2}),
    )), {
        "plain": {"page_kinds": ["text"], "expect": {"LYT-003": ["pass"]}, "checks": {"covered_text": "not_evaluated"}},
        "fine_typography": {"expect": {"LYT-003": ["pass"]}},
        "slanted_stamp": {"expect": {"LYT-003": ["pass"]}},
        "two_layers": {"eligible": ["duplicate_text"]},
        "scan_and_mixed_columns": {"page_kinds": ["text", "scan"], "eligible": ["column_order", "scanned_pages"]},
    }),
    (Group("heldout", "fin", 424, Style("calibri", "calibrib", bullet="-", numeric=True), (
        S("plain", pdf(one_column)),
        S("other_candidate", pdf(one_column), same_as="plain", edit=every("name", lambda _: "Nokuthula Sørensen-Iyer")),
        S("other_employer", pdf(one_column), same_as="plain", edit=every("title", lambda t: t.split(",")[0] + ", Corner Shop Millbrook", "experience")),
        S("soft_hyphens", word(), ".docx", problems=(risk("special_characters"),), edit=every("bullet", soft)),
        S("stored_line_by_line", pdf(columns_side_by_side(True, 3.5)), edit=without("certifications"), other=tuple(reversed(v1.OTHER)), problems=(concrete("columns_mixed"),), consequences=("sections", "dates", "stored_order"), features={"columns": 2}),
        S("lost_letters", pdf(one_column), problems=(concrete("lost_characters"),), edit=every("bullet", lambda t: t.replace("ti", "").replace("fi", "").replace("ff", ""))),
        S("text_on_gradient", pdf(then(body(*FIRST, "education"), on_gradient)), edit=SHORT, controls=("white text on a gradient",)),
        S("skills_as_picture", pdf(then(body(*FIRST), placed(skills_picture(), 56, 520, 420, 290))), edit=SHORT, features={"images": 1}),
    )), {
        "plain": {"page_kinds": ["text"], "expect": NO_SCAN},
        "soft_hyphens": {"checks": {"word_page_geometry": "not_evaluated", "columns_stored_as_lines": "not_applicable"}, "expect": {"LYT-003": ["not_evaluated"]}},
        "stored_line_by_line": {"eligible": ["column_order"], "unsupported": ["columns_mixed"], "checks": {"columns_stored_as_lines": "not_evaluated"}},
        "lost_letters": {"eligible": ["unmapped_text"], "unsupported": ["lost_characters"], "checks": {"lost_letters": "not_evaluated"}},
        "text_on_gradient": {"expect": {"HID-001": ["unknown"], "HID-004": ["unknown"]}, "checks": {"complex_contrast": "unknown"}},
        "skills_as_picture": {"page_kinds": ["text_and_picture"], "expect": {"GRA-001": ["unknown"], "TEXT-002": ["pass"]}, "checks": {"text_in_pictures": "unknown"}},
    }),
    # ================================================================== corrected v1 file
    (Group("corrected", "support", 324, Style("cambria", "cambriab"), (
        S("soft_hyphens", word(), ".docx", problems=(risk("special_characters"),), edit=every("bullet", soft)),
    )), {}),
)  # fmt: skip


def main() -> None:
    if OUT.exists():
        raise SystemExit(f"{OUT} exists. Released data is never overwritten.")
    labels: dict[str, list[dict[str, Any]]] = {}
    for group, extras in SET:
        assert extras.keys() <= {d.name for d in group.documents}
        (OUT / group.split).mkdir(parents=True, exist_ok=True)
        for spec in group.documents:
            data, label = v1.make(group, replace(spec))
            if group.split == "corrected":
                label["doc_id"] += "-corrected-1"
                label["file"] = f"corrected/{label['doc_id']}{spec.suffix}"
                label["corrects"] = "compatibility_v1/test/support-soft-hyphens.docx"
            extra = {
                "expect": {},
                "checks": {},
                "page_kinds": None,
                "eligible": [],
                "unsupported": [],
            }
            label |= extra | extras.get(spec.name, {})
            label |= {"author": "agent", "human_reviewed": False}
            (OUT / label["file"]).write_bytes(data)
            labels.setdefault(group.split, []).append(label)
    for split, documents in labels.items():
        text = json.dumps(
            {"version": VERSION, "documents": documents}, indent=1, ensure_ascii=False
        )
        (OUT / split / "labels.json").write_text(text + "\n", encoding="utf-8")
        print(split, len(documents))


if __name__ == "__main__":
    main()
