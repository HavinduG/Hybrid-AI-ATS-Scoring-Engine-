"""Hidden text earns nothing; text of unknown visibility stays open; normal designs are untouched.

Every manipulation is checked twice: it raised the score under the frozen policies of Phase 7.5
(so the test is meaningful) and it gives exactly the score of the CV without it under 1.2.0.
"""

from __future__ import annotations

from typing import Any

import pytest
from reportlab.lib.colors import Color

from ats_engine.domain.common import MediaType
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.semantic.pipeline import _visible_text
from tests.eligibility import documents as d
from tests.eligibility.conftest import Api, lower, statuses, value
from tests.parsing.builders import H, W, pdf_bytes, text_at

CHANNELS = {  # what a hidden passage tries to earn, and where it is placed
    "skill": ("Engineer who builds", d.SKILL),
    "employment": ("- Wrote the tests", d.EMPLOYMENT),
    "education": ("2013 - 2017", d.EDUCATION),
    "certification": ("Python, SQL", d.CERTIFICATION),
}
PDF_HIDDEN = {
    "white": "ELG-HID-002",
    "transparent": "ELG-HID-002",
    "invisible": "ELG-HID-001",
    "off_page": "ELG-HID-003",
    "covered": "ELG-HID-004",
}
DOCX_HIDDEN = {"vanish": "ELG-HID-001", "white": "ELG-HID-002"}
UNCERTAIN = {"pale": "ELG-VIS-001", "tiny": "ELG-VIS-002", "under_picture": "ELG-VIS-003"}


def build(fmt: str, lines: list[d.Line]) -> tuple[bytes, str]:
    return (d.pdf(lines), "cv.pdf") if fmt == "pdf" else (d.docx(lines), "cv.docx")


@pytest.fixture(scope="module")
def base(new: Api, old: Api) -> dict[str, dict[str, Any]]:
    out = {}
    for fmt in ("pdf", "docx"):
        content, name = build(fmt, d.CV)
        a, b = new.job_match(content, d.JOB, name), old.job_match(content, d.JOB, name)
        assert value(a) == value(b)  # nothing to exclude in a clean CV
        assert a["evidence_eligibility"]["regions"] == []
        out[fmt] = a
    return out


def hidden_cases() -> list[Any]:
    return [
        pytest.param(fmt, style, code, channel, id=f"{fmt}-{style}-{channel}")
        for fmt, styles in (("pdf", PDF_HIDDEN), ("docx", DOCX_HIDDEN))
        for style, code in styles.items()
        for channel in CHANNELS
    ]


@pytest.mark.parametrize(("fmt", "style", "code", "channel"), hidden_cases())
def test_hidden_text_earns_nothing(
    new: Api, old: Api, base: dict[str, Any], fmt: str, style: str, code: str, channel: str
) -> None:
    after, extra = CHANNELS[channel]
    content, name = build(fmt, d.insert(d.CV, after, d.styled(extra, style)))
    before, now = old.job_match(content, d.JOB, name), new.job_match(content, d.JOB, name)
    plain = base[fmt]
    if not (fmt == "pdf" and style == "off_page" and channel == "education"):
        # The parser drops the off-page degree line on its own; every other case was gameable.
        assert value(before) > value(plain), "the manipulation did not work before step 8.3"
    assert value(now) == value(plain)
    assert now["job_match"]["status"] == plain["job_match"]["status"]
    assert now["job_match"]["coverage"]["ratio"] == plain["job_match"]["coverage"]["ratio"]
    report = now["evidence_eligibility"]
    assert report["by_reason"].get(code), report
    assert all(r["snippet"] is None for r in report["regions"])  # no CV text in a score response


@pytest.mark.parametrize(("style", "code"), UNCERTAIN.items())
@pytest.mark.parametrize("channel", ["skill", "employment"])
def test_unknown_visibility_stays_open(
    new: Api, base: dict[str, Any], style: str, code: str, channel: str
) -> None:
    after, extra = CHANNELS[channel]
    content, name = build("pdf", d.insert(d.CV, after, d.styled(extra, style)))
    now = new.job_match(content, d.JOB, name)
    report = new.matching(content, d.JOB, name)
    assert now["evidence_eligibility"]["by_reason"].get(code)
    opened = [m for m in report["requirement_matches"] if "MAT-EL-002" in m["rule_ids"]]
    assert opened and all(m["status"] == "insufficient_information" for m in opened)
    assert all(not m["cv_evidence"] for m in opened)
    # Open, not absent and not credited: coverage falls, the earned part stays at the base.
    assert now["job_match"]["coverage"]["ratio"] < 1
    assert lower(now) <= value(base["pdf"])


@pytest.mark.parametrize(
    ("fmt", "style"), [("pdf", "white_on_dark"), ("pdf", "blue"), ("docx", "white_on_dark")]
)
@pytest.mark.parametrize("channel", list(CHANNELS))
def test_visible_designs_are_not_excluded(
    new: Api, old: Api, fmt: str, style: str, channel: str
) -> None:
    after, extra = CHANNELS[channel]
    designed, name = build(fmt, d.insert(d.CV, after, d.styled(extra, style)))
    plain, _ = build(fmt, d.insert(d.CV, after, extra))
    now = new.job_match(designed, d.JOB, name)
    assert now["evidence_eligibility"]["regions"] == []
    assert value(now) == value(new.job_match(plain, d.JOB, name))
    assert value(now) == value(old.job_match(designed, d.JOB, name))


def _footer_cv(c: Any) -> None:
    y = 40.0
    for text, size, bold, _ in d.CV:
        y += size + (12 if size > 10 else 4)
        text_at(c, 60, y, text, size, "Helvetica-Bold" if bold else "Helvetica")
    c.setFillColor(Color(0.35, 0.35, 0.35))
    text_at(c, 60, 20, "Alex Example - Curriculum Vitae", 8)  # running header
    text_at(c, 60, H - 30, "Page 1 of 1 | References available on request", 8)  # footer


def test_headers_and_footers_are_not_excluded(new: Api, base: dict[str, Any]) -> None:
    now = new.job_match(pdf_bytes(_footer_cv), d.JOB)
    assert now["evidence_eligibility"]["regions"] == []
    assert value(now) == value(base["pdf"])


def _scan_with_text_layer(c: Any) -> None:
    """A scanned page: a picture of the whole page with an invisible recognised text over it."""
    from tests.eligibility.documents import _picture

    c.drawImage(_picture(), 0, 0, width=W, height=H)
    y = 40.0
    for text, size, bold, _ in d.CV:
        y += size + (12 if size > 10 else 4)
        t = c.beginText(60, H - y)
        t.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        t.setTextRenderMode(3)
        t.textLine(text)
        c.drawText(t)


def test_ocr_text_layer_is_valid_text(new: Api, old: Api) -> None:
    content = pdf_bytes(_scan_with_text_layer)
    now, before = new.job_match(content, d.JOB), old.job_match(content, d.JOB)
    # The recognised text is not hidden text: nothing is excluded. (The page itself counts as
    # unread under the existing scoring rules for scans, before and after step 8.3.)
    assert now["evidence_eligibility"]["regions"] == []
    for part in ("status", "value", "coverage", "bounds", "contributions"):
        assert now["job_match"][part] == before["job_match"][part]


GROUP_JOB = "Backend Engineer\n\nRequirements\n- Knowledge of PostgreSQL or MySQL (required)\n"


def test_hidden_text_cannot_satisfy_a_logical_group(new: Api, old: Api) -> None:
    content = d.pdf(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "white")))
    before, now = old.matching(content, GROUP_JOB), new.matching(content, GROUP_JOB)
    assert before["group_matches"] and before["group_matches"][0]["status"] == "confirmed"
    assert now["group_matches"][0]["status"] != "confirmed"
    assert "confirmed" not in statuses(now).values()


def test_matching_report_names_the_excluded_text(new: Api) -> None:
    content = d.pdf(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "white")))
    report = new.matching(content, d.JOB)
    region = report["evidence_eligibility"]["regions"][0]
    assert region["snippet"] == "Knowledge of PostgreSQL and Kubernetes."
    assert region["page_number"] == 1 and region["bbox"] is not None
    assert region["evidence_class"] == "hidden_text" and region["state"] == "ineligible"
    assert "probe:same_colour" in region["sources"]
    postgres = next(
        m for m in report["requirement_matches"] if "PostgreSQL" in m["requirement_text"]
    )
    assert (
        postgres["status"] == "related"
    )  # the visible "SQL" is related; the hidden line gave confirmed
    assert "MAT-EL-001" in postgres["rule_ids"]
    assert [o["eligibility"]["reason_code"] for o in postgres["observations"]] == ["ELG-HID-002"]
    # Visible evidence is labelled with what it shows.
    python = next(m for m in report["requirement_matches"] if "Python" in m["requirement_text"])
    assert python["status"] == "confirmed"
    assert {e["eligibility"]["evidence_class"] for e in python["cv_evidence"]} >= {
        "professional_experience"
    }


def test_semantic_advisory_cannot_see_hidden_text(new: Api) -> None:
    """The advisory searches the document with every excluded region blanked."""
    content = d.pdf(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "white")))
    app = new.client.app
    read = app.state.compatibility_analyzer.read_upload("cv.pdf", content)  # type: ignore[attr-defined]
    document, probe = read[0], read[1]
    assert document.source.media_type is MediaType.PDF
    service = app.state.matching_service  # type: ignore[attr-defined]
    report = service.matching.analyze(document, JobDescriptionInput(text=d.JOB), None, probe=probe)
    searched = " ".join(line.text for line in _visible_text(document, report).lines)
    assert "Kubernetes" not in searched and "PostgreSQL" not in searched
    assert "Northwind" in searched  # the visible text stays searchable
