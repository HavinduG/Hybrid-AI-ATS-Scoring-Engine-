"""Comparison of models: metrics by hand, shared inputs, output files. Most need no model."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from evaluation.semantic import compare
from evaluation.semantic.compare import MINILM, MPNET, documents, query_metrics, rank

from ats_engine.core.config import PROJECT_ROOT
from ats_engine.core.errors import DependencyUnavailableError


def row(supports: list[int], denies: list[int], hard: list[int], lost: int = 0) -> dict[str, Any]:
    """A ranking where the labelled passages stand at the given ranks; ``lost`` were not found."""
    ranks = {"supports": supports, "denies": denies, "hard": hard}
    labels = {k: [f"{k}{n}" for n in v] for k, v in ranks.items()}
    labels["supports"] += ["lost"] * lost
    return {"set": "s", "cv": "c", "requirement": "r", "ranks": ranks, "labels": labels,
            "top": [{"similarity": 0.5}]}  # fmt: skip


def test_metrics_match_values_worked_out_by_hand() -> None:
    m = query_metrics(row([2, 6], [1], []), ("supports",))
    assert m is not None
    assert m["mrr"] == 0.5
    assert (m["recall@1"], m["recall@3"], m["recall@5"], m["recall@10"]) == (0, 0.5, 0.5, 1)
    assert (m["precision@1"], m["precision@3"], m["precision@5"]) == (0, 1 / 3, 1 / 5)
    ideal = 1 + 1 / math.log2(3)
    assert m["ndcg@5"] == pytest.approx((1 / math.log2(3)) / ideal)
    assert m["ndcg@10"] == pytest.approx((1 / math.log2(3) + 1 / math.log2(7)) / ideal)
    both = query_metrics(row([2, 6], [1], []), ("supports", "denies"))
    assert both is not None
    assert (both["mrr"], both["recall@1"]) == (1, pytest.approx(1 / 3))


def test_lost_and_missing_evidence() -> None:
    lost = query_metrics(row([], [], [], lost=1), ("supports",))
    assert lost is not None
    assert set(lost.values()) == {0.0}
    assert query_metrics(row([], [1], []), ("supports",)) is None  # not eligible, not a zero


def test_hard_negative_failures_name_what_was_outranked() -> None:
    rows = [row([1], [], [2]), row([3], [], [2]), row([], [4], [1]), row([], [], [1]),
            row([], [], [1], lost=1)]  # fmt: skip
    hard = compare.summarize(rows)["hard_negatives"]
    assert (hard["above_support"], hard["compared_with_support"]) == (2, 3)
    assert (hard["above_denial"], hard["compared_with_denial_only"]) == (1, 1)
    assert hard["in_top_1"] == 0.6


def test_ties_keep_the_passage_order() -> None:
    assert rank([0.2, 0.5, 0.5, 0.50000001]) == [1, 2, 3, 0]
    assert rank([0.0, 0.3, 0.0], zero_is_a_miss=True) == [1]


def test_versus_uses_the_tolerance() -> None:
    got = compare.versus([(0.5, 0.4), (0.4, 0.5), (0.5, 0.49)], 0.01)
    assert (got["positive_higher"], got["negative_higher"], got["tie"]) == (1, 1, 1)


def test_cases_are_shared_and_traceable() -> None:
    docs = documents()
    assert docs == documents()
    assert [len(d["passages"]) for d in docs[5:]] == [25] * 3 + [50] * 3 + [100] * 3
    assert sum(len(d["requirements"]) for d in docs if d["set"] == "retrieval_v1") == 43
    sources = {d["id"]: d["cv"] for d in compare.step4.read("retrieval")}
    for d in docs:
        ids = [u["id"] for u in d["passages"]]
        assert len(set(ids)) == len(ids) == len({u["text"] for u in d["passages"]})
        text = sources.get(d["cv"]) or "\n".join(u["text"] for u in d["passages"])
        assert all(text[u["start"] : u["end"]] == u["text"] for u in d["passages"])
        for r in d["requirements"]:
            labelled = [i for k in compare.KINDS for i in r[k]]
            assert set(labelled) <= set(ids)
            assert len(set(labelled)) == len(labelled)  # one label per passage


def test_stress_labels_do_not_depend_on_the_length() -> None:
    def labelled(size: int) -> list[list[str]]:
        out = []
        for d in (d for d in documents() if d["set"] == f"stress_{size}"):
            text = {u["id"]: u["text"] for u in d["passages"]}
            out += [[text[i] for k in compare.KINDS for i in r[k]] for r in d["requirements"]]
        return out

    assert labelled(25) == labelled(50) == labelled(100)


def test_pair_counts_of_the_old_dataset() -> None:
    rows = compare.pair_rows(lambda a, _b: [0.0] * len(a))
    assert len(rows) == 94
    groups = {g: sum(r["group"] == g for r in rows) for g in {r["group"] for r in rows}}
    assert groups["learning_or_limited"] == 1
    assert groups["indirect_contradiction"] == 4
    assert groups["qualification_status"] == 3


def test_tfidf_only_learns_from_the_searched_cv() -> None:
    score = compare.tfidf("tfidf-word")
    assert score(["Kafka"], ["Used Python.", "Baked bread."]).tolist() == [[0.0, 0.0]]
    assert score(["Python"], ["Used Python.", "Baked bread."])[0][0] > 0


def decision(gain: float, ms: float = 10, mb: float = 10) -> dict[str, Any]:
    rule = compare.read("criteria") | {"decision_sets": ["s"]}
    weak = [row([1], [], []) if n % 10 < 10 * (1 - gain) else row([9], [], []) for n in range(50)]
    speed = {m: {"latency_ms": {"medium": {"total": ms}}, "peak_mb": mb} for m in (MINILM, MPNET)}
    return compare.decide({MINILM: weak, MPNET: [row([1], [], [])] * 50}, speed, rule)


def test_selection_needs_a_real_gain_at_an_acceptable_cost() -> None:
    assert decision(0.5)["selected"] == MPNET
    assert decision(0.0)["selected"] == MINILM
    assert decision(0.5, ms=2001)["selected"] == MINILM
    assert decision(0.5, mb=2001)["selected"] == MINILM


def test_a_missing_model_stops_before_any_work(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ATS_MODEL_CACHE_DIR", str(tmp_path / "cache"))
    compare.EmbeddingModel.__init__.__globals__["get_settings"].cache_clear()
    monkeypatch.setattr(compare, "OUT", tmp_path / "out")
    monkeypatch.setattr("sys.argv", ["compare", "--out", "x"])
    with pytest.raises(DependencyUnavailableError, match="install --model"):
        compare.main()
    assert not (tmp_path / "out").exists()


def test_an_existing_result_is_never_overwritten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "old").mkdir()
    monkeypatch.setattr(compare, "OUT", tmp_path)
    monkeypatch.setattr("sys.argv", ["compare", "--out", "old"])
    with pytest.raises(SystemExit, match="never overwritten"):
        compare.main()
    assert list((tmp_path / "old").iterdir()) == []


def sha(path: str) -> str:
    return hashlib.sha256((PROJECT_ROOT / "evaluation" / path).read_bytes()).hexdigest()


def test_historical_results_are_unchanged() -> None:
    old = "benchmarks/semantic_v1/all-MiniLM-L6-v2/results.json"
    assert sha(old) == "3ea4b234839bf83edcf3ef40f135240e3320e1cb63c808276466bd3a831b01d6"
    stored = json.loads((PROJECT_ROOT / "evaluation" / old).read_text(encoding="utf-8"))
    for name, digest in stored["dataset"].items():
        assert sha(f"datasets/semantic_v1/{name}") == digest


def test_long_text_shorter_than_the_limit_is_fully_visible() -> None:
    class Words:
        max_tokens = 1000

        def offsets(self, text: str) -> list[tuple[int, int]]:
            return [m.span() for m in re.finditer(r"\S+", text)]

        def encode(self, texts: list[str]) -> Any:
            return np.ones((len(texts), 1))

        encode_unchecked = encode

    rows = compare.step4.run_long_text(Words())["rows"]  # type: ignore[arg-type]
    assert all(r["needle_seen_by_truncated_input"] for r in rows)
