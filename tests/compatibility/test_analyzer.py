"""The report as a whole: unreadable files, grouping, evidence, privacy, fairness, configuration."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.compatibility.config import load_compatibility_config
from ats_engine.compatibility.probe import FileProbe, contrast, probe
from ats_engine.compatibility.registry import RULES
from ats_engine.core.config import ParserIsolation
from ats_engine.core.errors import ConfigurationError, FileTooLargeError, InvalidInputError
from ats_engine.domain.common import MediaType, TextSource
from ats_engine.domain.compatibility import ATSCompatibilityReport, scoring_input
from ats_engine.domain.document import OCRState, OCRStatus
from ats_engine.extraction.text import ExtractionTimeoutError
from tests.compatibility.cases import (
    CASES,
    CONTACT,
    CV,
    PROJECTS,
    docx,
    pdf,
    run_with,
    scanned_cv,
    swap,
    two_columns,
)
from tests.parsing.builders import pdf_bytes, text_at
from tests.parsing.test_ocr import _image
from tests.security_fixtures import security_fixtures

Analyze = Callable[..., ATSCompatibilityReport]
CONFIG_DIR = Path(__file__).resolve().parents[2] / "config" / "compatibility"


def outcomes(report: ATSCompatibilityReport) -> dict[str, str]:
    return {r.rule_id: r.outcome.value for r in report.rules}


def found(report: ATSCompatibilityReport) -> list[str]:
    return [k for k, v in outcomes(report).items() if v in ("warning", "fail")]


# ---------------------------------------------------------------------- files that cannot be read
ERROR_RULES = {
    "empty_document": "FILE-002",
    "unsupported_file_type": "FILE-001",
    "file_content_mismatch": "FILE-001",
    "malformed_document": "FILE-002",
    "password_protected": "FILE-003",
    "resource_limit_exceeded": "FILE-004",
    "page_limit_exceeded": "FILE-004",
}


@pytest.mark.parametrize("fixture", security_fixtures(10 * 1024 * 1024, 50), ids=lambda f: f.name)
def test_hostile_files(analyzer: CompatibilityAnalyzer, analyze: Analyze, fixture: Any) -> None:
    if fixture.expected_error == "parsing_timeout":
        pytest.skip("covered by test_timeout_is_unknown")
    if fixture.expected_error == "file_too_large":
        with pytest.raises(FileTooLargeError):
            analyze(fixture.build(), fixture.filename)
        return
    report = analyze(fixture.build(), fixture.filename)
    result = outcomes(report)
    if fixture.expected_error is None:
        assert report.analysis_status != "unavailable"
        assert result["FILE-006"] == "warning" or result["GRA-004"] == "unknown"
        return
    if fixture.name in ("blank_pdf", "docx_empty_body"):  # opened, but nothing to read
        assert report.analysis_status == "incomplete"
        assert result["TEXT-001"] == "fail"
        return
    assert report.analysis_status == "unavailable"
    assert report.characteristics is None
    assert found(report) == [ERROR_RULES[fixture.expected_error]]
    opening = ("FILE-001", "FILE-002", "FILE-003", "FILE-004")
    assert {v for k, v in result.items() if k not in opening} == {"not_evaluated"}


def test_protected_word_file_is_recognised(analyze: Analyze) -> None:
    package = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600
    package += "EncryptedPackage".encode("utf-16-le") + b"\0" * 400
    assert found(analyze(package, "cv.docx")) == ["FILE-003"]


def test_isolated_worker_gives_the_same_report(analyzer: CompatibilityAnalyzer) -> None:
    settings = analyzer.settings.model_copy(update={"parser_isolation": ParserIsolation.SUBPROCESS})
    isolated = CompatibilityAnalyzer(settings, analyzer.extraction)
    for name, content in (("cv.pdf", pdf()), ("cv.docx", docx(extra=run_with("<w:vanish/>")))):
        a, b = analyzer.analyze_upload(name, content), isolated.analyze_upload(name, content)
        # The parser writes one limitation about in-process parsing; rules are unaffected.
        assert a.deterministic_view() == b.deterministic_view()
    assert list(Path(str(settings.temp_dir)).iterdir()) == []


def test_timeout_is_unknown(analyzer: CompatibilityAnalyzer) -> None:
    settings = analyzer.settings.model_copy(
        update={"parser_isolation": ParserIsolation.SUBPROCESS, "parse_timeout_seconds": 0.05}
    )
    report = CompatibilityAnalyzer(settings, analyzer.extraction).analyze_upload("cv.pdf", pdf())
    assert (report.document_state, report.analysis_status) == ("not_processed", "unavailable")
    assert outcomes(report)["FILE-004"] == "unknown"
    assert report.issues == []


# ---------------------------------------------------------------------- rules on changed documents
def test_rules_that_need_a_parser_failure(analyzer: CompatibilityAnalyzer) -> None:
    """Passages read alternately from both sides, a lost cell and a failed page."""
    document = analyzer.parser.parse_upload("cv.pdf", two_columns(40))
    left = [b for b in document.blocks if b.bbox and b.bbox.x1 < 320 and b.bbox.top > 110]
    right = [b for b in document.blocks if b.bbox and b.bbox.x0 > 280 and b.bbox.top > 110]
    texts = [b for pair in zip(left, right, strict=False) for b in pair]
    if len(texts) < 6:  # the parser joins lines to one paragraph per column
        texts = [
            b.model_copy(update={"block_id": f"{b.block_id}-{i}"})
            for i in range(3)
            for b in (left[-1], right[-1])
        ]
    report = analyzer.analyze_document(document.model_copy(update={"blocks": texts}), FileProbe())
    assert outcomes(report)["ORD-001"] == "fail"

    document = analyzer.parser.parse_upload("cv.docx", CASES_BY_NAME["table"])
    table = document.tables[0]
    cell = table.cells[0].model_copy(update={"text": "Lost text"})
    broken = table.model_copy(update={"cells": [cell, *table.cells[1:]]})
    report = analyzer.analyze_document(
        document.model_copy(update={"tables": [broken]}), FileProbe()
    )
    assert outcomes(report)["TAB-001"] == "fail"


CASES_BY_NAME = {c.name: c.content() for c in CASES if c.name == "table"}


def test_ocr_text_is_a_warning(analyzer: CompatibilityAnalyzer) -> None:
    document = analyzer.parser.parse_upload("cv.pdf", pdf())
    status = OCRStatus(
        state=OCRState.APPLIED,
        engine="scripted",
        pages_requiring_ocr=[1],
        pages_processed=[1],
        mean_confidence=0.9,
    )
    blocks = [b.model_copy(update={"source": TextSource.OCR}) for b in document.blocks]
    report = analyzer.analyze_document(
        document.model_copy(update={"ocr": status, "blocks": blocks}), FileProbe()
    )
    assert outcomes(report)["OCR-001"] == "warning"


def test_ocr_layer_of_a_scan_is_legitimate(analyze: Analyze) -> None:
    def page(c: Any) -> None:
        c.drawImage(_image(595, 842), 0, 0, 595, 842)
        for i, (line, _, _) in enumerate(CV):
            text = c.beginText(60, 760 - i * 20)
            text.setFont("Helvetica", 10)
            text.setTextRenderMode(3)
            text.textLine(line)
            c.drawText(text)

    report = analyze(pdf_bytes(page))
    assert outcomes(report)["HID-001"] == "pass"
    assert outcomes(report)["GRA-001"] == "pass"


# ---------------------------------------------------------------------- report
def test_one_cause_is_one_issue(analyze: Analyze) -> None:
    report = analyze(scanned_cv())
    (issue,) = report.issues
    assert issue.root_cause_id == "scanned_pages"
    assert issue.rule_ids == ["TEXT-001", "TEXT-002"]
    assert {"CON-001", "STR-001", "ORD-001"} <= set(issue.blocked_rule_ids)
    assert len(report.recommendations) == 1
    assert report.analysis_status == "incomplete"
    assert report.uncertainty


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c.rule_id}-{c.name}")
def test_evidence_is_real(analyzer: CompatibilityAnalyzer, case: Any) -> None:
    name, content = f"cv{case.suffix}", case.content()
    report = analyzer.analyze_upload(name, content)
    if report.analysis_status == "unavailable":
        return
    document = analyzer.parser.parse_upload(name, content)
    blocks = {b.block_id for b in document.blocks}
    for result in report.rules:
        assert len(result.evidence) <= 5 and result.evidence_total >= len(result.evidence)
        for e in result.evidence:
            assert e.block_id is None or e.block_id in blocks
            if e.snippet is not None:
                assert e.span is not None
                assert document.normalized_text[e.span.start : e.span.end] == e.snippet


def test_no_contact_details_or_name_in_reports(analyze: Analyze) -> None:
    for case in CASES:
        report = analyze(case.content(), f"cv{case.suffix}")
        text = report.model_dump_json()
        if report.document_id:
            # A hash of the file. Word files get a new one each run, and by chance it can hold
            # "7946", see docs/PHASE7_2_REPORT.md.
            digest = hashlib.sha256(case.content()).hexdigest()
            assert report.document_id == f"doc-{digest[:16]}"
            text = text.replace(report.document_id, "")
        for private in ("alex.example", "7946", "Alex Example"):
            assert private not in text, case.name


def test_no_score_anywhere(analyze: Analyze) -> None:
    def keys(value: Any) -> set[str]:
        if isinstance(value, dict):
            return set(value) | {k for v in value.values() for k in keys(v)}
        return {k for v in value for k in keys(v)} if isinstance(value, list) else set()

    names = keys(analyze(pdf()).model_dump(mode="json"))
    assert {k for k in names if "score" in k or "percent" in k} == {"contains_score"}


def test_phase7_interface(analyze: Analyze) -> None:
    report = analyze(scanned_cv())
    data = scoring_input(report)
    everything = [r.rule_id for r in data.findings]
    everything += data.passed + data.unknown + data.not_evaluated + data.not_applicable
    assert sorted(everything) == sorted(RULES)
    assert data.issues == report.issues
    assert "CON-001" in data.unknown


def test_repeated_analysis_is_identical(analyzer: CompatibilityAnalyzer) -> None:
    for case in CASES[::7]:
        upload = (f"cv{case.suffix}", case.content())
        first, second = analyzer.analyze_upload(*upload), analyzer.analyze_upload(*upload)
        assert first.deterministic_view() == second.deterministic_view()


def test_rule_error_does_not_lose_the_report(
    analyzer: CompatibilityAnalyzer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_: Any) -> Any:
        raise RuntimeError("secret text")

    rule = RULES["TYP-003"]
    monkeypatch.setitem(RULES, "TYP-003", type(rule)(**{**vars(rule), "evaluate": broken}))
    report = analyzer.analyze_upload("cv.pdf", pdf())
    assert outcomes(report)["TYP-003"] == "not_evaluated"
    assert "secret" not in report.model_dump_json()


def test_time_limit(analyzer: CompatibilityAnalyzer) -> None:
    config = analyzer.config
    limits = config.limits.model_copy(update={"timeout_seconds": 1e-9})
    report = analyzer.analyze_upload("cv.pdf", pdf(), config.model_copy(update={"limits": limits}))
    assert {r.message for r in report.rules} == {"The time limit was reached."}
    assert report.coverage.performed == 0


def test_extraction_timeout(
    analyzer: CompatibilityAnalyzer, monkeypatch: pytest.MonkeyPatch
) -> None:
    def slow(_: Any) -> Any:
        raise ExtractionTimeoutError

    monkeypatch.setattr(analyzer.extraction, "extract_cv", slow)
    report = analyzer.analyze_upload("cv.pdf", pdf())
    assert report.analysis_status == "incomplete"
    assert outcomes(report)["CON-001"] == "not_evaluated"
    assert outcomes(report)["ORD-002"] == "pass"


# ---------------------------------------------------------------------- fairness
CHANGES = {
    "name": swap("Alex Example", "Nkechi Oyelaran-Smith"),
    "employer": swap("Northwind Systems", "Fabrikam Research"),
    "institution": swap("University of Examplia", "Examplia Community College"),
    "contact": swap(CONTACT, "Email: sam@example.org | Phone: +1 202 555 0143"),
    "seniority": swap("Junior Developer", "Principal Developer"),
    "years": swap("Mar 2017 - Dec 2019", "Mar 1994 - Dec 2019"),
    "gap": swap("Mar 2017 - Dec 2019", "Mar 2011 - Dec 2012"),
    "qualification": lambda cv: [
        x for x in cv if not x[0].startswith(("BSc", "2013", "Education"))
    ],
}


@pytest.mark.parametrize("change", CHANGES, ids=str)
@pytest.mark.parametrize(("make", "name"), [(pdf, "cv.pdf"), (docx, "cv.docx")])
def test_candidate_facts_do_not_matter(
    analyze: Analyze, change: str, make: Callable[..., bytes], name: str
) -> None:
    edit: Any = CHANGES[change]
    assert outcomes(analyze(make(edit), name)) == outcomes(analyze(make(), name))


def test_graduate_without_employment(analyze: Analyze) -> None:
    def edit(cv: Any) -> Any:
        projects = [(f"- {t}", 10, False) for t in PROJECTS]
        return [*cv[:5], ("Projects", 13, True), *projects, *cv[13:]]

    for make, name in ((pdf, "cv.pdf"), (docx, "cv.docx")):
        report = analyze(make(edit), name)
        assert found(report) == []
        assert report.characteristics is not None
        assert report.characteristics.information["employment"] == "not_detected"


def test_colour_and_photo_do_not_matter(analyze: Analyze) -> None:
    def decorate(c: Any) -> None:
        c.drawImage(_image(80, 100), 480, 700, 80, 100)
        c.setFillColorRGB(0.1, 0.2, 0.6)
        c.rect(0, 0, 595, 12, stroke=0, fill=1)

    assert outcomes(analyze(pdf(extra=decorate))) == outcomes(analyze(pdf()))


def test_other_language_is_not_a_defect(analyze: Analyze) -> None:
    lines = [
        "Alex Example", CONTACT, "Berufserfahrung", "Softwareentwickler bei Nordwind Systeme GmbH",
        "Entwicklung und Pflege der internen Werkzeuge der Firma sowie Beantwortung von Anfragen",
        "Planung der Umstellung aller Akten auf ein neues System und Schulung der Abteilung",
        "Erstellung der monatlichen Zahlen für den Vorstand und Erläuterung der Änderungen",
        "Prüfung der Verträge mit den Lieferanten sowie der Bedingungen der Lieferung",
        "Ausbildung", "Studium der Informatik an der Hochschule Beispielstadt", "Kenntnisse",
        "Python, SQL, Docker, Linux, Git, Deutsch, Englisch, Französisch",
        "Aufbau einer Sammlung alter Rezepte mit einem Rechner für die Mengen",
    ]  # fmt: skip
    report = analyze(pdf(lambda _: [(t, 10, False) for t in lines]))
    assert found(report) == []
    assert outcomes(report)["STR-004"] == "unknown"


# ---------------------------------------------------------------------- configuration
def _config(tmp_path: Path, change: Callable[[dict[str, Any]], None]) -> Path:
    data = yaml.safe_load((CONFIG_DIR / "v1.0.0.yaml").read_text(encoding="utf-8"))
    change(data)
    (tmp_path / "v1.0.0.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    return tmp_path


def _set(*path: str, value: Any) -> Callable[[dict[str, Any]], None]:
    def change(data: dict[str, Any]) -> None:
        for key in path[:-1]:
            data = data[key]
        data[path[-1]] = value

    return change


@pytest.mark.parametrize(
    "change",
    [
        _set("thresholds", "min_english_share", value=2),
        _set("thresholds", "surprise", value=1),
        _set("rules", "XYZ-001", value={}),
        _set("rules", "TEXT-001", "weight", value=10),
        _set("rules", "TEXT-001", "severity", value={}),
        _set("rules", "TEXT-001", "recommendation", value=None),
        _set("config_version", value="9.9.9"),
        _set("calibrated", value=True),
        lambda data: data["rules"].pop("TEXT-001"),
    ],
)
def test_invalid_config_is_rejected(
    tmp_path: Path, change: Callable[[dict[str, Any]], None]
) -> None:
    with pytest.raises(ConfigurationError):
        load_compatibility_config(_config(tmp_path, change), "1.0.0")


def test_unknown_config_versions(analyzer: CompatibilityAnalyzer) -> None:
    for version in ("7.0.0", "../v1.0.0", "latest"):
        with pytest.raises(InvalidInputError):
            analyzer.config_for(version)


def test_disabled_rule_is_reported(analyzer: CompatibilityAnalyzer, tmp_path: Path) -> None:
    folder = _config(tmp_path, _set("rules", "HID-001", "enabled", value=False))
    report = analyzer.analyze_upload("cv.pdf", pdf(), load_compatibility_config(folder, "1.0.0"))
    assert report.coverage.disabled_rules == ["HID-001"]
    assert "HID-001" not in outcomes(report)


def test_every_rule_is_documented() -> None:
    for rule in RULES.values():
        assert rule.description and rule.name and rule.version
    text = (CONFIG_DIR.parents[1] / "docs" / "COMPATIBILITY_RULES.md").read_text(encoding="utf-8")
    assert [r for r in RULES if f"| {r} |" not in text] == []


# ---------------------------------------------------------------------- probe and imports
def test_probe_never_fails(tmp_path: Path) -> None:
    path = tmp_path / "x.pdf"
    path.write_bytes(b"%PDF-1.4 nothing")
    for media in MediaType:
        assert not probe(path, media, 2.0, 4.0).available


def test_contrast() -> None:
    assert contrast((0, 0, 0), (255, 255, 255)) == pytest.approx(21)
    assert contrast((9, 9, 9), (9, 9, 9)) == 1


def test_without_a_probe_hidden_text_is_not_evaluated(analyzer: CompatibilityAnalyzer) -> None:
    document = analyzer.parser.parse_upload("cv.pdf", pdf())
    report = analyzer.analyze_document(document, FileProbe(available=False))
    assert outcomes(report)["HID-001"] == "not_evaluated"


def test_no_machine_learning_is_loaded(tmp_path: Path) -> None:
    (tmp_path / "cv.pdf").write_bytes(pdf())
    code = (
        "import sys, json, pathlib\n"
        "from ats_engine.compatibility.analyzer import CompatibilityAnalyzer\n"
        "from ats_engine.core.config import Settings\n"
        "from ats_engine.extraction.service import ExtractionService\n"
        "s = Settings(_env_file=None, parser_isolation='in_process')\n"
        "CompatibilityAnalyzer(s, ExtractionService(s)).analyze_upload(\n"
        "    'cv.pdf', pathlib.Path(sys.argv[1]).read_bytes())\n"
        "print(json.dumps([m for m in ('torch', 'transformers', 'sentence_transformers',\n"
        "    'ats_engine.matching', 'fastapi') if m in sys.modules]))\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path / "cv.pdf")],
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
    )
    assert json.loads(done.stdout) == []


def test_text_order_of_drawing_does_not_change_other_rules(analyze: Analyze) -> None:
    """Same page, drawn bottom-up: only the stored order differs."""
    shuffled = next(c for c in CASES if c.name == "shuffled").content()
    a, b = outcomes(analyze(pdf())), outcomes(analyze(shuffled))
    assert {k for k in a if a[k] != b[k]} == {"ORD-002"}


def test_text_on_the_page_edge_is_one_finding(analyze: Analyze) -> None:
    report = analyze(pdf(extra=lambda c: text_at(c, 560, 700, "This line leaves the page")))
    assert found(report) == ["LYT-002"]
