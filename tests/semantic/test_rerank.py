"""Reranking with fake models, so that order, limits and fallbacks are exact. No model needed."""

from __future__ import annotations

import math
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, ClassVar

import numpy as np
import pytest
from evaluation.semantic import compare_rerank, run
from evaluation.semantic.model import CrossEncoderModel, EmbeddingModel
from evaluation.semantic.rerank import Limits, Passage, Requirement, Reranker, Result, cv_passages

from ats_engine.core.config import PROJECT_ROOT, get_settings
from ats_engine.core.errors import DependencyUnavailableError

TEXTS = ["alpha", "beta", "gamma", "delta"]
PASSAGES = [
    Passage(f"cv:{n}", t, n * 10, n * 10 + len(t), page=2, section="experience", record="emp-001")
    for n, t in enumerate(TEXTS)
]
SIMILARITY = dict(zip(TEXTS, (0.9, 0.8, 0.7, 0.1), strict=True))


class FakeEmbedder:
    lock: ClassVar = {"model_id": "fake/embedder", "revision": "e1"}

    def encode(self, texts: list[str], _size: int = 16) -> Any:
        """Cosine with a requirement (any other text) is the number in SIMILARITY."""
        return np.array(
            [[s, math.sqrt(1 - s * s)] if (s := SIMILARITY.get(t)) else [1.0, 0.0] for t in texts],
            np.float32,
        )


class FakeScorer:
    lock: ClassVar = {"model_id": "fake/scorer", "revision": "s1"}
    max_tokens = 512

    def __init__(self, logits: dict[str, float] | None = None, tokens: int = 20) -> None:
        self.logits = logits or {"alpha": -3.0, "beta": -5.0, "gamma": 4.0, "delta": 9.0}
        self.tokens = tokens
        self.scored: list[tuple[str, str]] = []

    def pair_tokens(self, pairs: list[tuple[str, str]]) -> list[int]:
        return [self.tokens] * len(pairs)

    def score_unchecked(self, pairs: list[tuple[str, str]], _size: int = 16) -> Any:
        self.scored += pairs
        return np.array([self.logits[e] for _, e in pairs], np.float32)


def go(scorer: Any, limits: Limits, *texts: str, only: Any = None) -> Result:
    requirements = [Requirement(f"R{n}", t) for n, t in enumerate(texts or ("need",), start=1)]
    return Reranker(FakeEmbedder(), scorer, limits).run(requirements, PASSAGES, only)  # type: ignore[arg-type]


def test_reorders_the_pool_and_keeps_everything_traceable() -> None:
    result = go(FakeScorer(), Limits(candidates=3))
    (pool,) = result.candidates
    assert [c.passage.text for c in pool] == ["gamma", "alpha", "beta"]
    assert [(c.rank, c.retrieval_rank) for c in pool] == [(1, 3), (2, 1), (3, 2)]
    best = pool[0]
    assert best.passage is PASSAGES[2]  # id, text, offsets, page, section and record unchanged
    assert best.requirement == Requirement("R1", "need")
    assert best.similarity == pytest.approx(0.7)
    assert best.logit == 4.0
    assert best.relevance == pytest.approx(1 / (1 + math.exp(-4)))
    assert result.models == {"fake/embedder": "e1", "fake/scorer": "s1"}
    assert result.skipped == {}
    assert result.milliseconds["total"] >= result.milliseconds["cross_encoder"]


def test_evidence_outside_the_pool_cannot_come_back() -> None:
    (pool,) = go(FakeScorer(), Limits(candidates=3)).candidates
    assert "delta" not in {c.passage.text for c in pool}  # its logit would be the highest
    assert {c.passage.text for c in pool} == {"alpha", "beta", "gamma"}


def test_equal_logits_keep_the_retrieval_order() -> None:
    logits = {"alpha": 1.00001, "beta": 1.00002, "gamma": 1.0, "delta": 1.0}
    (pool,) = go(FakeScorer(logits), Limits(candidates=4)).candidates
    assert [c.retrieval_rank for c in pool] == [1, 2, 3, 4]


def untouched(result: Result, n: int = 0) -> bool:
    pool = result.candidates[n]
    return [c.rank for c in pool] == [c.retrieval_rank for c in pool] and all(
        c.logit is None and c.relevance is None for c in pool
    )


def test_a_pair_over_the_token_limit_is_never_cut() -> None:
    scorer = FakeScorer(tokens=101)
    result = go(scorer, Limits(candidates=3, pair_tokens=100))
    assert untouched(result)
    assert result.skipped == {"R1": "a pair exceeds 100 tokens"}
    assert scorer.scored == []
    assert untouched(go(FakeScorer(tokens=513), Limits(pair_tokens=9999)))  # the model limit holds


def test_the_pair_limit_is_kept_and_named() -> None:
    scorer = FakeScorer()
    result = go(scorer, Limits(candidates=3, pairs=5), "first", "second")
    assert (result.pairs_scored, len(scorer.scored)) == (3, 3)
    assert not untouched(result, 0)
    assert untouched(result, 1)
    assert result.skipped == {"R2": "over the limit of 5 pairs"}


def test_equal_pairs_are_scored_once() -> None:
    result = go(FakeScorer(), Limits(candidates=3, pairs=3), "same", "same")
    assert result.pairs_scored == 3
    assert result.skipped == {}
    assert result.candidates[1][0].requirement.id == "R2"


def test_the_time_limit_and_a_busy_model_fall_back() -> None:
    assert untouched(go(FakeScorer(), Limits(seconds=1e-9)))
    requirements = [Requirement("R1", "need")]
    reranker = Reranker(FakeEmbedder(), FakeScorer(), Limits(seconds=0.05))  # type: ignore[arg-type]
    with reranker._slots:
        result = reranker.run(requirements, PASSAGES)
    assert untouched(result)
    assert "time limit" in result.skipped["R1"]
    assert not untouched(reranker.run(requirements, PASSAGES))  # the slot is free again


def test_the_slot_is_released_after_an_error() -> None:
    class Broken(FakeScorer):
        def score_unchecked(self, pairs: Any, _size: int = 16) -> Any:
            raise ValueError("broken")

    reranker = Reranker(FakeEmbedder(), Broken(), Limits())  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="broken"):
        reranker.run([Requirement("R1", "need")], PASSAGES)
    assert reranker._slots.acquire(blocking=False)


def test_only_selected_requirements_are_reranked() -> None:
    result = go(FakeScorer(), Limits(candidates=3), "first", "second", only={"R2"})
    assert untouched(result, 0)
    assert not untouched(result, 1)
    assert result.skipped == {"R1": "not selected"}


def test_a_missing_cross_encoder_keeps_the_retrieval_order(tmp_path: Path) -> None:
    result = go(CrossEncoderModel(cache=tmp_path), Limits(candidates=3))
    assert untouched(result)
    assert "install --model ms-marco-MiniLM-L6-v2" in result.skipped["R1"]
    assert list(tmp_path.iterdir()) == []


def test_empty_input_gives_empty_candidates() -> None:
    reranker = Reranker(FakeEmbedder(), FakeScorer(), Limits())  # type: ignore[arg-type]
    assert reranker.run([Requirement("R1", "need")], []).candidates == [[]]
    assert reranker.run([], PASSAGES).candidates == []


@pytest.mark.parametrize(
    "bad",
    [{"candidates": 0}, {"candidates": 21}, {"pairs": 0}, {"batch_size": 0}, {"pair_tokens": 0},
     {"concurrent": 0}, {"seconds": 0}],
)  # fmt: skip
def test_limits_are_validated(bad: dict[str, int]) -> None:
    with pytest.raises(ValueError, match="must be"):
        Limits(**bad)  # type: ignore[arg-type]


def test_passages_carry_section_record_and_offsets() -> None:
    doc = run.read("retrieval")[0]
    profile = run.Rules().service.extraction.extract_cv_text(doc["cv"], run.REF).profile
    passages = {p.text: p for p in cv_passages(doc["cv"], "x", profile)}
    assert all(doc["cv"][p.start : p.end] == p.text for p in passages.values())
    angular = passages["• Built customer portals in Angular."]
    docker = passages["• Packaged every service as a Docker image."]
    assert (angular.section, angular.record) == ("experience", "emp-002")
    assert (docker.section, docker.record) == ("experience", "emp-001")
    denial = passages["No hands-on knowledge of Kubernetes."]
    assert (denial.section, denial.record) == ("summary", None)


def test_model_types_are_not_interchangeable() -> None:
    with pytest.raises(ValueError, match="not 'embedding'"):
        EmbeddingModel("ms-marco-MiniLM-L6-v2")
    with pytest.raises(ValueError, match="not 'cross-encoder'"):
        CrossEncoderModel("all-MiniLM-L6-v2")


def test_a_damaged_cross_encoder_is_named(tmp_path: Path) -> None:
    model = CrossEncoderModel(cache=tmp_path)
    model.folder.mkdir(parents=True)
    (model.folder / "config.json").write_text("{}")
    with pytest.raises(DependencyUnavailableError, match=r"config\.json"):
        model.score([("a", "b")])


def test_neither_the_pipeline_nor_the_application_loads_a_model_by_itself() -> None:
    code = (
        "import sys; from evaluation.semantic import rerank; from evaluation.semantic.model import "
        "get_cross_encoder as g, EmbeddingModel as E; rerank.Reranker(E(), g()); "
        "from ats_engine.api.app import create_app; create_app(); "
        "print([m for m in ('torch', 'sentence_transformers') if m in sys.modules])"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, encoding="utf-8", check=True,
        cwd=PROJECT_ROOT,
    )  # fmt: skip
    assert done.stdout.strip().splitlines()[-1] == "[]"
    assert get_settings().semantic_matching_enabled is False


# ---------------------------------------------------------------------- evaluation
def row(cv: str, supports: list[int], retrieval: list[int], lost: int = 0) -> dict[str, Any]:
    """Supporting passages with their final and retrieval ranks; ``lost`` were not in the pool."""
    ids = [f"s{n}" for n in range(len(supports) + lost)]
    return {
        "set": "s", "cv": cv, "requirement": "r",
        "labels": {"supports": ids, "denies": [], "hard": []},
        "ranks": {"supports": sorted(supports), "denies": [], "hard": []},
        "top": [{"id": i, "rank": a, "retrieval_rank": b, "similarity": 0.5}
                for i, a, b in zip(ids, supports, retrieval, strict=False)],
    }  # fmt: skip


def test_movements_and_pool_recall() -> None:
    rows = [row("a", [1, 7], [6, 2], lost=1), row("b", [3], [3])]
    got = compare_rerank.movements(rows, ("supports",))
    assert got == {"relevant": 4, "in_pool": 3, "omitted": 1, "promoted": 1, "demoted": 1,
                   "unchanged": 1, "into_top_5": 1, "out_of_top_5": 1}  # fmt: skip
    assert compare_rerank.pool_recall(rows, ("supports",)) == pytest.approx((2 / 3 + 1) / 2, 1e-3)


def test_the_interval_resamples_whole_cvs() -> None:
    # Twenty equal requirements of one CV are one observation, not twenty.
    gains = [("a", 1.0)] * 20 + [("b", -1.0)] * 20
    assert compare_rerank.grouped_interval(gains, 7, 2000) == [-1.0, 1.0]


def verdict(after: int, ms: float = 10, mb: float = 10) -> dict[str, Any]:
    rule = compare_rerank.read("criteria") | {"decision_sets": ["s"]}
    base = [row(f"cv{n % 8}", [4], [4]) for n in range(40)]
    denial = {"labels": {"supports": [], "denies": ["d"], "hard": []},
              "ranks": {"supports": [], "denies": [1], "hard": []}}  # fmt: skip
    better = [row(f"cv{n % 8}", [after], [4]) for n in range(40)]
    return compare_rerank.assess(
        [*base, base[0] | denial], [*better, base[0] | denial], rule, ms, mb
    )


def test_adoption_needs_a_gain_at_an_acceptable_cost() -> None:
    assert verdict(1)["passes"]
    assert not verdict(4)["passes"]
    assert not verdict(9)["passes"]
    assert not verdict(1, ms=2001)["passes"]
    assert not verdict(1, mb=2001)["passes"]


def test_the_smallest_good_top_k_wins() -> None:
    def result(ndcg: float, passes: bool = True) -> dict[str, Any]:
        return {"passes": passes, "metrics": [{"metric": "ndcg@5", "after": ndcg}]}

    rule = {"ndcg_slack": 0.02}
    assert compare_rerank.decide({5: result(0.7), 10: result(0.79), 20: result(0.8)}, rule) == 10
    assert compare_rerank.decide({5: result(0.9, False), 10: result(0.8)}, rule) == 10
    assert compare_rerank.decide({5: result(0.9, False)}, rule) is None


def test_existing_results_are_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "old").mkdir()
    monkeypatch.setattr(compare_rerank, "OUT", tmp_path)
    monkeypatch.setattr("sys.argv", ["compare_rerank", "--out", "old"])
    with pytest.raises(SystemExit, match="never overwritten"):
        compare_rerank.main()


def test_step_7_results_are_unchanged() -> None:
    import hashlib

    digest = hashlib.sha256(compare_rerank.STEP7.read_bytes()).hexdigest()
    assert digest == "8b53cf31df7c43278737ada7f743fdfdda240512c1a372ac633fe899e9fed65b"


# ---------------------------------------------------------------------- real model
CACHE = get_settings().model_cache_dir


@pytest.fixture(scope="module")
def scorer() -> CrossEncoderModel:
    return CrossEncoderModel(cache=CACHE)


@pytest.mark.requires_models
@pytest.mark.skipif(
    not (
        CrossEncoderModel(cache=CACHE).folder.is_dir()
        and EmbeddingModel(cache=CACHE).folder.is_dir()
    ),
    reason="MiniLM or the Cross-Encoder is not installed",
)
class TestRealCrossEncoder:
    def test_logits_are_finite_repeatable_and_not_probabilities(
        self, scorer: CrossEncoderModel
    ) -> None:
        pairs = [(a, b) for a, b in compare_rerank.read("smoke").values()]
        logits = scorer.score(pairs)
        assert logits.shape == (len(pairs),)
        assert np.isfinite(logits).all()
        assert logits.min() < 0
        assert logits.max() > 1
        np.testing.assert_allclose(scorer.score(pairs), logits, atol=1e-6)
        np.testing.assert_allclose(scorer.score(pairs, batch_size=1), logits, atol=1e-4)

    def test_relevance_is_not_satisfaction(self, scorer: CrossEncoderModel) -> None:
        """Why a logit must never confirm a requirement: the denial beats the evidence."""
        denial, proof = scorer.score(
            [(r := "Experience building web applications with Angular.",
              "I have no experience building web applications with Angular."),
             (r, "Developed and maintained customer portals in Angular for three years.")]
        )  # fmt: skip
        assert denial > proof

    def test_long_and_empty_pairs_are_refused(self, scorer: CrossEncoderModel) -> None:
        assert scorer.max_tokens == 512
        assert scorer.pair_tokens([("stock", "stock " * 508)]) == [512]
        scorer.score([("stock", "stock " * 508)])
        for pair in (("stock", "stock " * 509), ("stock " * 600, "stock")):
            with pytest.raises(ValueError, match="segment the evidence"):
                scorer.score([pair])
        with pytest.raises(ValueError, match="must not be empty"):
            scorer.score([("stock", " ")])
        assert scorer.score([]).shape == (0,)

    def test_pipeline_on_a_real_cv(self, scorer: CrossEncoderModel) -> None:
        doc = compare_rerank.step7.documents()[0]
        requirements, passages = compare_rerank.inputs(doc)
        embedder = EmbeddingModel(cache=CACHE)
        result = Reranker(embedder, scorer, Limits(candidates=5)).run(requirements, passages)
        plain = Reranker(embedder, scorer, Limits(candidates=5)).run(
            requirements, passages, only=()
        )
        assert result.skipped == {}
        for a, b in zip(result.candidates, plain.candidates, strict=True):
            assert {c.passage.id for c in a} == {c.passage.id for c in b}  # same pool
            assert [c.logit for c in a] == sorted((c.logit for c in a), reverse=True)  # type: ignore[type-var]

    def test_check_command_passes_offline(self) -> None:
        import json
        import os

        done = subprocess.run(
            [sys.executable, "scripts/embedding_model.py", "check", "--model",
             "ms-marco-MiniLM-L6-v2"],
            capture_output=True, encoding="utf-8", check=True, cwd=PROJECT_ROOT,
            env=os.environ | {"ATS_MODEL_CACHE_DIR": str(CACHE)},
        )  # fmt: skip
        out = json.loads(done.stdout)
        assert out["ok"]
        assert out["revision"] == "233902d25c440f23af6f7d6e94d2946bac0bee0a"
        assert out["checks"]["no_network_attempt"]


def test_parallel_requests_share_one_slot() -> None:
    inside, most = 0, 0
    guard = threading.Lock()

    class Counting(FakeScorer):
        def score_unchecked(self, pairs: Any, size: int = 16) -> Any:
            nonlocal inside, most
            with guard:
                inside += 1
                most = max(most, inside)
            try:
                threading.Event().wait(0.02)
                return super().score_unchecked(pairs, size)
            finally:
                with guard:
                    inside -= 1

    reranker = Reranker(FakeEmbedder(), Counting(), Limits())  # type: ignore[arg-type]
    threads = [
        threading.Thread(target=reranker.run, args=([Requirement("R", "n")], PASSAGES))
        for _ in range(4)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert most == 1
