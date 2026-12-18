"""The Step 8.1 review kit. Answers in here are made up for the test, in a temporary folder only."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from pathlib import Path

import pytest
from evaluation.tools import human_review as hr
from evaluation.tools import review_kit as tool

KIT = tool.KIT
Rows = list[dict[str, str]]


@pytest.fixture(scope="module")
def kit(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("kit") / "phase8_1"
    tool.prepare(folder)
    return folder


@pytest.fixture(autouse=True)
def results(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "RESULTS", tmp_path / "results")


def filled(kit: Path, name: str, path: Path, change: Callable[[Rows], None]) -> Path:
    with (kit / name / "reviewer_A.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    change(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, rows[0])
        out.writeheader()
        out.writerows(rows)
    return path


def answer(reviewer: str, **values: str) -> Callable[[Rows], None]:
    def change(rows: Rows) -> None:
        for r in rows:
            r.update(reviewer_id=reviewer, reviewer_confidence="high", **values)

    return change


def test_the_committed_kit_is_blank_and_matches_the_originals() -> None:
    manifest = json.loads((KIT / "manifest.json").read_text(encoding="utf-8"))
    assert {n: len(s["cases"]) for n, s in manifest["sheets"].items()} == {
        "matching": 82, "nli": 60, "retrieval": 90, "compatibility": 280,
    }  # fmt: skip
    assert sum(len(s["cases"]) for s in manifest["sheets"].values()) == 512
    for name, sheet in manifest["sheets"].items():
        assert tool.sha((tool.ROOT / sheet["source"]).read_bytes()) == sheet["source_sha256"]
        for file, digest in sheet["files"].items():
            assert tool.sha((KIT / name / file).read_bytes()) == digest
    assert set(tool.status().values()) == {
        f"incomplete, 0/{n}" for n in (82, 60, 90, 280)
    }  # fmt: skip
    assert not (KIT / "compatibility" / "key.json").exists()


def test_no_column_or_file_gives_the_answer_away() -> None:
    hints = ("author", "expected", "predict", "accepted", "rank", "score", "similarity", "label")
    for name, sheet in tool.SHEETS.items():
        header = (KIT / name / "reviewer_A.csv").read_text(encoding="utf-8-sig").partition("\n")[0]
        assert header.split(",") == sheet.columns
        assert not any(h in c for c in sheet.shown for h in hints)
    names = {p.name for p in (KIT / "compatibility" / "documents").iterdir()}
    assert all(n.startswith("doc-") for n in names)


def test_the_originals_are_still_blank() -> None:
    assert len(tool.originals_blank()) == 4


def test_prepare_never_replaces_a_kit(kit: Path) -> None:
    with pytest.raises(SystemExit, match="never replaced"):
        tool.prepare(kit)


def test_checks_refuse_bad_submissions(kit: Path, tmp_path: Path) -> None:
    def broken(rows: Rows) -> None:
        answer("R1", reviewer_status="confirmed")(rows)
        rows[0]["reviewer_status"] = "maybe"
        rows[1]["cv_evidence"] += " (edited)"
        rows[2]["case_id"] = rows[3]["case_id"]
        rows[4]["reviewer_id"] = "R2"
        rows[5]["reviewer_confidence"] = "very"
        del rows[6]

    got = tool.check("matching", filled(kit, "matching", tmp_path / "x.csv", broken), kit)
    text = "\n".join(got.problems)
    assert got.status == "invalid"
    for part in ("'maybe'", "case text was changed", "2 rows with this id", "case is missing",
                 "more than one reviewer id", "reviewer_confidence is 'very'"):  # fmt: skip
        assert part in text


def test_incomplete_is_refused_and_nothing_is_filled_in(kit: Path, tmp_path: Path) -> None:
    def half(rows: Rows) -> None:
        answer("R1", reviewer_status="confirmed")(rows)
        rows[0]["reviewer_status"] = ""

    a = filled(kit, "matching", tmp_path / "a.csv", half)
    b = filled(kit, "matching", tmp_path / "b.csv", answer("R2", reviewer_status="confirmed"))
    assert tool.check("matching", a, kit).missing == ["C001"]
    with pytest.raises(SystemExit, match="incomplete"):
        tool.compare("matching", a, b, "run", kit)
    assert hr.read_csv(a)[0]["reviewer_status"] == ""


def test_conditional_answers(kit: Path, tmp_path: Path) -> None:
    def rows_for(rows: Rows) -> None:
        answer("R1", human_relevance="unrelated")(rows)
        rows[0].update(human_relevance="supporting")  # needs a sufficiency
        rows[1].update(human_evidence_sufficiency="sufficient")  # not allowed here

    got = tool.check("retrieval", filled(kit, "retrieval", tmp_path / "r.csv", rows_for), kit)
    assert got.status == "invalid"
    assert "R001" in got.missing
    assert any("only for human_relevance = supporting" in p for p in got.problems)


def test_compare_agreement_and_adjudication(kit: Path, tmp_path: Path) -> None:
    def a_answers(rows: Rows) -> None:
        answer("R1", reviewer_status="confirmed")(rows)
        for r in rows[:20]:
            r["reviewer_status"] = "not_evidenced"

    def b_answers(rows: Rows) -> None:
        answer("R2", reviewer_status="confirmed")(rows)
        for r in rows[10:30]:
            r["reviewer_status"] = "not_evidenced"

    a = filled(kit, "matching", tmp_path / "a.csv", a_answers)
    b = filled(kit, "matching", tmp_path / "b.csv", b_answers)
    got = tool.compare("matching", a, b, "run", kit)
    status = got["agreement"]["reviewer_status"]
    # 62 of 82 agree; marginals 20/62 against 20/62
    chance = (20 * 20 + 62 * 62) / 82**2
    assert status["raw_agreement"] == round(62 / 82, 4)
    assert status["cohen_kappa"] == round((62 / 82 - chance) / (1 - chance), 4)
    assert status["weighted_kappa_linear"] == "not ordinal"
    assert status["per_class"]["not_evidenced"]["specific_agreement"] == 0.5  # 2 x 10 of 40 uses
    assert got["cases_to_adjudicate"] == 20
    rows = hr.read_csv(tool.RESULTS / "matching" / "run" / "adjudication.csv")
    open_rows = [r for r in rows if r["final_source"] == "adjudication"]
    assert len(open_rows) == 20
    assert all(not r["final_reviewer_status"] for r in open_rows)
    with pytest.raises(SystemExit, match="never overwritten"):
        tool.compare("matching", a, b, "run", kit)
    with pytest.raises(SystemExit, match="same reviewer id"):
        tool.compare("matching", a, a, "other", kit)


def test_evaluate_needs_every_final_answer(kit: Path, tmp_path: Path) -> None:
    a = filled(kit, "matching", tmp_path / "a.csv", answer("R1", reviewer_status="partial"))
    b = filled(kit, "matching", tmp_path / "b.csv", answer("R2", reviewer_status="confirmed"))
    tool.compare("matching", a, b, "run", kit)
    adjudication = tool.RESULTS / "matching" / "run" / "adjudication.csv"
    with pytest.raises(SystemExit, match="final answer missing"):
        tool.evaluate("matching", adjudication, "eval", kit)

    rows = hr.read_csv(adjudication)
    for r in rows:
        r.update(final_reviewer_status="confirmed", adjudicator_id="R3")
    done = tmp_path / "done.csv"
    with done.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, rows[0])
        out.writeheader()
        out.writerows(rows)
    got = tool.evaluate("matching", done, "eval", kit)["metrics"]["engine_judged_by_reviewer"]
    assert got["cases"] == 82
    assert got["false_confirmations"] == 0
    with pytest.raises(SystemExit, match=r"Step 8\.2"):
        tool.evaluate("compatibility", done, "x", kit)


def test_weighted_kappa_for_ordered_answers() -> None:
    order = ("minor", "major", "blocking")
    assert tool.weighted_kappa(["minor", "major"], ["minor", "major"], order) == 1.0
    near = tool.weighted_kappa(
        ["minor"] * 5 + ["major"] * 5, ["minor"] * 5 + ["blocking"] * 5, order
    )
    far = tool.weighted_kappa(
        ["minor"] * 5 + ["major"] * 5, ["blocking"] * 5 + ["minor"] * 5, order
    )
    assert near is not None and far is not None and near > far


def test_numeric_scores(tmp_path: Path) -> None:
    def sheet(path: Path, reviewer: str, scores: list[tuple[str, str]]) -> Path:
        with path.open("w", encoding="utf-8-sig", newline="") as f:
            out = csv.DictWriter(f, tool.SCORE_COLUMNS)
            out.writeheader()
            for i, (c, j) in enumerate(scores):
                out.writerow({
                    "pair_id": f"P{i}", "reviewer_id": reviewer, "reviewer_confidence": "medium",
                    "compatibility_score": c, "compatibility_abstain_reason": "" if c else "scan",
                    "job_match_score": j, "job_match_abstain_reason": "" if j else "no JD",
                    "requirements_in_job": "8", "requirements_judged": "7",
                    **dict.fromkeys(tool.COMPAT_CATEGORIES, "minor"),
                    **dict.fromkeys(tool.JOB_CATEGORIES, "partly"),
                })  # fmt: skip
        return path

    a = sheet(tmp_path / "a.csv", "R1", [("90", "40"), ("80", "60"), ("", "70"), ("100", "20")])
    b = sheet(tmp_path / "b.csv", "R2", [("85", "50"), ("80", ""), ("70", "60"), ("90", "30")])
    got = tool.score_agreement(a, b, "run")
    assert got["compatibility_score"]["both_scored"] == 3
    assert got["compatibility_score"]["mean_absolute_difference"] == 5.0
    assert got["job_match_score"]["a_abstained"] == 0
    assert got["job_match_score"]["b_abstained"] == 1
    bad = sheet(tmp_path / "c.csv", "R3", [("120", "40")])
    assert any("0 to 100" in p for p in tool.read_scores(bad)[1])
