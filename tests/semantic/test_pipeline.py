"""The hybrid pipeline with a FAKE model (exact logic), then with real MiniLM inference.

The real ones are in ``TestRealModel``, marked ``requires_models``.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import docx
import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import (
    PROJECT_ROOT,
    Environment,
    ParserIsolation,
    Settings,
    get_settings,
)
from ats_engine.core.errors import ConfigurationError, DependencyUnavailableError
from ats_engine.domain.job import JobDescriptionInput
from ats_engine.domain.matching import CandidateJobMatchReport, MatchSignals, MatchStatus
from ats_engine.domain.semantic import (
    HybridMatchReport,
    MatchingMode,
    SemanticAnalysis,
    scoring_report,
)
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.text import ExtractionText
from ats_engine.matching.service import MatchingService
from ats_engine.semantic import models
from ats_engine.semantic.config import SemanticConfig, load_semantic_config
from ats_engine.semantic.evidence import EvidenceUnit, evidence_units
from ats_engine.semantic.models import EmbeddingModel
from ats_engine.semantic.pipeline import HybridMatchingService
from ats_engine.semantic.retrieval import OverTimeError, character_tfidf, ranked, search

CACHE = get_settings().model_cache_dir  # read at import: tests clear ATS_* variables
REF = date(2026, 6, 30)
ADVISORY, HYBRID = MatchingMode.SEMANTIC_ADVISORY, MatchingMode.VALIDATED_HYBRID
CONFIG_DIR = PROJECT_ROOT / "config" / "semantic"
CONFIG = load_semantic_config(CONFIG_DIR, "1.0.0")


class FakeModel(EmbeddingModel):
    """Bag of words: texts that share words are similar. One token per word or sign."""

    def __init__(self, same: bool = False) -> None:
        super().__init__()
        self.same = same  # every text is "identical" to every other one
        self.encoded: list[str] = []
        self.prepared = 0

    def prepare(self, wait_seconds: float, cpu_threads: int) -> None:
        self.prepared += 1

    def offsets(self, text: str) -> list[tuple[int, int]]:
        return [m.span() for m in re.finditer(r"\w+|[^\w\s]", text)]

    def encode(self, texts: Any, batch_size: int = 32) -> Any:
        self.encoded += texts
        out = np.zeros((len(texts), 512), np.float32)
        for row, text in zip(out, texts, strict=True):
            for word in ["x"] if self.same else re.findall(r"\w+", text.lower()):
                row[sum(map(ord, word)) % 512] += 1
        return out / np.linalg.norm(out, axis=1, keepdims=True)


def changed(**parts: dict[str, Any]) -> SemanticConfig:
    raw = CONFIG.model_dump()
    for part, values in parts.items():
        raw[part] = {**raw[part], **values} if isinstance(raw[part], dict) else values
    return SemanticConfig.model_validate(raw)


@pytest.fixture(scope="module")
def matching() -> MatchingService:
    settings = Settings(_env_file=None, environment=Environment.TEST)  # type: ignore[call-arg]
    return MatchingService(settings, ExtractionService(settings))


Make = Callable[..., HybridMatchingService]


@pytest.fixture(scope="module")
def make(matching: MatchingService) -> Make:
    def build(
        config: SemanticConfig = CONFIG, model: EmbeddingModel | None = None, **switches: bool
    ) -> HybridMatchingService:
        on = {"semantic_matching_enabled": True, "semantic_hybrid_enabled": True} | switches
        settings = Settings(_env_file=None, **on)  # type: ignore[call-arg, arg-type]
        return HybridMatchingService(settings, matching, config, model or FakeModel())

    return build


def job(*requirements: str) -> JobDescriptionInput:
    lines = "".join(f"- {r}\n" for r in requirements)
    return JobDescriptionInput(text=f"Software Engineer\n\nRequirements\n{lines}")


def run(
    service: HybridMatchingService, cv: str, *requirements: str, mode: MatchingMode = ADVISORY
) -> tuple[HybridMatchReport, SemanticAnalysis]:
    report = service.analyze(cv, job(*requirements), REF, mode)
    assert isinstance(report, HybridMatchReport)
    return report, report.semantic


def plain(report: CandidateJobMatchReport) -> dict[str, Any]:
    """Everything the deterministic engine decided; measured times left out."""
    out = report.model_dump(mode="json", exclude={"semantic"})
    for key in ("duration_ms", "component_timings_ms"):
        del out["metadata"][key]
    return out


CV = """Zelda Quillfeather
zelda.q@example.com | +44 7700 900123
Nationality: British

Summary
Backend developer who enjoys clear code.
I have no experience developing REST APIs.

Experience
Software Engineer | Alpha Ltd | Jan 2020 - Present
• Built customer portals in React for insurers.
• Received weekly Tableau reports.
• Showed new colleagues how releases work.
Junior Developer | Beta Ltd | Jan 2018 - Dec 2019
• Wrote Python services.

Skills
Python, Docker, PostgreSQL

Interests
Angular hiking club
"""
NEEDS = (
    "Experience developing REST APIs.", "Experience with Tableau.", "Python or Java.",
    "Experience with Angular.", "Docker is not required.", "Three years of Python experience.",
)  # fmt: skip


# ---------------------------------------------------------------------- modes
def test_deterministic_mode_is_the_old_report_and_uses_no_model(
    make: Make, matching: MatchingService
) -> None:
    model = FakeModel()
    for mode in (None, MatchingMode.DETERMINISTIC):
        report = make(model=model).analyze(CV, job(*NEEDS), REF, mode)
        assert type(report) is CandidateJobMatchReport
        assert plain(report) == plain(matching.analyze_text(CV, job(*NEEDS), REF))
    assert model.prepared == 0
    assert model.encoded == []


@pytest.mark.parametrize("mode", [ADVISORY, HYBRID])
def test_semantic_modes_never_touch_the_deterministic_report(
    make: Make, matching: MatchingService, mode: MatchingMode
) -> None:
    report, semantic = run(make(model=FakeModel(same=True)), CV, *NEEDS, mode=mode)
    assert plain(report) == plain(matching.analyze_text(CV, job(*NEEDS), REF))
    assert semantic.status == "completed"
    assert [r.deterministic_status for r in semantic.requirements] == [
        m.status for m in report.requirement_matches
    ]
    assert all((r.experimental is not None) == (mode is HYBRID) for r in semantic.requirements)


# Texts that are very similar to the requirement without proving it.
UNSAFE = [
    ("No experience developing REST APIs.", "Experience developing REST APIs."),
    ("My cloud experience stops short of Azure.", "Experience with Azure."),
    ("Received weekly Tableau reports.", "Experience with Tableau."),
    ("Python (beginner)", "Advanced Python skills."),
    ("Worked alongside Kubernetes developers.", "Experience with Kubernetes."),
    ("Currently learning Docker.", "Production Docker experience."),
    ("Three months of Python experience.", "Three years of Python experience."),
    ("Currently pursuing a bachelor's degree in computer science.",
     "Completed bachelor's degree in computer science."),
    ("Built customer portals in React.", "Experience with Angular."),
    ("Docker would be nice to know.", "Docker is optional."),
    ("Payroll was outsourced, so I was never involved.", "Payroll processing."),
]  # fmt: skip


@pytest.mark.parametrize(("line", "need"), UNSAFE)
def test_perfect_similarity_creates_no_confirmation(
    make: Make, matching: MatchingService, line: str, need: str
) -> None:
    """Existing mistakes of the rules stay visible; the semantic step adds none."""
    cv = f"Summary\n{line}\n"
    before = [m.status for m in matching.analyze_text(cv, job(need), REF).requirement_matches]
    report, semantic = run(make(model=FakeModel(same=True)), cv, need, mode=HYBRID)
    assert [m.status for m in report.requirement_matches] == before
    assert [r.experimental and r.experimental.status for r in semantic.requirements] == before
    assert all(r.candidates for r in semantic.requirements)


def test_a_passage_the_guard_accepts_is_only_an_experimental_status(
    make: Make, matching: MatchingService, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The rules find every name they know, so the one open path is shown by hiding a finding."""
    cv = "Summary\nBuilt portals in Kubernetes.\n"
    extract = matching.extraction.extract_cv_text

    def without_skills(text: str, ref: date | None = None) -> Any:
        got = extract(text, ref)
        return got.model_copy(update={"profile": got.profile.model_copy(update={"skills": []})})

    monkeypatch.setattr(matching.extraction, "extract_cv_text", without_skills)
    report, semantic = run(make(), cv, "Experience with Kubernetes.", mode=HYBRID)
    row = semantic.requirements[0]
    assert report.requirement_matches[0].status is MatchStatus.NOT_EVIDENCED
    assert row.deterministic_status is MatchStatus.NOT_EVIDENCED
    assert row.experimental is not None
    assert row.experimental.status is MatchStatus.CONFIRMED
    assert row.experimental.evidence_ids == [row.candidates[0].evidence_id]
    for need in ("Advanced Kubernetes skills.", "Three years of Kubernetes experience."):
        _, semantic = run(make(), cv, need, mode=HYBRID)
        assert not any(r.experimental and r.experimental.changed for r in semantic.requirements)
    _, semantic = run(
        make(), "Summary\nNever touched Kubernetes.\n", "Experience with Kubernetes.", mode=HYBRID
    )
    assert not any(r.experimental and r.experimental.changed for r in semantic.requirements)


@pytest.mark.parametrize("name", ["React", "Go", "Spring", "Swift"])
def test_an_ordinary_word_does_not_identify_a_skill(make: Make, name: str) -> None:
    """Found by the step 9 benchmark: extraction declines such a mention, the guard alone not."""
    cv = f"Summary\n{name} is something I have managed to avoid entirely.\n"
    _, semantic = run(make(), cv, f"Experience with {name}.", mode=HYBRID)
    assert semantic.requirements
    assert not any(r.experimental and r.experimental.changed for r in semantic.requirements)


# ---------------------------------------------------------------------- evidence units
def units_of(matching: MatchingService, cv: str, limit: int = 254) -> list[EvidenceUnit]:
    got = matching.extraction.extract_cv_text(cv, REF)
    return evidence_units(ExtractionText.from_plain_text(cv), got, FakeModel().offsets, limit, 8)


def test_units_are_exact_and_leave_out_personal_data(matching: MatchingService) -> None:
    units = units_of(matching, CV)
    assert all(CV[u.start : u.end] == u.text for u in units)
    assert len({u.id for u in units}) == len(units)
    text = " ".join(u.text for u in units)
    for private in ("Quillfeather", "zelda.q", "7700", "British", "hiking", "Experience\n"):
        assert private not in text
    python = next(u for u in units if u.text == "Wrote Python services.")
    react = next(u for u in units if "React" in u.text)
    assert python.section == react.section == "experience"
    assert python.record_id != react.record_id


def test_wrapped_lines_are_joined_and_jobs_are_not(matching: MatchingService) -> None:
    cv = (
        "Experience\nCook | A Ltd | Jan 2015 - Dec 2016\n• Made soup for\n  large parties.\n"
        "Nurse | B Ltd | Jan 2017 - Dec 2018\n• Gave medicine.\n"
    )
    assert [u.text for u in units_of(matching, cv)] == [
        "Cook | A Ltd | Jan 2015 - Dec 2016", "Made soup for\n  large parties.",
        "Nurse | B Ltd | Jan 2017 - Dec 2018", "Gave medicine.",
    ]  # fmt: skip


def test_long_text_is_split_not_cut_and_keeps_its_denial(matching: MatchingService) -> None:
    tools = ", ".join(f"tool{i}" for i in range(40))
    cv = f"Summary\nI have no experience with {tools}.\n"
    units = units_of(matching, cv, limit=30)
    assert len(units) > 1
    assert all(f"tool{i}" in " ".join(u.text for u in units) for i in range(40))
    for u in units[1:]:
        assert "the text before it contains a negation" in u.cautions
        assert "part of a longer sentence" in u.cautions


PERSONAL = [
    "14 Example Street, Leeds LS1 4AB", "someone@example.com", "07700 900123", "+94 77 123 4567",
    "Born on 12 March 1990 in Leeds.", "12/03/1990", "901234567V", "199012345678", "QQ 12 34 56 C",
    "Passport N1234567", "123-45-6789", "Married with two children.", "Single", "Buddhist",
    "Practising Catholic.", "I am 34 years old.", "British citizen", "Female", "Height 180 cm",
    "Date of birth: 12 March 1990", "Marital status: married", "Religion: Hindu", "Race: none given",
    "Political views: liberal", "Sexual orientation: not stated", "Home address: 14 Example Street",
]  # fmt: skip
# Personal, but without a form that a rule can be sure about: known gaps, not a target.
MISSED = ["Amelia is a careful officer.", "Active member of the Labour Party."]
PROFESSIONAL = [
    "Officer | Example Ltd | Jan 2021 - Present", "Cared for patients over 80 years old.",
    "Married two data sources into one report.", "Wrote the address validation service.",
    "Managed a single warehouse for a religious charity.", "Ran 12 projects from 2019 to 2023.",
    "Race timing software for two marathons.", "Budget of 1 200 000 for 2022 - 2024.",
    "Drove 40 deliveries a day on the Leeds road network.", "Driving licence: full",
]  # fmt: skip


def test_personal_lines_are_neither_embedded_nor_shown(make: Make) -> None:
    model = FakeModel()
    cv = "Summary\n" + "\n".join(PERSONAL + MISSED + PROFESSIONAL) + "\n"
    report, semantic = run(make(model=model), cv, "Experience with SQL.")
    seen = [*model.encoded, *(c.snippet for r in semantic.requirements for c in r.candidates)]
    for line in PERSONAL:
        assert not any(line.rstrip(".") in s for s in seen), line
    for line in (*MISSED, *PROFESSIONAL):
        assert line in model.encoded
    assert report.semantic.status == "completed"


@pytest.mark.parametrize("mode", [ADVISORY, HYBRID])
def test_personal_characteristics_change_no_decision(make: Make, mode: MatchingMode) -> None:
    head, rest = CV.split("Summary\n")
    personal = head + "Summary\n" + "\n".join(PERSONAL + MISSED) + "\n" + rest

    def decisions(cv: str) -> list[Any]:
        report, semantic = run(make(), cv, *NEEDS, mode=mode)
        return [
            [(m.status, m.rule_ids) for m in report.requirement_matches],
            [g.status for g in report.group_matches],
            [r.experimental and r.experimental.status for r in semantic.requirements],
        ]

    assert decisions(personal) == decisions(CV)


# ---------------------------------------------------------------------- retrieval and merging
def texts(*lines: str) -> list[EvidenceUnit]:
    at = 0
    out = []
    for n, line in enumerate(lines):
        out.append(EvidenceUnit(f"u{n}", line, at, at + len(line)))
        at += len(line) + 1
    return out


def test_ranking_is_stable_and_bounded() -> None:
    assert ranked([0.5, 0.9, 0.5000000001, 0.0]) == [1, 0, 2, 3]
    assert ranked([0.0, 0.2], zero_is_a_miss=True) == [1]
    units = texts(*(f"Python task {n}" for n in range(30)))
    found = search(["Python"], units, FakeModel(), CONFIG, time.perf_counter() + 9)
    assert len(found.semantic[0]) == CONFIG.retrieval.top_k == 10
    assert [h.rank for h in found.semantic[0].values()] == list(range(1, 11))
    assert all(-1 <= s <= 1 for s in found.similarity[0])


def test_every_text_is_encoded_once() -> None:
    model = FakeModel()
    units = texts("Python", "Docker", "python ")
    found = search(["Python", "SQL", "Python"], units, model, CONFIG, time.perf_counter() + 9)
    assert model.encoded == ["Python", "Docker", "Python", "SQL"]
    assert found.same == [0, 1, 0]
    assert found.texts_encoded == 4
    assert found.semantic[0] == found.semantic[2]


def test_overlapping_pieces_are_returned_once() -> None:
    units = [EvidenceUnit("a", "Python a", 0, 8), EvidenceUnit("b", "Python b", 5, 13)]
    found = search(["Python"], units, FakeModel(), CONFIG, time.perf_counter() + 9)
    assert len(found.semantic[0]) == 1


def test_what_the_rules_found_is_kept_outside_the_top_k(make: Make) -> None:
    denied, built = "I have no experience with Angular.", "Built a shop in Angular."
    cv = f"Summary\nExperience with people.\n{denied}\n{built}\n"
    small = changed(retrieval={"top_k": 1})
    _, semantic = run(make(small), cv, "Experience with Angular.")
    (row,) = semantic.requirements
    by_text = {c.snippet: c for c in row.candidates}
    assert sum(c.semantic_rank is not None for c in row.candidates) == 1
    assert by_text[built].state == "deterministic_support"
    assert by_text[denied].state == "deterministic_contradiction"
    assert row.contradictory_evidence_ids == [by_text[denied].evidence_id]
    assert all(c.similarity is not None for c in row.candidates)


def test_a_denial_the_rules_cannot_read_is_still_shown_with_a_caution(make: Make) -> None:
    """Known gap of the extraction rules: "never used X" is not recorded as a mention."""
    cv = "Summary\nNever used Angular.\nBuilt a shop in Angular.\n"
    _, semantic = run(make(), cv, "Experience with Angular.")
    denial = next(c for c in semantic.requirements[0].candidates if "Never" in c.snippet)
    assert denial.state == "semantic_candidate"
    assert denial.cautions == ["the text contains a negation"]


def test_repeated_text_is_one_candidate(make: Make) -> None:
    cv = "Summary\nPython\nPython\nPython\nBuilt services.\n"
    _, semantic = run(make(), cv, "Experience with Python.")
    (python, *_) = semantic.requirements[0].candidates
    assert python.snippet == "Python"
    assert len(python.repeated_at) == 2
    assert [c.snippet for c in semantic.requirements[0].candidates].count("Python") == 1


def test_lexical_retrieval_is_optional_and_marked(make: Make) -> None:
    _, semantic = run(make(), CV, "Experience with PostgreSQL databases.")
    assert all("lexical" not in c.sources for c in semantic.requirements[0].candidates)
    _, semantic = run(
        make(changed(retrieval={"lexical": True, "top_k": 2})), CV, "Postgres administration."
    )
    hits = [c for r in semantic.requirements for c in r.candidates if "lexical" in c.sources]
    assert hits
    assert all(c.lexical_score and c.lexical_rank for c in hits)
    assert character_tfidf(["xyzzy"], ["Python"]) == [[0.0]]


def test_groups_keep_their_meaning(make: Make) -> None:
    needs = (
        "Python or Java.",
        "Experience with React and Angular.",
        "At least two of Python, Docker and Rust.",
    )
    report, semantic = run(make(), CV, *needs, mode=HYBRID)
    assert len(report.group_matches) == 3
    assert semantic.experimental_groups == report.group_matches  # nothing was promoted
    assert [r.priority for r in semantic.requirements] == [
        m.priority for m in report.requirement_matches
    ]


def test_a_requirement_that_is_not_asked_for_is_not_searched(make: Make) -> None:
    _, semantic = run(make(), CV, "Docker is not required.", "Experience with Python.")
    skipped = [r for r in semantic.requirements if r.retrieval_skipped]
    assert skipped
    assert all(r.retrieval_skipped == "the job does not ask for it" for r in skipped)
    assert all("semantic" not in c.sources for r in skipped for c in r.candidates)


def test_nothing_looks_like_a_score(make: Make) -> None:
    report, _ = run(make(), CV, *NEEDS, mode=HYBRID)

    def keys(value: Any) -> Iterator[str]:
        if isinstance(value, dict):
            for k, v in value.items():
                yield k
                yield from keys(v)
        elif isinstance(value, list):
            for v in value:
                yield from keys(v)

    # The reserved, always empty fields of the old contract and the raw TF-IDF cosine.
    allowed = {"lexical_score"}
    found = {k for k in keys(report.model_dump(mode="json")) if "score" in k or "percent" in k}
    assert found <= allowed


# ---------------------------------------------------------------------- availability and limits
def check_fallback(report: HybridMatchReport, matching: MatchingService, reason: str) -> None:
    semantic = report.semantic
    assert semantic.status == "unavailable"
    assert reason in (semantic.reason or "")
    assert semantic.requirements == []  # no invented similarity
    assert semantic.model is None
    assert [w.code for w in semantic.warnings] == ["SEM-001"]
    assert plain(report) == plain(matching.analyze_text(CV, job(*NEEDS), REF))


def test_missing_model_falls_back_and_downloads_nothing(
    make: Make, matching: MatchingService, tmp_path: Path
) -> None:
    service = make(model=EmbeddingModel(cache=tmp_path))
    report, _ = run(service, CV, *NEEDS)
    check_fallback(report, matching, "missing or damaged")
    assert str(tmp_path) not in report.model_dump_json()
    assert list(tmp_path.iterdir()) == []
    strict = make(changed(on_unavailable="error"), EmbeddingModel(cache=tmp_path))
    with pytest.raises(DependencyUnavailableError, match="Nothing was downloaded"):
        run(strict, CV, *NEEDS)


def test_switches(make: Make, matching: MatchingService) -> None:
    model = FakeModel()
    report, _ = run(make(model=model, semantic_matching_enabled=False), CV, *NEEDS)
    check_fallback(report, matching, "disabled on this server")
    off = make(model=model, semantic_hybrid_enabled=False)
    report, _ = run(off, CV, *NEEDS, mode=HYBRID)
    check_fallback(report, matching, "hybrid mode is disabled")
    assert model.prepared == 0
    assert run(off, CV, *NEEDS)[1].status == "completed"


def test_failure_inside_the_step_keeps_the_report_and_logs_no_text(
    make: Make, matching: MatchingService, caplog: pytest.LogCaptureFixture
) -> None:
    class Broken(FakeModel):
        def encode(self, texts: Any, batch_size: int = 32) -> Any:
            raise RuntimeError(f"cannot read {texts}")

    with caplog.at_level(logging.DEBUG):
        report, _ = run(make(model=Broken()), CV, *NEEDS)
    check_fallback(report, matching, "failed")
    logged = " ".join(str(vars(r)) for r in caplog.records)
    assert "RuntimeError" in logged
    assert "Tableau" not in logged


def test_time_and_concurrency_limits(make: Make, matching: MatchingService) -> None:
    with pytest.raises(OverTimeError):
        search(["a"], texts("b"), FakeModel(), CONFIG, time.perf_counter() - 1)
    report, _ = run(make(changed(limits={"timeout_seconds": 1e-9})), CV, *NEEDS)
    check_fallback(report, matching, "time limit")
    service = make(changed(limits={"concurrent_requests": 1, "wait_seconds": 0.01}))
    assert service._places.acquire()
    report, _ = run(service, CV, *NEEDS)
    check_fallback(report, matching, "Too many")
    service._places.release()
    assert run(service, CV, *NEEDS)[1].status == "completed"


def test_size_limits_are_reported(make: Make) -> None:
    for limits, code in (
        ({"max_evidence_units": 2}, "SEM-002"),
        ({"max_encoded_chars": 250}, "SEM-002"),
        ({"max_requirements": 1}, "SEM-003"),
    ):
        _, semantic = run(make(changed(limits=limits)), CV, *NEEDS)
        assert semantic.status == "partial"
        assert code in {w.code for w in semantic.warnings}


@pytest.mark.parametrize("cv", ["", "Interests\nAngular hiking club\n"])
def test_nothing_to_search(make: Make, cv: str) -> None:
    _, semantic = run(make(), cv, "Experience with Angular.")
    assert semantic.retrieval.evidence_units == 0
    assert all("semantic" not in c.sources for r in semantic.requirements for c in r.candidates)


def test_the_weights_are_loaded_once_by_parallel_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    loads = []

    def slow_load(*_: object) -> object:
        loads.append(1)
        time.sleep(0.2)
        return object()

    monkeypatch.setattr(models, "load", slow_load)
    monkeypatch.setattr(EmbeddingModel, "verify", lambda self: None)
    model = EmbeddingModel(cache=CACHE)
    threads = [threading.Thread(target=model.prepare, args=(5, 4)) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert loads == [1]
    assert model.loaded
    other = EmbeddingModel(cache=CACHE)
    holder = threading.Thread(target=other.prepare, args=(5, 4))
    holder.start()
    time.sleep(0.05)
    with pytest.raises(DependencyUnavailableError, match="still being loaded"):
        other.prepare(0.01, 4)
    holder.join()


# ---------------------------------------------------------------------- configuration
def test_released_defaults() -> None:
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.semantic_matching_enabled is False
    assert settings.semantic_hybrid_enabled is False
    assert CONFIG.default_mode is MatchingMode.DETERMINISTIC
    assert CONFIG.model.name == "all-MiniLM-L6-v2"
    assert (CONFIG.model.batch_size, CONFIG.model.cpu_threads, CONFIG.retrieval.top_k) == (
        16,
        4,
        10,
    )
    assert CONFIG.retrieval.reranking is CONFIG.retrieval.nli is CONFIG.calibrated is False


@pytest.mark.parametrize(
    ("part", "values"),
    [
        ("retrieval", {"top_k": 21}),
        ("retrieval", {"top_k": 0}),
        ("retrieval", {"nli": True}),
        ("retrieval", {"reranking": True}),
        ("retrieval", {"threshold": 0.5}),
        ("model", {"name": "nli-deberta-v3-small"}),
        ("model", {"name": "unknown"}),
        ("model", {"revision": "0" * 40}),
        ("model", {"max_tokens": 512}),
        ("model", {"device": "cuda"}),
        ("segmentation", {"overlap_tokens": 200}),
        ("limits", {"concurrent_requests": 0}),
        ("limits", {"timeout_seconds": 0}),
    ],
)
def test_invalid_configuration_is_refused(
    tmp_path: Path, part: str, values: dict[str, Any]
) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    raw[part] |= values
    (tmp_path / "v1.0.0.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with pytest.raises(ConfigurationError, match="invalid"):
        load_semantic_config(tmp_path, "1.0.0")


def test_unknown_configuration_version() -> None:
    for version in ("9.9.9", "../1.0.0"):
        with pytest.raises(ConfigurationError):
            load_semantic_config(CONFIG_DIR, version)


def test_the_example_environment_file_gives_the_defaults() -> None:
    """Copying .env.example must not select an older policy or switch anything on.

    Step 8.4: the example activates matching 1.3.0 with scoring 2.4.0 (evidence interpretation;
    step 8.3 activated 1.2.0 / 2.3.0); the code defaults stay 1.1.0 / 2.2.0. Step 8.5: also
    extraction 1.1.0 (default 1.0.0). Step 8.6: 1.2.0 / 1.4.0 / 2.5.0 (experience calculation).
    Everything else is the default."""
    example = Settings(_env_file=PROJECT_ROOT / ".env.example")  # type: ignore[call-arg]
    assert (example.matching_config_version, example.scoring_config_version) == ("1.4.0", "2.5.0")
    activated = {
        "extraction_config_version": "1.2.0",
        "matching_config_version": "1.4.0",
        "scoring_config_version": "2.5.0",
    }
    assert example == Settings(_env_file=None, **activated)  # type: ignore[call-arg]


def test_old_variables_activate_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    before = Settings(_env_file=None)  # type: ignore[call-arg]
    for name, value in {
        "EMBEDDING_MODEL_NAME": "sentence-transformers/all-mpnet-base-v2",
        "CROSS_ENCODER_MODEL_NAME": "cross-encoder/ms-marco-MiniLM-L6-v2",
        "RERANKING_ENABLED": "true",
        "NLI_ENABLED": "true",
    }.items():
        monkeypatch.setenv(f"ATS_{name}", value)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings == before
    config = load_semantic_config(settings.semantic_config_dir, settings.semantic_config_version)
    assert config.model.name == "all-MiniLM-L6-v2"


def test_a_score_can_only_see_the_rule_decisions(make: Make, matching: MatchingService) -> None:
    for mode in (ADVISORY, HYBRID):
        report, _ = run(make(model=FakeModel(same=True)), CV, *NEEDS, mode=mode)
        view = scoring_report(report)
        assert type(view) is CandidateJobMatchReport
        assert plain(view) == plain(matching.analyze_text(CV, job(*NEEDS), REF))
        text = view.model_dump_json()
        assert "semantic_candidate" not in text
        assert "experimental" not in text
        assert all(m.signals == MatchSignals() for m in view.requirement_matches)


# ---------------------------------------------------------------------- API
URL = "/api/v1/matching/analyze"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def client_for(**settings: Any) -> TestClient:
    return TestClient(
        create_app(
            Settings(
                _env_file=None, environment=Environment.TEST,
                parser_isolation=ParserIsolation.IN_PROCESS, **settings,
            )  # type: ignore[call-arg]
        ),
        raise_server_exceptions=False,
    )  # fmt: skip


def post(client: TestClient, **query: str) -> Any:
    document = docx.Document()
    for line in CV.splitlines():
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return client.post(
        URL, params={"reference_date": "2026-06-30", **query},
        files={"file": ("cv.docx", buffer.getvalue(), DOCX)},
        data={"job_description": job(*NEEDS).text},
    )  # fmt: skip


def test_api_default_is_unchanged_and_modes_are_explicit(tmp_path: Path) -> None:
    with client_for(model_cache_dir=tmp_path) as client:
        default = post(client)
        assert default.status_code == 200, default.text
        assert "semantic" not in default.json()
        assert "semantic" not in post(client, mode="deterministic").json()
        assert set(default.json()) == set(CandidateJobMatchReport.model_fields)
        off = post(client, mode="semantic_advisory")
        assert off.status_code == 200
        assert off.json()["semantic"]["status"] == "unavailable"
        assert "disabled" in off.json()["semantic"]["reason"]
        assert off.json()["requirement_matches"] == default.json()["requirement_matches"]
        assert post(client, mode="best").status_code == 422
        state = client.get("/health/ready").json()["components"]["semantic_matching"]
        assert state == {"installed": False, "enabled": False, "implemented": True}


def test_api_missing_model_reveals_no_path(tmp_path: Path) -> None:
    with client_for(model_cache_dir=tmp_path, semantic_matching_enabled=True) as client:
        answer = post(client, mode="semantic_advisory")
    assert answer.status_code == 200
    assert "Nothing was downloaded" in answer.json()["semantic"]["reason"]
    assert tmp_path.name not in answer.text


def test_api_can_refuse_instead_of_falling_back(tmp_path: Path) -> None:
    raw = yaml.safe_load((CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    raw["on_unavailable"] = "error"
    (tmp_path / "v1.0.0.yaml").write_text(yaml.safe_dump(raw), encoding="utf-8")
    with client_for(semantic_config_dir=tmp_path) as client:
        answer = post(client, mode="semantic_advisory")
        assert answer.status_code == 503
        assert answer.json()["error"]["code"] == "dependency_unavailable"
        assert post(client).status_code == 200


def run_python(code: str) -> Any:
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, encoding="utf-8", check=True,
        cwd=PROJECT_ROOT, env=os.environ | {"ATS_MODEL_CACHE_DIR": str(CACHE)},
    )  # fmt: skip
    return json.loads(done.stdout.strip().splitlines()[-1])


SETUP = f"""
import json, sys
from ats_engine.core.config import Settings
from ats_engine.api.app import create_app
from ats_engine.domain.job import JobDescriptionInput
app = create_app(Settings(_env_file=None, semantic_matching_enabled=True))
service = app.state.matching_service
cv, job = {CV!r}, JobDescriptionInput(text={job(*NEEDS).text!r})
"""


def test_deterministic_requests_import_no_ml_library() -> None:
    code = (
        SETUP + "service.analyze(cv, job)\n"
        "ml = ('torch', 'transformers', 'sentence_transformers', 'sklearn', 'numpy')\n"
        "print(json.dumps([m for m in ml if m in sys.modules]))"
    )
    assert run_python(code) == []


def test_the_engine_never_imports_evaluation_code_or_rejected_models() -> None:
    for path in (PROJECT_ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(?:from|import) (?:evaluation|scripts|tests)\b", text, re.M), (
            path
        )
        assert "CrossEncoder" not in text, path


# ---------------------------------------------------------------------- real inference
@pytest.mark.requires_models
@pytest.mark.skipif(
    not EmbeddingModel(cache=CACHE).folder.is_dir(), reason="all-MiniLM-L6-v2 is not installed"
)
class TestRealModel:
    @pytest.fixture(scope="class")
    @classmethod
    def model(cls) -> EmbeddingModel:
        return EmbeddingModel(cache=CACHE)

    def test_paraphrased_duty_is_found_but_not_confirmed(
        self, make: Make, model: EmbeddingModel
    ) -> None:
        text = JobDescriptionInput(
            text="Engineer\n\nResponsibilities\n- Train new employees on release procedures.\n"
        )
        report = make(model=model).analyze(CV, text, REF, HYBRID)
        assert isinstance(report, HybridMatchReport)
        (row,) = report.semantic.requirements
        assert row.candidates[0].snippet == "Showed new colleagues how releases work."
        assert row.deterministic_status is MatchStatus.INSUFFICIENT_INFORMATION
        assert row.experimental is not None
        assert row.experimental.changed is False

    def test_denial_ranks_first_and_stays_a_contradiction(
        self, make: Make, model: EmbeddingModel
    ) -> None:
        _, semantic = run(make(model=model), CV, "Experience developing REST APIs.")
        first = semantic.requirements[0].candidates[0]
        assert first.semantic_rank == 1
        assert first.state == "deterministic_contradiction"
        assert first.similarity is not None
        assert first.similarity > 0.7

    @pytest.mark.parametrize(("line", "need"), UNSAFE)
    def test_unsafe_texts(
        self, make: Make, model: EmbeddingModel, matching: MatchingService, line: str, need: str
    ) -> None:
        cv = f"Summary\n{line}\n"
        before = [m.status for m in matching.analyze_text(cv, job(need), REF).requirement_matches]
        _, semantic = run(make(model=model), cv, need, mode=HYBRID)
        assert [r.experimental and r.experimental.status for r in semantic.requirements] == before

    def test_token_limit_with_the_real_tokenizer(
        self, matching: MatchingService, model: EmbeddingModel
    ) -> None:
        cv = "Summary\n" + " ".join(f"Maintained warehouse number {n}." for n in range(120)) + "\n"
        got = matching.extraction.extract_cv_text(cv, REF)
        units = evidence_units(ExtractionText.from_plain_text(cv), got, model.offsets, 254, 32)
        assert len(units) > 1
        assert all(len(model.offsets(u.text)) <= 254 for u in units)
        assert all(f"number {n}." in " ".join(u.text for u in units) for n in range(120))

    def test_parallel_requests_agree(self, make: Make, model: EmbeddingModel) -> None:
        service = make(changed(limits={"concurrent_requests": 4}), model)
        got: list[Any] = []
        threads = [
            threading.Thread(target=lambda: got.append(run(service, CV, *NEEDS)[1].requirements))
            for _ in range(4)
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert len(got) == 4
        assert all(g == got[0] for g in got)

    def test_api_with_a_document(self) -> None:
        with client_for(model_cache_dir=CACHE, semantic_matching_enabled=True) as client:
            answer = post(client, mode="semantic_advisory")
            assert client.get("/health/ready").json()["components"]["semantic_matching"][
                "installed"
            ]
        semantic = answer.json()["semantic"]
        assert semantic["status"] == "completed", semantic["reason"]
        assert semantic["model"]["revision"] == "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
        blocks = [c["block_id"] for r in semantic["requirements"] for c in r["candidates"]]
        assert blocks
        assert all(blocks)
        assert "Quillfeather" not in answer.text
        assert str(CACHE).lower() not in answer.text.lower()

    def test_offline_and_without_the_rejected_models(self) -> None:
        code = (
            SETUP
            + """
from scripts.embedding_model import block_network, file_state, network_attempts
block_network()
before = file_state(service.model.cache)
import sentence_transformers
def refuse(*_, **__): raise AssertionError("a pair model was created")
sentence_transformers.CrossEncoder.__init__ = refuse
from ats_engine.domain.semantic import MatchingMode
report = service.analyze(cv, job, None, MatchingMode.SEMANTIC_ADVISORY)
again = service.analyze(cv, job, None, MatchingMode.SEMANTIC_ADVISORY)
print(json.dumps([report.semantic.status, report.semantic.processing.model_loaded_by_this_request,
    again.semantic.processing.model_loaded_by_this_request, network_attempts,
    file_state(service.model.cache) == before]))
"""
        )
        assert run_python(code) == ["completed", True, False, [], True]
