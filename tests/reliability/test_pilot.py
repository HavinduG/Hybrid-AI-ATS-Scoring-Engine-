"""The Step 8.2A matching pilot. Answers in here are made up for the test, in a temporary folder only."""

from __future__ import annotations

import csv
import json
import zipfile
from pathlib import Path

import pytest
import yaml
from evaluation.tools import pilot
from evaluation.tools import review_kit as kit

PILOT = pilot.PILOT


@pytest.fixture(autouse=True)
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(kit, "RESULTS", tmp_path / "results")


def manifest() -> dict:  # type: ignore[type-arg]
    return json.loads((PILOT / "manifest.json").read_text(encoding="utf-8"))


def returned(tmp: Path, name: str, reviewer: str, status: str = "partial", **edit: str) -> Path:
    """A workbook as a reviewer would return it; ``edit`` changes single cells (pilot id -> column=value)."""
    rows = pilot.read_xlsx(PILOT / "ATS_Matching_Pilot_Reviewer_A.xlsx", "Review")
    for r in rows[1:]:
        r[3:6] = [reviewer, status, "high"]
        for spec in [v for k, v in edit.items() if k == r[0]]:
            column, value = spec.split("=", 1)
            r[pilot.COLUMNS.index(column)] = value
    path = tmp / name
    pilot.write_xlsx(path, {"Review": pilot.sheet_xml(rows, [10] * 8, [0] * 8), "Feedback": pilot.sheet_xml(pilot.FEEDBACK, [10, 10], [2, 2])})  # fmt: skip
    return path


def test_the_committed_pilot_is_blank_and_as_documented() -> None:
    m = manifest()
    chosen = m["selection"]
    assert len(chosen) == 30 == sum(pilot.QUOTA.values())
    assert chosen == pilot.select()  # the selection can be repeated
    ids = [c["case_id"] for c in chosen]
    assert len(set(ids)) == 30 and set(pilot.FORCED) <= set(ids) and not set(pilot.EXCLUDED) & set(ids)  # fmt: skip
    labels = yaml.safe_load((pilot.DATASET / "author_labels.yaml").read_text(encoding="utf-8"))
    for kind, n in pilot.QUOTA.items():
        assert sum(labels[i]["kind"] == kind for i in ids) == n
    assert set(m["sheets"]["matching"]["cases"]) == set(ids)
    for file, digest in m["files"].items():
        assert kit.sha((PILOT / file).read_bytes()) == digest
    for reviewer in kit.REVIEWERS:
        rows = pilot.read_xlsx(PILOT / f"ATS_Matching_Pilot_Reviewer_{reviewer}.xlsx", "Review")
        assert rows[0] == pilot.COLUMNS and len(rows) == 31
        assert all(not any(r[3:]) for r in rows[1:])  # every answer cell empty


def test_the_packages_hold_nothing_that_gives_an_answer_away(tmp_path: Path) -> None:
    for reviewer in kit.REVIEWERS:
        package = PILOT / "packages" / f"ATS_Matching_Pilot_Reviewer_{reviewer}.zip"
        assert pilot.leaks(package, manifest()["selection"]) == []
        with zipfile.ZipFile(package) as z:
            assert sorted(z.namelist()) == sorted([f"ATS_Matching_Pilot_Reviewer_{reviewer}.xlsx", "PILOT_REVIEWER_GUIDE.md", "HUMAN_ANNOTATION_RUBRIC.md", "README.txt"])  # fmt: skip
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("author_labels.yaml", "C038:\n  accepted: [partial]\n")
    assert len(pilot.leaks(bad, manifest()["selection"])) >= 3


def test_prepare_never_replaces_a_pilot() -> None:
    with pytest.raises(SystemExit):
        pilot.prepare(PILOT)


def test_import_and_check(tmp_path: Path) -> None:
    out = tmp_path / "subs"
    ok = pilot.import_submission("A", returned(tmp_path, "a.xlsx", "RA-01", P05="more_context_needed=yes"), PILOT, out)  # fmt: skip
    assert ok["status"] == "complete" and ok["answered"] == 30 and ok[pilot.CONTEXT] != []
    with pytest.raises(FileExistsError):  # a second import never overwrites the first
        pilot.import_submission("A", returned(tmp_path, "a2.xlsx", "RA-01"), PILOT, out)
    gap = pilot.import_submission("B", returned(tmp_path, "b.xlsx", "RB-01", P07="reviewer_status="), PILOT, out / "b")  # fmt: skip
    assert gap["status"] == "incomplete" and len(gap["missing"]) == 1  # nothing filled in
    for name, edit in (("bad1", "reviewer_status=maybe"), ("bad2", "cv_evidence=changed"),
                       ("bad3", "more_context_needed=perhaps")):  # fmt: skip
        bad = pilot.import_submission("B", returned(tmp_path, f"{name}.xlsx", "RB-01", P03=edit), PILOT, out / name)  # fmt: skip
        assert bad["status"] == "invalid", name


def test_agreement_adjudication_and_engine_comparison(tmp_path: Path) -> None:
    out = tmp_path / "subs"
    pilot.import_submission("A", returned(tmp_path, "a.xlsx", "RA-01"), PILOT, out)
    pilot.import_submission("B", returned(tmp_path, "b.xlsx", "RB-01", "partial", P01="reviewer_status=confirmed"), PILOT, out)  # fmt: skip
    result = kit.compare("matching", out / "reviewer_A.csv", out / "reviewer_B.csv", "pilot", PILOT)
    assert result["agreement"]["reviewer_status"]["raw_agreement"] == round(29 / 30, 4)
    assert result["cases_to_adjudicate"] == 1
    adjudication = kit.RESULTS / "matching" / "pilot" / "adjudication.csv"
    with pytest.raises(SystemExit):  # the split case has no final answer yet
        kit.evaluate("matching", adjudication, "pilot-eval", PILOT)
    with adjudication.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        if r["final_source"] == "adjudication":  # what an adjudicator would write
            r.update(final_reviewer_status="partial", adjudicator_id="ADJ-01")
    with adjudication.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, rows[0])
        w.writeheader()
        w.writerows(rows)
    evaluation = kit.evaluate("matching", adjudication, "pilot-eval", PILOT)
    assert evaluation["metrics"]["engine_judged_by_reviewer"]["cases"] == 30
