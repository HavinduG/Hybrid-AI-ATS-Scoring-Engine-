"""Matching 1.3.0 with scoring 2.4.0 through the API: same fields, same parse, isolated advisory."""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.errors import ConfigurationError
from ats_engine.semantic.models import EmbeddingModel
from tests.eligibility import documents as d
from tests.eligibility.conftest import NEW as STEP83
from tests.eligibility.conftest import Api, settings_for
from tests.semantic.test_pipeline import CACHE

NEW = {"matching_config_version": "1.3.0", "scoring_config_version": "2.4.0"}
SCORE_PARTS = ("status", "value", "coverage", "bounds", "contributions", "mandatory", "warnings")
JOB = (
    "Data Analyst\n\nRequirements\n- Experience with Tableau\n- Advanced SQL skills\n"
    "- Knowledge of Excel\n- Valid PRINCE2 Foundation certification\n"
)
LINES = [
    ("Sam Example", 14, True, "normal"),
    ("Summary", 12, True, "normal"),
    ("Analyst who builds weekly reports.", 10, False, "normal"),
    ("Experience", 12, True, "normal"),
    ("Data Analyst, Northwind Ltd", 10, False, "normal"),
    ("Jan 2020 - Present", 10, False, "normal"),
    ("- Received Tableau dashboards from head office.", 10, False, "normal"),
    ("- Wrote SQL queries for the monthly close.", 10, False, "normal"),
    ("Skills", 12, True, "normal"),
    ("Excel, SQL (beginner)", 10, False, "normal"),
    ("Certifications", 12, True, "normal"),
    ("PRINCE2 Foundation (2019)", 10, False, "normal"),
]
CV = d.pdf(LINES)


def _api(tmp: Path, **values: Any) -> Iterator[Api]:
    with TestClient(create_app(settings_for(tmp, **values))) as client:
        yield Api(client)


@pytest.fixture(scope="module")
def new(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    yield from _api(tmp_path_factory.mktemp("new"), **NEW)


@pytest.fixture(scope="module")
def step83(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Api]:
    yield from _api(tmp_path_factory.mktemp("old"), **STEP83)


def statuses(report: dict[str, Any]) -> dict[str, str]:
    return {
        (m["requirement_text"] or "").lower(): m["status"] for m in report["requirement_matches"]
    }


def test_new_statuses_reach_scoring(new: Api, step83: Api) -> None:
    now, before = new.matching(CV, JOB), step83.matching(CV, JOB)
    assert statuses(before)["tableau"] == "confirmed"
    assert statuses(now)["tableau"] == "insufficient_information"  # passive contact
    assert statuses(now)["sql"] == "partial"  # stated beginner level, advanced asked
    jm_now, jm_before = new.job_match(CV, JOB), step83.job_match(CV, JOB)
    assert jm_now["job_match"]["contributions"] != jm_before["job_match"]["contributions"]
    assert jm_now["configuration"]["matching"] == "1.3.0"


def test_fields_are_backward_compatible(new: Api, step83: Api) -> None:
    now, before = new.job_match(CV, JOB), step83.job_match(CV, JOB)
    assert set(before) <= set(now)
    assert set(before["job_match"]) == set(now["job_match"])
    m = new.matching(CV, JOB)["requirement_matches"]
    assert any(e.get("reading") for x in m for e in x["cv_evidence"] + x["observations"])


def test_separate_and_combined_agree(new: Api) -> None:
    combined = new.post("scoring/analyze", CV, JOB)
    alone = new.job_match(CV, JOB)
    compat = new.post("scoring/compatibility", CV, None)
    for part in SCORE_PARTS:
        assert combined["job_match"][part] == alone["job_match"][part], part
    assert combined["compatibility"] == compat["compatibility"]
    assert combined["evidence_eligibility"] == alone["evidence_eligibility"]


def test_compatibility_is_unaffected_by_matching(new: Api, step83: Api) -> None:
    now = new.post("scoring/compatibility", CV, None)["compatibility"]
    before = step83.post("scoring/compatibility", CV, None)["compatibility"]
    assert (now.pop("config_version"), before.pop("config_version")) == ("2.4.0", "2.3.0")
    assert now == before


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
            Api(client).post(path, CV, JOB)
            assert calls == {"parse": 1, "extract_cv": 1, "extract_job": 1}, path


def test_missing_model_does_not_block_scoring(tmp_path: Path) -> None:
    settings = settings_for(
        tmp_path, model_cache_dir=tmp_path / "no-models", semantic_matching_enabled=True, **NEW
    )
    with TestClient(create_app(settings)) as client:
        body = Api(client).post("scoring/analyze", CV, JOB, semantic="advisory")
        assert body["job_match"]["status"] is not None
        assert body["semantic"]["status"] != "completed"


def test_scoring_2_3_refuses_matching_1_3(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        create_app(
            settings_for(tmp_path, matching_config_version="1.3.0", scoring_config_version="2.3.0")
        )


@pytest.mark.requires_models
@pytest.mark.skipif(
    not EmbeddingModel(cache=CACHE).folder.is_dir(), reason="all-MiniLM-L6-v2 is not installed"
)
def test_real_advisory_changes_no_interpretation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect = socket.socket.connect

    def local_only(sock: socket.socket, address: Any) -> None:
        if address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("network access")
        connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    settings = settings_for(tmp_path, model_cache_dir=CACHE, semantic_matching_enabled=True, **NEW)
    with TestClient(create_app(settings)) as client:
        api = Api(client)
        off = api.post("scoring/analyze", CV, JOB)
        on = api.post("scoring/analyze", CV, JOB, semantic="advisory")
        assert on["semantic"]["status"] in {"completed", "partial"}, on["semantic"]
        assert on["semantic"]["retrieval"]["texts_encoded"] > 0
        for part in SCORE_PARTS:
            assert on["job_match"][part] == off["job_match"][part], part
