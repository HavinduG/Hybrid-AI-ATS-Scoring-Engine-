"""Eligibility across the endpoints, single pass, advisory isolation, and fairness (step 8.3)."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from tests.eligibility import documents as d
from tests.eligibility.conftest import NEW, Api, settings_for, value
from tests.semantic.test_pipeline import FakeModel

HIDDEN = d.pdf(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "white")))
SCORE_PARTS = ("status", "value", "coverage", "bounds", "contributions", "mandatory", "warnings")


def test_endpoints_agree(new: Api) -> None:
    job = new.post("scoring/job-match", HIDDEN, d.JOB)
    both = new.post("scoring/analyze", HIDDEN, d.JOB)
    alone = new.post("scoring/compatibility", HIDDEN, None)
    matching = new.matching(HIDDEN, d.JOB)
    for part in SCORE_PARTS:
        assert both["job_match"][part] == job["job_match"][part]
        assert both["compatibility"][part] == alone["compatibility"][part]
    assert both["evidence_eligibility"] == job["evidence_eligibility"]
    # The matching report holds the same regions, with the excluded text for the reviewer.
    shown = matching["evidence_eligibility"]
    assert [(r["region_id"], r["reason_code"]) for r in shown["regions"]] == [
        (r["region_id"], r["reason_code"]) for r in job["evidence_eligibility"]["regions"]
    ]
    assert all(r["snippet"] for r in shown["regions"])
    assert all(r["snippet"] is None for r in job["evidence_eligibility"]["regions"])
    assert alone.get("evidence_eligibility") is None  # no job, nothing to match


def test_existing_fields_are_kept(new: Api, old: Api) -> None:
    now, before = new.job_match(HIDDEN, d.JOB), old.job_match(HIDDEN, d.JOB)
    assert set(before) <= set(now)
    assert set(before["job_match"]) == set(now["job_match"])
    assert before.get("evidence_eligibility") is None  # 1.1.0 has no eligibility policy


def test_one_parse_and_one_extraction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app = create_app(settings_for(tmp_path, **NEW))
    calls = {"parse": 0, "extract_cv": 0, "extract_job": 0}
    analyzer, extraction = app.state.compatibility_analyzer, app.state.extraction_service

    def counted(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            calls[name] += 1
            return function(*args, **kwargs)

        return wrapper

    monkeypatch.setattr(analyzer.parser, "parse", counted("parse", analyzer.parser.parse))
    monkeypatch.setattr(extraction, "extract_cv", counted("extract_cv", extraction.extract_cv))
    monkeypatch.setattr(extraction, "extract_job", counted("extract_job", extraction.extract_job))
    with TestClient(app) as client:
        for path in ("scoring/analyze", "scoring/job-match", "matching/analyze"):
            calls.update(parse=0, extract_cv=0, extract_job=0)
            Api(client).post(path, HIDDEN, d.JOB)
            assert calls == {"parse": 1, "extract_cv": 1, "extract_job": 1}, path


def test_advisory_changes_no_score_and_no_eligibility(tmp_path: Path) -> None:
    app = create_app(settings_for(tmp_path, semantic_matching_enabled=True, **NEW))
    app.state.matching_service.model = FakeModel()
    with TestClient(app) as client:
        api = Api(client)
        off = api.post("scoring/analyze", HIDDEN, d.JOB)
        on = api.post("scoring/analyze", HIDDEN, d.JOB, semantic="advisory")
    assert on["semantic"]["status"] != "unavailable"
    for part in SCORE_PARTS:
        assert on["job_match"][part] == off["job_match"][part]
    assert on["evidence_eligibility"] == off["evidence_eligibility"]


def test_missing_model_does_not_block_scoring(tmp_path: Path) -> None:
    settings = settings_for(
        tmp_path, semantic_matching_enabled=True, model_cache_dir=tmp_path / "none", **NEW
    )
    with TestClient(create_app(settings)) as client:
        body = Api(client).post("scoring/job-match", HIDDEN, d.JOB, semantic="advisory")
    assert body["semantic"]["status"] == "unavailable"
    assert body["evidence_eligibility"]["by_reason"] == {"ELG-HID-002": 1}


def test_results_are_deterministic(new: Api) -> None:
    first = new.post("scoring/analyze", HIDDEN, d.JOB)
    for _ in range(3):
        again = new.post("scoring/analyze", HIDDEN, d.JOB)
        assert again["job_match"] == first["job_match"]
        assert again["evidence_eligibility"] == first["evidence_eligibility"]


# ------------------------------------------------------------------------------ fairness
NAMES = ["Alex Example", "Priya Raman", "Oluwaseun Adeyemi", "Zhang Wei", "Maria Garcia Lopez"]


@pytest.mark.parametrize("name", NAMES)
def test_names_change_nothing(new: Api, name: str) -> None:
    cv = [(name, *line[1:]) if i == 0 else line for i, line in enumerate(d.CV)]
    plain = new.job_match(d.pdf(d.CV), d.JOB)
    now = new.job_match(d.pdf(cv), d.JOB)
    assert value(now) == value(plain)
    assert now["evidence_eligibility"]["regions"] == []


GRADUATE = [
    ("Sam Example", 18, True, "normal"),
    ("Education", 13, True, "normal"),
    ("BSc Computer Science, University of Examplia", 10, True, "normal"),
    ("2022 - 2025", 10, False, "normal"),
    ("Projects", 13, True, "normal"),
    ("Final year project: payment tracker", 10, True, "normal"),
    ("- Built the backend in Python with a PostgreSQL database.", 10, False, "normal"),
    ("Skills", 13, True, "normal"),
    ("Python, PostgreSQL, Kubernetes, Git, Linux, Docker, SQL, Bash", 10, False, "normal"),
]
CHANGER = [
    ("Sam Example", 18, True, "normal"),
    ("Experience", 13, True, "normal"),
    ("Accountant, Contoso Ltd", 10, True, "normal"),
    ("Jan 2015 - Dec 2023", 10, False, "normal"),
    ("- Automated the month-end reports with Python and PostgreSQL.", 10, False, "normal"),
    ("Training", 13, True, "normal"),
    ("Kubernetes fundamentals course, 2024", 10, False, "normal"),
    ("Skills", 13, True, "normal"),
    ("Python, PostgreSQL, Excel", 10, False, "normal"),
]


@pytest.mark.parametrize("cv", [GRADUATE, CHANGER], ids=["graduate", "career-changer"])
@pytest.mark.parametrize("fmt", ["pdf", "docx"])
def test_graduates_and_career_changers_lose_nothing(
    new: Api, old: Api, cv: list[d.Line], fmt: str
) -> None:
    content, name = (d.pdf(cv), "cv.pdf") if fmt == "pdf" else (d.docx(cv), "cv.docx")
    now, before = new.matching(content, d.JOB, name), old.matching(content, d.JOB, name)
    assert now["evidence_eligibility"]["regions"] == []
    lost = [
        (a["requirement_text"], a["status"], b["status"])
        for a, b in zip(before["requirement_matches"], now["requirement_matches"], strict=True)
        if a["status"] == "confirmed" and b["status"] != "confirmed"
    ]
    # Only requests for practical use of a listed skill may move from confirmed to partial.
    assert all("Experience with" in text and after == "partial" for text, _, after in lost), lost


def test_tables_and_decorative_designs_are_not_excluded(new: Api, old: Api) -> None:
    designed = [
        (t, s, b, "white_on_dark" if s == 13 else ("blue" if b else st)) for t, s, b, st in d.CV
    ]
    now = new.job_match(d.pdf(designed), d.JOB)
    assert now["evidence_eligibility"]["regions"] == []
    assert value(now) == value(old.job_match(d.pdf(designed), d.JOB))
