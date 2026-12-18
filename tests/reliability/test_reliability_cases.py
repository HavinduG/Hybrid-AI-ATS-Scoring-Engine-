"""Synthetic wording cases as regression tests: development, validation, and the exposed
step 4 checks. The held-out file is not a test: its failures are reported, not hidden."""

from __future__ import annotations

import hashlib
import json
from functools import cache
from pathlib import Path

import pytest
import yaml
from evaluation.tools.run_reliability_benchmark import DATA, OUT, Bench, exposed

ROOT = Path(__file__).resolve().parents[2]


@cache
def bench() -> Bench:
    return Bench()


@pytest.mark.parametrize("split", ["dev", "val"])
@pytest.mark.parametrize("part", ["cv", "jd", "years", "match"])
def test_cases(split: str, part: str) -> None:
    b = bench()
    b.rows.clear()
    b.evidence.clear()
    for case in yaml.safe_load((DATA / f"{split}.yaml").read_text(encoding="utf-8"))[part]:
        getattr(b, {"jd": "jd_case"}.get(part, f"{part}_case"))(case)
    assert b.rows
    assert [r for r in b.rows if not r["ok"]] == []
    assert [r for r in b.rows if r.get("denied") not in {None, r.get("got_denied")}] == []
    assert not b.evidence[False]


def test_the_43_step_4_checks_stay_corrected() -> None:
    result = exposed()
    assert result["denial_checks"]["before"]["correct"] == 25  # the original result is unchanged
    # Policy v1.1.0: other people's work is "insufficient information", no longer "not evidenced".
    assert [(c["text"], c["after"]) for c in result["checks"] if not c["ok_after"]] == [
        ("Worked alongside developers who used Kubernetes.", "insufficient_information")
    ]
    assert "negation" not in result["pairs_confirmed"]["after"]


def test_splits_share_no_pattern_group_or_text() -> None:
    seen: dict[str, str] = {}
    for split in ("dev", "val", "test"):
        data = yaml.safe_load((DATA / f"{split}.yaml").read_text(encoding="utf-8"))
        for part, cases in data.items():
            for c in cases:
                text = "|".join(str(c.get(k)) for k in ("text", "cv", "jd", "jd_duty"))
                for key in (f"{part}:{c['group']}", text):
                    assert seen.setdefault(key, split) == split, key


def test_the_first_held_out_result_belongs_to_the_stored_data() -> None:
    first = json.loads((OUT / "test_first_run" / "results.json").read_text(encoding="utf-8"))
    data = (DATA / "test.yaml").read_bytes()
    assert first["dataset_sha256"] == hashlib.sha256(data).hexdigest()
    assert first["human_reviewed"] is False


def test_the_exposed_held_out_cases_have_no_false_confirmation() -> None:
    """test.yaml was exposed by its single Step 4.1 run; since step 4.2 it is regression data."""
    data = yaml.safe_load((DATA / "test.yaml").read_text(encoding="utf-8"))
    b = Bench()
    for case in data["cv"]:
        b.cv_case(case)
    for case in data["match"]:
        b.match_case(case)
    got = b.metrics()
    assert got["false_confirmed"] == 0
    # "No colleague wrote more Python than I did" stays partial: the strength is not stated.
    assert got["positive_preserved"]["correct"] >= 28
    assert got["evidence_valid"]["rate"] == 1.0
