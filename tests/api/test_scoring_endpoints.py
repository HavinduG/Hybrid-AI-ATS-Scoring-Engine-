"""POST /api/v1/scoring/*: contract, configuration, single pass, equivalence, limits, privacy.

Unless a test says otherwise, the full pipeline runs (parser in process, real extraction,
matching and scorers). Semantic tests use the bag-of-words model of the pipeline tests;
the real MiniLM model is used only in ``tests/semantic/test_scoring_isolation.py``.
"""

from __future__ import annotations

import json
import logging
import re
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import (
    PROJECT_ROOT,
    Environment,
    ParserIsolation,
    Settings,
    get_settings,
)
from ats_engine.core.errors import ConfigurationError, ParsingTimeoutError
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.scoring.compatibility import CompatibilityScorer
from ats_engine.scoring.job_match import JobMatchScorer
from tests.compatibility.cases import docx, pdf, swap
from tests.security_fixtures import build_pdf
from tests.semantic.test_pipeline import FakeModel
from tests.versions import ACTIVE, HISTORICAL

BASE = "/api/v1/scoring"
REF = "2026-06-30"
POLICY = Settings().scoring_config_version  # of the run; read before the tests clear ATS_*
JOB = (
    "Backend Engineer\n\nRequirements\n"
    "- Experience with Python (required)\n"
    "- Experience with Docker\n"
    "- Experience with Kubernetes (preferred)\n"
    "- Bachelor's degree in Computer Science\n"
)
PDF, DOCX_TYPE = (
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
)
PRIVATE = ("Alex Example", "alex.example", "7946 0123", "Northwind", "Contoso", "Examplia")


def settings_for(tmp_path: Path, **values: Any) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        parser_isolation=ParserIsolation.IN_PROCESS,
        temp_dir=tmp_path,
        max_job_description_chars=2000,
        **values,
    )


@pytest.fixture(scope="module")
def module_tmp(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("scoring")


@pytest.fixture(scope="module")
def client(module_tmp: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings_for(module_tmp)), raise_server_exceptions=False) as c:
        yield c


def post(
    client: TestClient,
    path: str,
    content: bytes | None = None,
    name: str = "cv.pdf",
    *,
    files: Any = None,
    **data: str,
) -> Any:
    files = files or {"file": (name, pdf() if content is None else content, PDF)}
    return client.post(f"{BASE}/{path}", files=files, data={"reference_date": REF} | data)


def scores(body: dict[str, Any]) -> dict[str, Any]:
    return {k: body[k] for k in ("compatibility", "job_match") if k in body}


# ---------------------------------------------------------------------- configuration
def test_defaults_name_the_migrated_versions() -> None:
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert (s.scoring_config_version, s.matching_config_version) == ("2.2.0", "1.1.0")
    assert s.compatibility_config_version == "1.1.0"


@pytest.mark.parametrize("versions", [HISTORICAL, ACTIVE], ids=["historical", "active"])
def test_readiness_reports_the_versions_in_use(tmp_path: Path, versions: dict[str, str]) -> None:
    with TestClient(create_app(settings_for(tmp_path, **versions))) as client:
        body = client.get("/health/ready").json()
    assert {k: body[k] for k in versions} == versions
    assert body["scoring_algorithm_version"] == "2.2.0"
    assert body["calibration_status"] == "uncalibrated"
    assert body["human_reviewed"] is False
    assert body["experimental"] is True
    assert "path" not in json.dumps(body).lower()
    assert str(PROJECT_ROOT) not in json.dumps(body)


@pytest.mark.parametrize(
    ("field", "version"),
    [
        ("scoring_config_version", "1.0.0"),  # the placeholder schema: no policy
        ("scoring_config_version", "2.1.0"),  # compatibility only, no job match rules
        ("scoring_config_version", "9.9.9"),  # missing
        ("scoring_config_version", "../2.2.0"),
        ("scoring_config_version", ""),
        ("matching_config_version", "1.0.0"),  # not covered by policy 2.2.0
        ("compatibility_config_version", "9.9.9"),
        ("extraction_config_version", "9.9.9"),
    ],
)
def test_startup_fails_without_fallback(tmp_path: Path, field: str, version: str) -> None:
    with pytest.raises(ConfigurationError):
        create_app(settings_for(tmp_path, **{field: version}))


def test_environment_variable_is_validated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ATS_SCORING_CONFIG_VERSION", "2.0.0")
    get_settings.cache_clear()
    with pytest.raises(ConfigurationError):
        create_app(get_settings())
    monkeypatch.setenv("ATS_SCORING_CONFIG_VERSION", "2.2.0")
    get_settings.cache_clear()
    assert create_app(get_settings()).state.scoring_policy.config_version == "2.2.0"


# ---------------------------------------------------------------------- contract
def test_compatibility_endpoint(client: TestClient) -> None:
    r = post(client, "compatibility")
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) >= {"compatibility", "compatibility_issues", "document", "calibration"}
    assert "job_match" not in body
    score = body["compatibility"]
    assert score["score_type"] == "ats_compatibility"
    assert score["status"] in {"computed", "incomplete"}
    assert 0 <= score["value"] <= 100
    assert score["coverage"]["ratio"] is not None
    assert score["config_version"] == POLICY
    assert body["experimental"] is True and body["contains_combined_score"] is False
    assert body["calibration"] | {"intended_use": "", "limitations": []} == {
        "experimental": True,
        "status": "uncalibrated",
        "basis": body["calibration"]["basis"],
        "human_reviewed": False,
        "commercial_ats_validated": False,
        "intended_use": "",
        "limitations": [],
    }
    assert body["configuration"]["scoring_policy"] == POLICY
    assert body["document"] | {"note": ""} == {
        "readable": True,
        "document_state": "valid",
        "media_type": PDF,
        "page_count": 1,
        "unread_pages": [],
        "parse_status": "success",
        "extraction_status": body["document"]["extraction_status"],
        "complete": True,
        "note": "",
    }
    assert body["processing"]["job_extractions"] == 0


@pytest.mark.parametrize(
    ("versions", "has_value"),
    # From matching 1.2.0 the skills list of this CV shows no experience: too little is decided.
    [(HISTORICAL, True), (ACTIVE, False)],
    ids=["historical", "active"],
)
def test_job_match_endpoint(tmp_path: Path, versions: dict[str, str], has_value: bool) -> None:
    with TestClient(create_app(settings_for(tmp_path, **versions))) as client:
        r = post(client, "job-match", job_description=JOB)
    assert r.status_code == 200, r.text
    body = r.json()
    score = body["job_match"]
    assert "compatibility" not in body
    assert score["score_type"] == "job_match"
    assert (score["status"] in {"computed", "incomplete"}) is has_value
    assert (score["value"] is not None) is has_value
    assert score["mandatory"] is not None
    assert score["contributions"]
    assert body["requirement_count"] >= 4
    assert body["semantic"] is None
    if score["bounds"] is not None and has_value:
        assert score["bounds"]["lower"] <= score["value"] <= score["bounds"]["upper"]


def test_combined_without_job_description_is_not_zero(client: TestClient) -> None:
    body = post(client, "analyze").json()
    assert body["compatibility"]["value"] is not None
    job = body["job_match"]
    assert job["status"] == "not_applicable"
    assert job["value"] is None and job["bounds"] is None
    assert body["requirement_count"] is None


def test_unreadable_file_gives_scores_without_values(client: TestClient) -> None:
    for content in (b"%PDF-1.7\nbroken", build_pdf(encrypt="secret")):
        body = post(client, "analyze", content, job_description=JOB).json()
        assert body["document"]["readable"] is False
        assert body["document"]["complete"] is False
        assert body["compatibility"]["status"] == "unavailable"
        assert body["job_match"]["status"] == "unavailable"
        assert body["compatibility"]["value"] is None
        assert body["job_match"]["value"] is None


def test_scanned_page_is_reported_as_unread(client: TestClient) -> None:
    from tests.compatibility.cases import scanned_cv

    body = post(client, "compatibility", scanned_cv()).json()
    assert body["document"]["unread_pages"] == [1]
    assert body["document"]["complete"] is False
    assert any(w["code"] == "API-002" for w in body["warnings"])
    assert body["compatibility"]["value"] is None


# ---------------------------------------------------------------------- validation
@pytest.mark.parametrize(
    ("path", "data", "status"),
    [
        ("job-match", {"job_description": "   \n "}, 422),
        ("job-match", {}, 422),  # missing
        ("job-match", {"job_description": "x" * 2001}, 413),
        ("analyze", {"job_description": " "}, 422),
        ("job-match", {"job_description": JOB, "semantic": "validated_hybrid"}, 422),
        ("job-match", {"job_description": JOB, "semantic": "true"}, 422),
        ("job-match", {"job_description": JOB, "applicability": "{"}, 422),
        ("job-match", {"job_description": JOB, "applicability": "[]"}, 422),
        ("job-match", {"job_description": JOB, "applicability": '{"req-001": "yes"}'}, 422),
        ("job-match", {"job_description": JOB, "applicability": '{"../x": true}'}, 422),
        ("job-match", {"job_description": JOB, "applicability": '{"nope-999": true}'}, 422),
        ("analyze", {"applicability": "{}"}, 422),  # needs a job description
        ("analyze", {"semantic": "advisory"}, 422),
        ("compatibility", {"job_description": JOB}, 422),  # unknown on this endpoint
        ("job-match", {"job_description": JOB, "score": "100"}, 422),
        ("job-match", {"job_description": JOB, "match_status": "confirmed"}, 422),
        ("analyze", {"config_version": "1.0.0"}, 422),
        ("analyze", {"model": "all-mpnet-base-v2"}, 422),
        ("analyze", {"reference_date": "yesterday"}, 422),
    ],
)
def test_invalid_requests(client: TestClient, path: str, data: dict[str, str], status: int) -> None:
    r = post(client, path, **data)
    assert r.status_code == status, r.text
    assert set(r.json()) == {"error"}


def test_file_checks(client: TestClient) -> None:
    assert post(client, "compatibility", b"plain text", "cv.txt").status_code == 415
    assert (
        post(client, "compatibility", b"\xd0\xcf\x11\xe0" + b"\0" * 64, "cv.doc").status_code == 415
    )
    mismatch = post(client, "compatibility", pdf(), "cv.docx").json()  # signature is PDF
    assert mismatch["document"]["document_state"] == "invalid"
    assert mismatch["compatibility"]["value"] is None
    assert client.post(f"{BASE}/compatibility", data={"reference_date": REF}).status_code == 422
    two = [("file", ("a.pdf", pdf(), PDF)), ("file", ("b.pdf", pdf(), PDF))]
    assert post(client, "compatibility", files=two).status_code == 422
    query = client.post(f"{BASE}/compatibility?debug=1", files={"file": ("cv.pdf", pdf(), PDF)})
    assert query.status_code == 422


def test_limits_around_the_edges(tmp_path: Path) -> None:
    small = settings_for(tmp_path, max_upload_bytes=len(pdf()))
    with TestClient(create_app(small), raise_server_exceptions=False) as c:
        assert post(c, "compatibility").status_code == 200
        assert post(c, "compatibility", pdf() + b"\n").status_code == 413
        long = JOB + "x" * (2000 - len(JOB))
        assert post(c, "job-match", job_description=long).status_code == 200
        assert post(c, "job-match", job_description=long + "x").status_code == 413


def test_requirement_limit(tmp_path: Path) -> None:
    source = (PROJECT_ROOT / "config" / "matching" / "v1.1.0.yaml").read_text(encoding="utf-8")
    assert source.count("max_requirements: 400") == 1
    folder = tmp_path / "matching"
    folder.mkdir()
    (folder / "v1.1.0.yaml").write_text(
        source.replace("max_requirements: 400", "max_requirements: 2"), encoding="utf-8"
    )
    with TestClient(
        create_app(settings_for(tmp_path, matching_config_dir=folder)),
        raise_server_exceptions=False,
    ) as c:
        two = "Requirements\n- Experience with Python\n- Experience with Docker\n"
        assert post(c, "job-match", job_description=two).status_code == 200
        r = post(c, "job-match", job_description=two + "- Experience with Linux\n")
        assert r.status_code == 413
        assert r.json()["error"]["code"] == "resource_limit_exceeded"


def test_applicability_reaches_the_scorer(client: TestClient) -> None:
    job = "Requirements\n- Experience with Python\n- Security clearance if required by the client\n"
    first = post(client, "job-match", job_description=job).json()
    conditional = [
        c["criterion"]["job"]["requirement_ids"][0]
        for c in first["job_match"]["contributions"]
        if c["criterion"].get("job") and c["criterion"]["job"]["conditional"]
    ]
    if not conditional:
        pytest.skip("the condition pattern did not mark the requirement")
    answer = post(
        client, "job-match", job_description=job, applicability=json.dumps({conditional[0]: False})
    )
    assert answer.status_code == 200, answer.text
    assert answer.json()["job_match"] != first["job_match"]


CONDITIONAL = (
    "Requirements\n- Experience with Python\n- If working remotely, Docker is required\n"
    "- Terraform where required by the project\n"
)


@pytest.fixture(scope="module")
def client85(module_tmp: Path) -> Iterator[TestClient]:
    settings = settings_for(
        module_tmp,
        extraction_config_version="1.1.0",
        matching_config_version="1.3.0",
        scoring_config_version="2.4.0",
    )
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        yield c


def conditional_ids(client: TestClient, text: str, title: str | None = None) -> list[str]:
    body = {"text": text} | ({"title": title} if title else {})
    answer = client.post("/api/v1/jobs/extract", json=body)
    assert answer.status_code == 200, answer.text
    reqs = answer.json()["profile"]["requirements"]
    return [r["requirement_id"] for r in reqs if r["applicability"] == "unresolved"]


def test_a_condition_can_be_decided_with_the_ids_of_the_extraction(client85: TestClient) -> None:
    ids = conditional_ids(client85, CONDITIONAL)
    assert len(ids) == 2
    assert conditional_ids(client85, CONDITIONAL, title="DevOps Engineer") == ids  # nothing new

    def credits(**data: str) -> dict[str, tuple[str, float | None]]:
        r = post(client85, "job-match", job_description=CONDITIONAL, **data)
        assert r.status_code == 200, r.text
        return {
            i: (c["criterion"]["state"], c["criterion"]["credit"])
            for c in r.json()["job_match"]["contributions"]
            for i in c["criterion"]["job"]["requirement_ids"]
        }

    undecided = credits()
    assert all(undecided[i] == ("unknown", None) for i in ids)
    assert credits(applicability="{}") == credits(applicability="") == undecided
    decided = credits(applicability=json.dumps({ids[0]: True, ids[1]: False}))
    assert decided[ids[0]][0] == "evaluated"
    assert decided[ids[1]] == ("not_applicable", None)


@pytest.mark.parametrize("path", ["job-match", "analyze"])
def test_a_map_of_another_text_is_refused_with_a_reason(client85: TestClient, path: str) -> None:
    ids = conditional_ids(client85, CONDITIONAL)
    changed = "Requirements\n- Python\n- Docker\n- Terraform\n"
    for text, chosen in ((changed, ids), (CONDITIONAL, ["req-099"]), (CONDITIONAL, ["req-001"])):
        r = post(
            client85,
            path,
            job_description=text,
            applicability=json.dumps(dict.fromkeys(chosen, True)),
        )
        assert r.status_code == 422
        assert "/api/v1/jobs/extract" in r.json()["error"]["message"]


def test_swagger_submits_no_example_mapping(client85: TestClient) -> None:
    schemas = client85.get("/openapi.json").json()["components"]["schemas"]
    fields = [s["properties"]["applicability"] for s in schemas.values()
              if "applicability" in s.get("properties", {}) and "semantic" in s["properties"]]  # fmt: skip
    assert fields
    for field in fields:
        assert "req-" not in json.dumps([field.get(k) for k in ("example", "examples", "default")])


# ---------------------------------------------------------------------- single pass
Counter = dict[str, int]


def count_calls(app: Any, monkeypatch: pytest.MonkeyPatch) -> Counter:
    calls: Counter = {"parse": 0, "extract_cv": 0, "extract_job": 0}
    analyzer = app.state.compatibility_analyzer
    extraction = app.state.extraction_service

    def counted(name: str, function: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            calls[name] += 1
            return function(*args, **kwargs)

        return wrapper

    monkeypatch.setattr(analyzer.parser, "parse", counted("parse", analyzer.parser.parse))
    monkeypatch.setattr(extraction, "extract_cv", counted("extract_cv", extraction.extract_cv))
    monkeypatch.setattr(extraction, "extract_job", counted("extract_job", extraction.extract_job))
    return calls


@pytest.mark.parametrize(
    ("path", "data", "expected"),
    [
        ("compatibility", {}, {"parse": 1, "extract_cv": 1, "extract_job": 0}),
        ("job-match", {"job_description": JOB}, {"parse": 1, "extract_cv": 1, "extract_job": 1}),
        ("analyze", {"job_description": JOB}, {"parse": 1, "extract_cv": 1, "extract_job": 1}),
        ("analyze", {}, {"parse": 1, "extract_cv": 1, "extract_job": 0}),
    ],
)
def test_one_parse_and_one_extraction(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    path: str,
    data: dict[str, str],
    expected: Counter,
) -> None:
    calls = count_calls(client.app, monkeypatch)
    body = post(client, path, **data).json()
    assert calls == expected
    processing = body["processing"]
    assert processing["parser_runs"] == 1
    assert processing["cv_extractions"] == expected["extract_cv"]
    assert processing["job_extractions"] == expected["extract_job"]


def test_a_bad_job_description_costs_no_parse(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = count_calls(client.app, monkeypatch)
    assert post(client, "analyze", job_description="  ").status_code == 422
    assert calls == {"parse": 0, "extract_cv": 0, "extract_job": 0}


# ---------------------------------------------------------------------- equivalence
def test_standalone_combined_and_python_agree(client: TestClient) -> None:
    for content, name in ((pdf(), "cv.pdf"), (docx(), "cv.docx")):
        compatibility = post(client, "compatibility", content, name).json()["compatibility"]
        job_match = post(client, "job-match", content, name, job_description=JOB).json()
        combined = post(client, "analyze", content, name, job_description=JOB).json()
        assert combined["compatibility"] == compatibility
        assert combined["job_match"] == job_match["job_match"]
        assert (
            combined["compatibility_issues"]
            == post(client, "compatibility", content, name).json()["compatibility_issues"]
        )

        # Pure Python, through the components the endpoints of earlier phases use.
        state = client.app.state  # type: ignore[attr-defined]
        ref = date.fromisoformat(REF)
        read = state.compatibility_analyzer.read_upload(name, content)
        document, found, _, _ = read
        report = state.compatibility_analyzer.analyze_document(
            document, found, extraction=state.extraction_service.extract_cv(document, ref)
        )
        direct = CompatibilityScorer().score(report, state.scoring_policy)
        assert direct.model_dump(mode="json") == compatibility
        job = JobDescriptionInput(text=JOB)
        matched = state.matching_service.matching.analyze(document, job, ref)
        needs = state.extraction_service.extract_job(job, ref)
        expected = JobMatchScorer().score(needs, matched, state.scoring_policy)
        assert expected.model_dump(mode="json") == job_match["job_match"]


def test_compatibility_score_matches_the_report_endpoint(client: TestClient) -> None:
    """Without a reference date both use today, as the compatibility endpoint of Phase 6 does."""
    files = {"file": ("cv.pdf", pdf(), PDF)}
    scored = client.post(f"{BASE}/compatibility", files=files).json()
    report = client.post("/api/v1/compatibility/analyze", files=files).json()
    assert scored["compatibility_issues"] == report["issues"]


def test_repeated_requests_are_identical(client: TestClient) -> None:
    runs = [scores(post(client, "analyze", job_description=JOB).json()) for _ in range(3)]
    assert runs[0] == runs[1] == runs[2]


# ---------------------------------------------------------------------- semantic advisory
def semantic_client(tmp_path: Path, model: Any, **values: Any) -> TestClient:
    app = create_app(settings_for(tmp_path, semantic_matching_enabled=True, **values))
    app.state.matching_service.model = model
    return TestClient(app, raise_server_exceptions=False)


def test_advisory_changes_no_score(tmp_path: Path) -> None:
    with semantic_client(tmp_path, FakeModel()) as c:
        off = post(c, "analyze", job_description=JOB).json()
        on = post(c, "analyze", job_description=JOB, semantic="advisory").json()
    assert on["semantic"]["status"] != "unavailable", on["semantic"]
    assert off["semantic"] is None
    assert scores(on) == scores(off)
    assert not any(w["code"] == "API-001" for w in on["warnings"])


def test_advisory_switched_off_on_the_server(client: TestClient) -> None:
    off = post(client, "job-match", job_description=JOB).json()
    on = post(client, "job-match", job_description=JOB, semantic="advisory").json()
    assert on["semantic"]["status"] == "unavailable"
    assert any(w["code"] == "API-001" for w in on["warnings"])
    assert scores(on) == scores(off)


class BrokenModel(FakeModel):
    def encode(self, texts: Any, batch_size: int = 32) -> Any:
        raise RuntimeError("model crashed while reading C:/private/cv.txt")


def test_model_failure_keeps_the_scores(tmp_path: Path) -> None:
    with semantic_client(tmp_path, BrokenModel()) as c:
        off = post(c, "job-match", job_description=JOB).json()
        on = post(c, "job-match", job_description=JOB, semantic="advisory")
    assert on.status_code == 200
    assert on.json()["semantic"]["status"] == "unavailable"
    assert scores(on.json()) == scores(off)
    assert "private" not in on.text


def test_missing_model_keeps_the_scores_and_hides_the_path(tmp_path: Path) -> None:
    empty = tmp_path / "no-models"
    empty.mkdir()
    app = create_app(settings_for(tmp_path, semantic_matching_enabled=True, model_cache_dir=empty))
    with TestClient(app, raise_server_exceptions=False) as c:
        on = post(c, "job-match", job_description=JOB, semantic="advisory")
    assert on.status_code == 200
    assert on.json()["semantic"]["status"] == "unavailable"
    assert on.json()["job_match"]["value"] is not None
    assert "no-models" not in on.text


def test_compatibility_imports_no_model_library() -> None:
    code = (
        "import json, sys\n"
        "from fastapi.testclient import TestClient\n"
        "from ats_engine.api.app import create_app\n"
        "from ats_engine.core.config import Settings\n"
        "from tests.compatibility.cases import pdf\n"
        "app = create_app(Settings(_env_file=None, semantic_matching_enabled=True))\n"
        "with TestClient(app) as c:\n"
        "    r = c.post('/api/v1/scoring/compatibility', files={'file': ('cv.pdf', pdf(), "
        "'application/pdf')})\n"
        "assert r.status_code == 200, r.text\n"
        "ml = ('torch', 'transformers', 'sentence_transformers', 'sklearn')\n"
        "print(json.dumps([m for m in ml if m in sys.modules]))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, encoding="utf-8", check=True,
        cwd=PROJECT_ROOT,
    )  # fmt: skip
    assert json.loads(done.stdout.strip().splitlines()[-1]) == []


# ---------------------------------------------------------------------- errors and privacy
def test_unexpected_errors_reveal_nothing(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = client.app.state.scoring_service  # type: ignore[attr-defined]

    def explode(*_: Any, **__: Any) -> Any:
        raise RuntimeError("Traceback C:/Users/secret/.env Alex Example API_KEY=abc")

    monkeypatch.setattr(service.job_scorer, "score", explode)
    r = post(client, "job-match", job_description=JOB)
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    for leaked in ("Traceback", "secret", "Alex", "API_KEY", ".env"):
        assert leaked not in r.text


def test_no_private_text_in_responses_or_logs(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_: object) -> None:
        raise AssertionError("network access")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    marker = "Quokka-7731 requirement text"
    with caplog.at_level(logging.DEBUG):
        responses = [
            post(client, "compatibility", docx(), "Alex Example CV.docx"),
            post(client, "job-match", docx(), "cv.docx", job_description=JOB + f"- {marker}\n"),
            post(client, "analyze", job_description=JOB),
        ]
    for r in responses:
        assert r.status_code == 200
        for private in PRIVATE:
            assert private not in r.text
    log = "\n".join(str(vars(r)) for r in caplog.records if r.name.startswith("ats_engine"))
    assert "scoring_completed" in log
    for private in (*PRIVATE, "Quokka", "Backend Engineer"):
        assert private not in log


def test_temporary_files_are_removed(client: TestClient, module_tmp: Path) -> None:
    post(client, "analyze", job_description=JOB)
    post(client, "analyze", b"%PDF-1.7\nbroken")
    assert not any(module_tmp.iterdir())


def test_temporary_files_are_removed_after_a_timeout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = create_app(settings_for(tmp_path))
    seen: list[bool] = []

    def slow(path: Path, *_: Any) -> Any:
        seen.append(path.exists())
        raise ParsingTimeoutError()

    monkeypatch.setattr(app.state.compatibility_analyzer, "_read", slow)
    with TestClient(app, raise_server_exceptions=False) as c:
        body = post(c, "analyze", job_description=JOB).json()
    assert seen == [True]
    assert body["document"]["document_state"] == "not_processed"
    assert body["compatibility"]["value"] is None
    assert body["job_match"]["status"] == "unavailable"
    assert not any(tmp_path.iterdir())


# ---------------------------------------------------------------------- fairness
@pytest.mark.parametrize(
    "edit",
    [
        swap("Alex Example", "Priya Raman"),
        swap("Alex Example", "Mohammed Al-Sayed"),
        swap("Alex Example", "Zhang Wei"),
        swap("Alex Example", "Maria Gonzalez"),
        swap(
            "Email: alex.example@example.com | Phone: +44 20 7946 0123",
            "Email: someone@example.org | Phone: +91 22 5550 0199 | Lagos, Nigeria",
        ),
        swap(
            "BSc Computer Science, University of Examplia",
            "BSc Computer Science, Oxford University",
        ),
    ],
)
def test_personal_details_change_no_score(client: TestClient, edit: Any) -> None:
    """Names, contact details, location and institution prestige are not scored."""
    base = scores(post(client, "analyze", job_description=JOB).json())
    changed = scores(post(client, "analyze", pdf(edit), job_description=JOB).json())
    assert without_positions(changed) == without_positions(base)


def without_positions(value: Any) -> Any:
    """Everything but character offsets and counts, which move with the length of a name."""
    if isinstance(value, dict):
        return {k: without_positions(v) for k, v in value.items() if k != "span"}
    if isinstance(value, list):
        return [without_positions(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"\d+ (characters|words) were read", r"N \1 were read", value)
    return value
