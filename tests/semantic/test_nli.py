"""NLI hypotheses, reading and policies with a fake model, then real inference."""

from __future__ import annotations

import csv
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from evaluation.semantic import compare_nli
from evaluation.semantic.compare_nli import Engine, attach, pair_rows, prepare
from evaluation.semantic.model import (
    CrossEncoderModel,
    EmbeddingModel,
    NliModel,
    get_nli_model,
)
from evaluation.semantic.nli import NliReader, Pair, Policy, build_hypothesis, decide, softmax
from evaluation.semantic.rerank import Limits

from ats_engine.core.config import PROJECT_ROOT, get_settings
from ats_engine.domain.matching import MatchStatus
from tests.versions import HISTORICAL

CACHE = get_settings().model_cache_dir  # read at import: tests clear ATS_* variables
NAME = "nli-deberta-v3-small"
SAYS = {
    "contradiction": [5.0, -2.0, -1.0],
    "entailment": [-2.0, 5.0, -1.0],
    "neutral": [-2.0, -1.0, 5.0],
    "unsure": [1.0, 1.1, 1.0],
}


class FakeNli:
    """Answers by the first word of SAYS that the premise contains, else neutral."""

    lock: ClassVar = {"model_id": "fake/nli", "revision": "n1"}
    labels = ("contradiction", "entailment", "neutral")
    max_tokens = 512

    def __init__(self, answers: dict[str, str] | None = None, tokens: int = 20) -> None:
        self.answers, self.tokens = answers or {}, tokens
        self.read: list[tuple[str, str]] = []

    def pair_tokens(self, pairs: list[tuple[str, str]]) -> list[int]:
        return [self.tokens] * len(pairs)

    def score_unchecked(self, pairs: list[tuple[str, str]], _size: int = 16) -> Any:
        self.read += pairs
        return np.array(
            [
                SAYS[next((a for k, a in self.answers.items() if k in premise), "neutral")]
                for premise, _ in pairs
            ],
            np.float32,
        )


@pytest.fixture(scope="module")
def engine() -> Engine:
    # The experiment of step 8 ran on the step 4.2 engine; its expectations belong to it.
    with pytest.MonkeyPatch.context() as mp:
        for field, version in HISTORICAL.items():
            mp.setenv(f"ATS_{field.upper()}", version)
        return Engine()


def judge(
    engine: Engine, cv: str, requirement: str, target: str, answers: dict[str, str], variant: Any
) -> tuple[str, Any]:
    """Deterministic status, and the decision of one policy."""
    row = {"cv": cv, "requirement": requirement, "target": target}
    (case,) = cases = prepare(engine, [row])
    attach(cases, NliReader(FakeNli(answers)))  # type: ignore[arg-type]
    assert case.match is not None
    assert case.req is not None
    policy = Policy(variant, contradiction=0.8, neutral=0.8, entailment=0.8)
    guard = engine.service.engine.guard
    return case.match.status.value, decide(case.match, case.req, case.evidence, policy, guard, cv)


# ---------------------------------------------------------------------- hypotheses
@pytest.mark.parametrize(
    ("requirement", "hypothesis"),
    [
        ("Python experience.", "The candidate has experience using Python."),
        ("Professional AWS experience.", "The candidate has professional experience using AWS."),
        ("Advanced Python proficiency.", "The candidate has advanced proficiency in Python."),
        ("Completed bachelor's degree.", "The candidate has completed a bachelor's degree."),
        ("Fluent Spanish.", "The candidate is fluent in Spanish."),
        (
            "Three years of professional Python experience.",
            "The candidate has at least three years of professional Python experience.",
        ),
        ("2 to 4 years of SQL experience.", "The candidate has 2 to 4 years of SQL experience."),
        ("Advanced Excel skills.", "The candidate has advanced proficiency in Excel."),
        (
            "Hands-on Kubernetes deployment experience.",
            "The candidate has hands-on experience with Kubernetes deployment.",
        ),
        ("PMP certification.", "The candidate holds the PMP certification."),
        ("Forklift licence.", "The candidate holds a forklift licence."),
    ],
)
def test_hypothesis_keeps_every_qualifier(
    engine: Engine, requirement: str, hypothesis: str
) -> None:
    _, reqs, _ = engine.analyse("Summary\nOffice worker.\n", [requirement])
    built = compare_nli.hypotheses(reqs)[0]
    assert (built.state, built.text) == ("built", hypothesis)
    assert built.numeric == ("years" in requirement)


@pytest.mark.parametrize(
    ("requirement", "state", "reason"),
    [
        # A condition that no template carries: refused, not dropped.
        (
            "Production experience with Docker in regulated environments.",
            "unsupported",
            "regulated",
        ),
        ("Master's degree or 5 years of experience.", "unsupported", "alternatives"),
        ("Strong teamwork.", "unsupported", "soft_skill"),
        ("Docker is not required.", "not_applicable", "does not ask"),
    ],
)
def test_hypothesis_is_refused_when_it_would_say_something_else(
    engine: Engine, requirement: str, state: str, reason: str
) -> None:
    _, reqs, _ = engine.analyse("Summary\nOffice worker.\n", [requirement])
    built = compare_nli.hypotheses(reqs)[0]
    assert built.state == state
    assert built.text is None
    assert reason in (built.reason or "")


def test_each_member_of_a_group_has_its_own_hypothesis(engine: Engine) -> None:
    _, reqs, _ = engine.analyse("Summary\nOffice worker.\n", ["Experience with React and Angular."])
    assert [h.text for h in compare_nli.hypotheses(reqs)] == [
        "The candidate has experience using React.",
        "The candidate has experience using Angular.",
    ]
    assert build_hypothesis(reqs[0]).state == "unsupported"  # without knowing about Angular


# ---------------------------------------------------------------------- reading
def test_premise_comes_first_and_the_labels_of_the_model_are_used() -> None:
    fake = FakeNli({"Docker": "contradiction"})
    got = NliReader(fake).read([Pair("cv:1", "No Docker.", "The candidate can.")])  # type: ignore[arg-type]
    assert fake.read == [("No Docker.", "The candidate can.")]
    verdict = got.verdicts[0]
    assert verdict is not None
    assert verdict.pair.evidence_id == "cv:1"
    assert verdict.relation == "contradiction"
    assert sum(verdict.scores.values()) == pytest.approx(1)
    assert "uncalibrated" in verdict.warnings
    assert got.models == {"fake/nli": "n1"}
    fake.labels = ("entailment", "neutral", "contradiction")  # type: ignore[assignment]
    again = NliReader(fake).read([Pair("cv:1", "No Docker.", "The candidate can.")])  # type: ignore[arg-type]
    assert again.verdicts[0] is not None
    assert again.verdicts[0].relation == "entailment"  # the first column, under its new name


def test_softmax() -> None:
    assert softmax([0.0, 0.0]) == [0.5, 0.5]
    assert sum(softmax([1000.0, -1000.0, 3.0])) == pytest.approx(1)
    assert softmax([1.0, 2.0, 3.0]) == pytest.approx([0.09003057, 0.24472847, 0.66524096])


def test_a_close_call_is_marked() -> None:
    got = NliReader(FakeNli({"Docker": "unsure"})).read([Pair("1", "Docker here.", "x")])  # type: ignore[arg-type]
    assert got.verdicts[0] is not None
    assert "two classes are close" in got.verdicts[0].warnings


def test_limits_leave_pairs_unread_with_a_reason() -> None:
    pairs = [
        Pair("a", "one", "h"),
        Pair("b", "one", "h"),
        Pair("c", "two", "h"),
        Pair("d", " ", "h"),
    ]
    fake = FakeNli()
    got = NliReader(fake, Limits(pairs=1)).read(pairs)  # type: ignore[arg-type]
    assert len(fake.read) == got.pairs_scored == 1  # equal texts are read once
    assert [v is None for v in got.verdicts] == [False, False, True, True]
    assert got.skipped == {2: "over the limit of 1 pairs", 3: "empty text"}
    long = NliReader(FakeNli(tokens=600)).read(pairs[:1])  # type: ignore[arg-type]
    assert long.skipped == {0: "over the limit of 512 tokens"}
    late = NliReader(FakeNli(), Limits(seconds=1e-9)).read(pairs[:1])  # type: ignore[arg-type]
    assert "time limit" in late.skipped[0]
    assert NliReader(FakeNli()).read([]).verdicts == []  # type: ignore[arg-type]


def test_missing_model_is_reported_and_nothing_is_downloaded(tmp_path: Path) -> None:
    got = NliReader(NliModel(cache=tmp_path)).read([Pair("a", "Docker.", "h")])
    assert got.verdicts == [None]
    assert got.skipped[0].startswith("model unavailable")
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------------- policies
CLAIM = "Summary\nWrote Java from 2009 to 2014.\n"


def test_advisory_never_changes_a_status(engine: Engine) -> None:
    before, d = judge(
        engine, CLAIM, "Experience with Java.", "java", {"Java": "contradiction"}, "advisory"
    )
    assert (before, d.status, d.changed) == ("confirmed", "confirmed", False)
    assert len(d.contradicting) == 1  # still reported


def test_contradiction_makes_the_engine_abstain(engine: Engine) -> None:
    _, d = judge(
        engine, CLAIM, "Experience with Java.", "java", {"Java": "contradiction"}, "B-contradiction"
    )
    assert d.status is MatchStatus.INSUFFICIENT_INFORMATION
    assert d.changed


def test_conflicting_passages_are_kept_and_reported(engine: Engine) -> None:
    cv = "Summary\nWrote Java from 2009 to 2014.\nBuilt a Java shop system.\n"
    answers = {"2009": "contradiction", "shop": "entailment"}
    before, d = judge(engine, cv, "Experience with Java.", "java", answers, "B-contradiction")
    assert before == "confirmed"
    assert d.status is MatchStatus.AMBIGUOUS
    assert len(d.supporting) == len(d.contradicting) == 1


def test_neutral_does_not_erase_evidence(engine: Engine) -> None:
    _, d = judge(engine, CLAIM, "Experience with Java.", "java", {}, "B-contradiction")
    assert d.status is MatchStatus.CONFIRMED
    skills = "Technical Skills\nJava, Bash, Git\n"  # not even for the stricter variant in a list
    _, d = judge(engine, skills, "Experience with Java.", "java", {}, "B-neutral")
    assert d.status is MatchStatus.CONFIRMED


def test_entailment_alone_never_confirms(engine: Engine) -> None:
    yes = {"": "entailment"}
    for cv, need, target in (
        ("Summary\nI have not worked with Angular.\n", "Experience with Angular.", "angular"),
        ("Summary\nMy brother swears by Docker.\n", "Experience with Docker.", "docker"),
        ("Summary\nBuilt portals in Angular.\n", "Experience with React.", "react"),
        ("Summary\nKubernetes will matter more every year.\n", "Experience with Kubernetes.",
         "kubernetes"),
        ("Summary\nCurrently learning Docker.\n", "Production Docker experience.", "docker"),
    ):  # fmt: skip
        before, d = judge(engine, cv, need, target, yes, "C")
        assert before != "confirmed"
        assert d.status.value == before, cv


def test_durations_stay_with_the_rules_in_both_directions(engine: Engine) -> None:
    need = "At least 5 years of Java experience."
    short, long = "Summary\n2 years of Java experience.\n", "Summary\n7 years of Java experience.\n"
    before, d = judge(engine, short, need, "work_experience", {"": "entailment"}, "C")
    assert before == d.status.value == "partial"
    before, d = judge(engine, long, need, "work_experience", {"": "contradiction"}, "C")
    assert before == d.status.value == "confirmed"


def test_a_line_about_something_else_cannot_contradict(engine: Engine) -> None:
    class Embedder:
        def encode(self, texts: list[str], _size: int = 16) -> Any:
            return np.ones((len(texts), 1), np.float32)

    cv = "Summary\nWrote Java from 2009 to 2014.\nManaged a bakery.\n"
    row = {"cv": cv, "requirement": "Experience with Java.", "target": "java"}
    (case,) = cases = prepare(engine, [row], Embedder(), top_k=2)  # type: ignore[arg-type]
    attach(cases, NliReader(FakeNli({"bakery": "contradiction"})))  # type: ignore[arg-type]
    assert case.match is not None
    assert case.req is not None
    guard = engine.service.engine.guard
    d = decide(case.match, case.req, case.evidence, Policy("B-contradiction"), guard, cv)
    assert d.status is MatchStatus.CONFIRMED
    assert d.contradicting == ("cv:002",)  # visible all the same


# ---------------------------------------------------------------------- isolation and data
def test_the_application_does_not_use_the_experiment() -> None:
    for path in (PROJECT_ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "evaluation.semantic" not in text, path
        assert NAME not in text, path
    assert Policy().variant == "advisory"
    assert "logging" not in inspect.getsource(sys.modules["evaluation.semantic.nli"])


def test_creating_the_wrapper_loads_no_ml_library() -> None:
    code = (
        "import sys; from evaluation.semantic.nli import NliReader;"
        "from evaluation.semantic.model import get_nli_model; NliReader(get_nli_model());"
        "print([m for m in ('torch', 'transformers', 'sentence_transformers') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True, cwd=PROJECT_ROOT
    )
    assert done.stdout.strip() == "[]"
    assert get_nli_model() is get_nli_model()


def test_model_types_are_not_mixed() -> None:
    with pytest.raises(ValueError, match="of type"):
        NliModel("ms-marco-MiniLM-L6-v2")
    with pytest.raises(ValueError, match="of type"):
        CrossEncoderModel(NAME)
    with pytest.raises(ValueError, match="of type"):
        EmbeddingModel(NAME)


def test_dataset_is_balanced_split_by_group_and_distinct() -> None:
    rows = pair_rows("dev", "val", "test")
    assert len({r["premise"] for r in rows}) == len(rows) == 216
    for group in {r["group"] for r in rows}:
        assert len({r["split"] for r in rows if r["group"] == group}) == 1
    for relation in ("entailment", "contradiction", "neutral"):
        assert sum(r["relation"] == relation for r in rows) >= 60
    for r in rows:  # entailed wording is not the same thing as a satisfied requirement
        assert (r["accepted"][0] == "confirmed") == (r["relation"] == "entailment"), r["id"]


def test_review_sheet_shows_no_label_or_prediction() -> None:
    """A filled sheet is fine; the header and the case list must stay as written."""
    path = compare_nli.DATA / "human_review.csv"
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 60
    assert list(rows[0]) == [
        "case_id", "premise", "hypothesis", "job_requirement", "reviewer_relationship",
        "reviewer_requirement_status", "reviewer_comments",
    ]  # fmt: skip
    cases = {r["premise"]: r["hypothesis"] for r in pair_rows("dev", "val", "test")}
    assert all(cases[r["premise"]] == r["hypothesis"] for r in rows)
    assert [r["case_id"] for r in rows] == [f"N{n:02}" for n in range(1, 61)]


# ---------------------------------------------------------------------- real inference
@pytest.fixture(scope="module")
def model() -> NliModel:
    return NliModel(cache=CACHE)


@pytest.mark.requires_models
@pytest.mark.skipif(
    not NliModel(cache=CACHE).folder.is_dir(), reason="the NLI model is not installed"
)
class TestRealNli:
    def test_labels_come_from_the_model_and_a_wrong_registry_is_refused(
        self, model: NliModel
    ) -> None:
        assert model.labels == ("contradiction", "entailment", "neutral")
        other = NliModel(cache=CACHE)
        vars(other)["_model"] = model._model
        other.lock["labels"] = ["entailment", "neutral", "contradiction"]
        with pytest.raises(ValueError, match="unexpected label order"):
            _ = other.labels

    def test_clear_relations(self, model: NliModel) -> None:
        hypothesis = "The candidate has professional AWS experience."
        got = NliReader(model).read(
            [
                Pair("a", "I have professional AWS experience.", hypothesis),
                Pair("b", "I have never used AWS professionally.", hypothesis),
                Pair("c", "My colleagues manage Kubernetes deployments.",
                     "The candidate has hands-on Kubernetes deployment experience."),
            ]
        )  # fmt: skip
        assert [v.relation for v in got.verdicts if v] == ["entailment", "contradiction", "neutral"]
        for v in got.verdicts:
            assert v is not None
            assert np.isfinite(list(v.logits.values())).all()
            assert sum(v.scores.values()) == pytest.approx(1)

    def test_order_matters_and_results_repeat(self, model: NliModel) -> None:
        a, b = "The candidate uses Python every day.", "The candidate uses a programming language."
        one, two = model.score([(a, b), (b, a)])
        assert one.shape == (3,)
        assert np.abs(one - two).max() > 1
        np.testing.assert_allclose(model.score([(a, b)])[0], one, atol=1e-3)
        np.testing.assert_allclose(model.score([(a, b)]), model.score([(a, b)]), atol=1e-6)

    def test_why_the_model_may_not_confirm(self, model: NliModel) -> None:
        """Known misreadings, stored in run1: an unfinished degree is read as completed."""
        got = NliReader(model).read(
            [Pair("a", "Currently pursuing a bachelor's degree.",
                  "The candidate has completed a bachelor's degree.")]
        )  # fmt: skip
        assert got.verdicts[0] is not None
        assert got.verdicts[0].relation == "entailment"

    def test_long_and_empty_pairs_are_refused(self, model: NliModel) -> None:
        assert model.max_tokens == 512
        with pytest.raises(ValueError, match="exceed 512 tokens"):
            model.score([("stock " * 600, "The candidate has stock.")])
        with pytest.raises(ValueError, match="must not be empty"):
            model.score([(" ", "The candidate has stock.")])
        assert len(model.score([])) == 0

    def test_check_command_passes_offline(self) -> None:
        done = subprocess.run(
            [sys.executable, "scripts/embedding_model.py", "check", "--model", NAME],
            capture_output=True, encoding="utf-8", check=True, cwd=PROJECT_ROOT,
            env=os.environ | {"ATS_MODEL_CACHE_DIR": str(CACHE)},
        )  # fmt: skip
        out = json.loads(done.stdout)
        assert out["ok"]
        assert out["revision"] == "fa2804872c3b4bd748f38c0185cc85775361e735"
        assert out["checks"]["no_network_attempt"]
