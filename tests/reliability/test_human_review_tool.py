"""The review tool. Labels in here are made up for the test, written to a temporary folder."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import yaml
from evaluation.tools import human_review as tool

MANIFEST = json.loads(tool.MANIFEST.read_text(encoding="utf-8"))
Change = Callable[[list[dict[str, str]]], None]


def sheet(name: str, path: Path, change: Change, delimiter: str = ",") -> Path:
    with (tool.ROOT / tool.SHEETS[name].path).open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    change(rows)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        out = csv.DictWriter(f, rows[0], delimiter=delimiter)
        out.writeheader()
        out.writerows(rows)
    return path


def fill(**values: str) -> Change:
    return lambda rows: [r.update(values) for r in rows] and None


def test_the_blank_sheets_are_unchanged_and_unreviewed() -> None:
    assert tool.build_manifest() == MANIFEST
    assert [len(d["cases"]) for d in MANIFEST.values()] == [82, 90, 60]
    for name, s in tool.SHEETS.items():
        got = tool.evaluate(name, [tool.ROOT / s.path], MANIFEST)
        (review,) = got["reviews"]
        assert review["status"] == "unreviewed"
        assert review["metrics"] is None
        assert len(review["missing_labels"]) == len(MANIFEST[name]["cases"])


def test_blank_sheets_show_no_label_or_prediction() -> None:
    for s in tool.SHEETS.values():
        (header, *_) = tool.read_csv(tool.ROOT / s.path)
        hints = ("author", "expected", "predict", "accepted", "rank", "score", "similarity")
        assert not any(h in column for column in header for h in hints)


def test_a_complete_matching_review(tmp_path: Path) -> None:
    """Filled with the author's first choice: 31 of the engine's 41 confirmations are right.

    Step 4.2 counted 8 false ones, not 10, because it also took the author's second choices.
    """
    labels = yaml.safe_load(
        (tool.ROOT / tool.SHEETS["matching"].references[0]).read_text(encoding="utf-8")
    )

    def copy(rows: list[dict[str, str]]) -> None:
        for r in rows:
            r["reviewer_status"] = labels[r["case_id"]]["accepted"][0].upper() + " "

    path = sheet("matching", tmp_path / "R1.csv", copy, delimiter=";")
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))  # Excel
    (review,) = tool.evaluate("matching", [path], MANIFEST)["reviews"]
    assert review["problems"] == []
    assert review["status"] == "fully_reviewed"
    got = review["metrics"]["engine_judged_by_reviewer"]
    assert (got["confirmed_precision"], got["false_confirmations"]) == (0.7561, 10)
    assert got["confirmation_coverage"] == 0.5
    assert review["metrics"]["author_judged_by_reviewer"]["in_accepted"] == 1.0


def test_an_incomplete_review_is_never_filled_or_called_complete(tmp_path: Path) -> None:
    def some(rows: list[dict[str, str]]) -> None:
        rows[0]["reviewer_status"] = "confirmed"
        rows[1]["reviewer_status"] = "not_evidenced"

    path = sheet("matching", tmp_path / "R1.csv", some)
    (review,) = tool.evaluate("matching", [path], MANIFEST)["reviews"]
    assert review["status"] == "partially_reviewed"
    assert review["reviewed"] == "2/82"
    assert review["scope"] == "reviewed cases only"
    assert review["metrics"]["engine_judged_by_reviewer"]["cases"] == 2
    assert len(review["missing_labels"]) == 80


def broken(kind: str) -> Change:
    def change(rows: list[dict[str, str]]) -> None:
        fill(reviewer_status="confirmed")(rows)
        if kind == "duplicate":
            rows[1].update(rows[0])
        elif kind == "unknown":
            rows[0]["case_id"] = "C999"
        elif kind == "missing":
            rows.pop()
        elif kind == "edited":
            rows[0]["requirement"] += " Really."
        else:
            rows[0]["reviewer_status"] = "yes"

    return change


@pytest.mark.parametrize(
    ("kind", "message"),
    [
        ("duplicate", "2 rows with this id"),
        ("unknown", "unknown case"),
        ("missing", "case is missing"),
        ("edited", "case text was changed"),
        ("value", "not one of"),
    ],
)
def test_bad_sheets_give_no_metrics(tmp_path: Path, kind: str, message: str) -> None:
    path = sheet("matching", tmp_path / "R1.csv", broken(kind))
    (review,) = tool.evaluate("matching", [path], MANIFEST)["reviews"]
    assert review["status"] == "invalid"
    assert review["metrics"] is None
    assert any(message in p for p in review["problems"])
    assert tool.main(["matching", str(path)]) == 1


def test_reviewers_stay_separate(tmp_path: Path) -> None:
    def other(rows: list[dict[str, str]]) -> None:
        fill(reviewer_status="confirmed")(rows)
        rows[0]["reviewer_status"] = "partial"

    files = [
        sheet("matching", tmp_path / "R1.csv", fill(reviewer_status="confirmed")),
        sheet("matching", tmp_path / "R2.csv", other),
    ]
    got = tool.evaluate("matching", files, MANIFEST)
    assert len(got["reviews"]) == 2
    assert got["between_reviewers"][0]["to_adjudicate"] == ["C001"]
    assert got["between_reviewers"][0]["agreement"] == round(81 / 82, 4)
    assert got["consensus"] is None


def test_kappa() -> None:
    a = dict(zip("abcd", ["x", "x", "y", "y"], strict=True))
    b = dict(zip("abcd", ["x", "y", "y", "y"], strict=True))
    assert tool.agreement(a, b)["cohen_kappa"] == 0.5
    assert tool.agreement(dict.fromkeys("ab", "x"), dict.fromkeys("ab", "x"))["cohen_kappa"] is None
    assert tool.agreement({}, a)["agreement"] is None


def test_retrieval_reports_no_recall(tmp_path: Path) -> None:
    path = sheet("retrieval", tmp_path / "R1.csv", fill(human_relevance="supporting"))
    (review,) = tool.evaluate("retrieval", [path], MANIFEST)["reviews"]
    assert review["status"] == "partially_reviewed"  # sufficiency is missing
    assert review["reviewed"] == "0/90"

    def first_case_only(rows: list[dict[str, str]]) -> None:
        for r in rows:
            r["human_relevance"] = "unrelated"
        rows[0].update(human_relevance="supporting", human_evidence_sufficiency="sufficient")

    path = sheet("retrieval", tmp_path / "R2.csv", first_case_only)
    (review,) = tool.evaluate("retrieval", [path], MANIFEST)["reviews"]
    assert review["status"] == "fully_reviewed"
    metrics = review["metrics"]
    assert metrics["recall"] is None
    top = metrics["minilm_top_3_judged_by_reviewer"]
    assert top["requirements_fully_labelled"] == 30
    assert top["supporting_in_top_3"] == round(1 / 30, 4)
    assert top["precision@3"] == round(1 / 90, 4)


def test_nli(tmp_path: Path) -> None:
    labels = fill(reviewer_relationship="neutral", reviewer_requirement_status="partial")
    path = sheet("nli", tmp_path / "R1.csv", labels)
    (review,) = tool.evaluate("nli", [path], MANIFEST)["reviews"]
    assert review["status"] == "fully_reviewed"
    assert review["metrics"]["author_relation_judged_by_reviewer"]["accuracy"] == round(1 / 3, 4)
    assert review["metrics"]["nli_model_judged_by_reviewer"]["cases"] == 60


def test_results_are_never_overwritten(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "OUT", tmp_path)
    arguments: list[Any] = ["matching", "--out", "run1"]
    assert tool.main(arguments) == 0
    with pytest.raises(SystemExit, match="never overwritten"):
        tool.main(arguments)
