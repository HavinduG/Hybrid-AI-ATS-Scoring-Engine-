"""Can an NLI model stop unsupported confirmations? (Phase 5.0 step 8.1)

Usage, from the project folder, in this order::

    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare_nli calibrate --out NAME
    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare_nli test --out NAME
    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare_nli speed --out NAME
    .\\.venv\\Scripts\\python.exe -m evaluation.semantic.compare_nli report --out NAME

``calibrate`` reads the dev and val splits only and freezes thresholds and policy in
``policy.json``; ``test`` needs that file and runs the held-out split once. Results go to
evaluation/benchmarks/nli_v1/NAME and are never overwritten. Everything runs offline. The
application does not use this module, and no match report is changed. ``review`` writes the empty
review sheet once.
"""

from __future__ import annotations

import argparse
import csv
import itertools
import json
import random
import statistics
import sys
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass, replace
from importlib import import_module
from typing import Any

import numpy as np
import yaml
from evaluation.semantic import compare as step7
from evaluation.semantic import compare_rerank as step8
from evaluation.semantic import run as step4
from evaluation.semantic.compare import MINILM
from evaluation.semantic.model import (
    RELATIONS,
    EmbeddingModel,
    NliModel,
    cosine,
    get_model,
    get_nli_model,
)
from evaluation.semantic.nli import (
    Evidence,
    Hypothesis,
    NliReader,
    Pair,
    Policy,
    Reading,
    Verdict,
    build_hypothesis,
    decide,
    name_spans,
)
from evaluation.semantic.rerank import Limits, Passage, cv_passages
from scripts.embedding_model import (
    block_network,
    drop_file_cache,
    load_cross_encoder,
    memory_mb,
    network_attempts,
)

from ats_engine.core.config import PROJECT_ROOT, Settings
from ats_engine.domain.job import JobDescriptionInput, JobRequirement
from ats_engine.domain.matching import MatchStatus, RequirementMatch
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.semantic.models import load
from ats_engine.semantic.segments import lines

# The scripts in evaluation/tools are not typed; these are the metric and label code of step 4.
metrics: Any = import_module("evaluation.tools.compare_confirmation_policies").metrics
_reliability: Any = import_module("evaluation.tools.run_reliability_benchmark")
CODES, REF = _reliability.CODES, _reliability.REF

Row = dict[str, Any]
DATASETS = PROJECT_ROOT / "evaluation" / "datasets"
DATA = DATASETS / "nli_v1"
OUT = PROJECT_ROOT / "evaluation" / "benchmarks" / "nli_v1"
CHALLENGE = DATASETS / "confirmation_challenge_v1"
STEP42 = (
    PROJECT_ROOT / "evaluation/benchmarks/confirmation_challenge_v1/step42_first_run/results.json"
)
MODULE = "evaluation.semantic.compare_nli"
S = MatchStatus
CODE = {
    "c": "confirmed", "p": "partial", "n": "not_evidenced", "i": "insufficient_information",
    "a": "ambiguous", "r": "related",
}  # fmt: skip
RELATION = {"E": "entailment", "C": "contradiction", "N": "neutral"}
BEFORE = {
    None: "Summary\n",
    "job": "Experience\nOfficer | Example Ltd | Jan 2021 - Present\n• ",
    "skills": "Skills\n",
    "education": "Education\n",
    "certifications": "Certifications\n",
    "languages": "Languages\n",
}
# No limit may be hit in the quality runs, so that every pair is read.
OPEN_LIMITS = Limits(pairs=20_000, seconds=3600)
PAIR_COUNTS = (10, 25, 50, 100, 250, 500)


def read(name: str) -> Any:
    return yaml.safe_load((DATA / f"{name}.yaml").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------- cases
def pair_rows(*splits: str) -> list[Row]:
    """Every labelled pair; README.md explains the defaults that are filled in here."""
    rows = []
    for group in read("pairs"):
        if group["split"] not in splits:
            continue
        for n, (relation, category, statuses, premise, *rest) in enumerate(group["pairs"], 1):
            extra = rest[0] if rest else {}
            accepted = [CODE[c] for c in statuses]
            met = accepted[0] == "confirmed"
            denied = relation == "C"
            rows.append(
                {
                    "id": f"{group['id']}:{n}",
                    "group": group["id"],
                    "split": group["split"],
                    "domain": group["domain"],
                    "kind": category,
                    "target": group["target"],
                    "requirement": group["requirement"],
                    "hypothesis": group["hypothesis"],
                    "premise": premise,
                    "cv": f"{BEFORE[extra.get('in')]}{premise}\n",
                    "relation": RELATION[relation],
                    "accepted": accepted,
                    "evidence": "sufficient" if met else "insufficient",
                    "satisfied": "yes" if met else "no" if denied else "not established",
                    "owner": extra.get("own", "candidate"),
                    "contradiction_scope": extra.get("scope", "full") if denied else None,
                    "limited_to": extra.get("scope"),
                    "number": extra.get("num"),
                    "denied": denied,
                }
            )
    return rows


def challenge_rows() -> list[Row]:
    """The exposed 82 cases of step 4.2 with the labels of the engine's author."""
    labels = yaml.safe_load((CHALLENGE / "author_labels.yaml").read_text(encoding="utf-8"))
    cases = yaml.safe_load((CHALLENGE / "cases.yaml").read_text(encoding="utf-8"))
    return [
        {"id": c["id"], "group": c["id"], "kind": labels[c["id"]]["kind"], "target": c["target"],
         "requirement": c["requirement"], "cv": c["cv"] + "\n",
         "accepted": labels[c["id"]]["accepted"], "number": None,
         "denied": labels[c["id"]]["kind"].endswith("denial")}
        for c in cases
    ]  # fmt: skip


def reliability_rows(engine: Engine) -> list[Row]:
    """The exposed CV statements of step 4.1, all three splits."""
    rows = []
    for split in ("dev", "val", "test"):
        path = DATASETS / "reliability_v1" / f"{split}.yaml"
        for case in yaml.safe_load(path.read_text(encoding="utf-8"))["cv"]:
            for key, code in case["expect"].items():
                skill = engine.service.extraction.taxonomy.get(f"skill:{key}")
                assert skill is not None
                accepted, denied = CODES[code] if isinstance(code, str) else (code, None)
                rows.append(
                    {"id": f"{case['group']}:{key}", "group": case["group"],
                     "kind": case["kind"], "target": key,
                     "requirement": f"Experience with {skill.canonical_name}.",
                     "cv": case.get("cv") or f"Summary\n{case['text']}\n",
                     "accepted": accepted, "number": None, "denied": bool(denied)}
                )  # fmt: skip
    return rows


def with_filler(rows: list[Row]) -> list[Row]:
    """The same cases inside a longer CV: 44 lines about other things, from step 7."""
    *_, common = step7.read("stress")
    filler = "\nInterests\n" + "\n".join(common["shared"]) + "\n"
    return [r | {"cv": r["cv"] + filler} for r in rows]


# ---------------------------------------------------------------------- engine and model
class Engine:
    """The frozen step 4.2 engine, with the extraction results that the experiment needs."""

    def __init__(self) -> None:
        settings = Settings()
        self.service = MatchingService(settings, ExtractionService(settings))
        self.evidence = Counter[bool]()

    def analyse(
        self, cv: str, requirements: Iterable[str]
    ) -> tuple[list[RequirementMatch], list[JobRequirement], list[Passage]]:
        text = "Open position\n\nRequirements\n" + "".join(f"- {r}\n" for r in requirements)
        extraction = self.service.extraction
        candidate = extraction.extract_cv_text(cv, REF)
        job = extraction.extract_job(JobDescriptionInput(text=text), REF)
        report = self.service.engine.match(candidate, job, REF, cv_text=cv, job_text=text)
        for m in report.requirement_matches:
            for e in m.cv_evidence:
                ok = e.span is not None and cv[e.span.start : e.span.end] == e.snippet
                self.evidence[e.valid is True and ok] += 1
        needs = {r.requirement_id: r for r in job.profile.requirements}
        matches = list(report.requirement_matches)
        passages = cv_passages(cv, "cv", candidate.profile)
        return matches, [needs[m.requirement_id] for m in matches], passages


@dataclass
class Case:
    row: Row
    cv: str
    match: RequirementMatch | None
    req: JobRequirement | None
    hypothesis: Hypothesis | None
    evidence: list[Evidence]
    retrieved: int = 0  # passages of the evidence that MiniLM found


def hypotheses(reqs: Sequence[JobRequirement]) -> list[Hypothesis]:
    return [
        build_hypothesis(
            r, [o.original_text for o in reqs if o is not r and o.clause_text == r.clause_text]
        )
        for r in reqs
    ]


def chosen_passages(
    match: RequirementMatch, req: JobRequirement, passages: Sequence[Passage]
) -> list[Evidence]:
    """What the engine used or noted, and every line that names the requirement."""

    def touched(p: Passage, spans: Iterable[Any]) -> bool:
        return any(e.span and e.span.start < p.end and p.start < e.span.end for e in spans)

    out = []
    for p in passages:
        supports, named = touched(p, match.cv_evidence), bool(name_spans(p, req))
        if supports or named or touched(p, match.observations):
            out.append(Evidence(p, None, supports, named))
    return out


def attach(
    cases: list[Case], reader: NliReader, only: frozenset[MatchStatus] | None = None
) -> Reading:
    """Read all evidence of the cases at once and put the verdicts in place."""
    places = [
        (c, i, Pair(e.passage.id, e.passage.text, c.hypothesis.text))
        for c in cases
        if c.match and c.hypothesis and c.hypothesis.text and (not only or c.match.status in only)
        for i, e in enumerate(c.evidence)
    ]
    got = reader.read([p for _, _, p in places])
    for (case, i, _), verdict in zip(places, got.verdicts, strict=True):
        case.evidence[i] = replace(case.evidence[i], verdict=verdict)
    return got


def prepare(
    engine: Engine,
    rows: list[Row],
    embedder: EmbeddingModel | None = None,
    top_k: int = 0,
    every_passage: bool = False,
) -> list[Case]:
    cases = []
    for row in rows:
        matches, reqs, passages = engine.analyse(row["cv"], [row["requirement"]])
        built = hypotheses(reqs)
        want = row["target"]
        at = next(
            (i for i, m in enumerate(matches)
             if want in (m.category, (m.canonical_skill_id or "")[6:])), None,
        )  # fmt: skip
        if at is None:
            cases.append(Case(row, row["cv"], None, None, None, []))
            continue
        match, req = matches[at], reqs[at]
        evidence = chosen_passages(match, req, passages)
        have = {e.passage.id for e in evidence}
        extra: list[Passage] = [p for p in passages if every_passage and p.id not in have]
        if embedder and top_k:
            scores = cosine(
                embedder.encode([row["requirement"].rstrip(".")], 16),
                embedder.encode([p.text for p in passages], 16),
            )[0]
            best = [passages[i] for i in step7.rank(scores)[:top_k]]
            extra = [p for p in best if p.id not in have]
        # Evidence of the engine always stays, also when it is outside the top k.
        evidence += [Evidence(p, None, False, bool(name_spans(p, req))) for p in extra]
        cases.append(Case(row, row["cv"], match, req, built[at], evidence, len(extra)))
    return cases


def decided(engine: Engine, cases: list[Case], policy: Policy) -> list[Row]:
    rows: list[Row] = []
    for c in cases:
        row: Row = {k: c.row.get(k) for k in ("id", "group", "kind", "domain", "accepted", "denied",
                                         "number", "requirement", "cv")}  # fmt: skip
        if c.match is None or c.req is None:
            rows.append(row | {"got": "nothing_extracted", "before": "nothing_extracted"})
            continue
        d = decide(c.match, c.req, c.evidence, policy, engine.service.engine.guard, c.cv)
        rows.append(
            row
            | {
                "before": c.match.status.value,
                "got": d.status.value,
                "reason": d.reason,
                "evidence_valid": all(
                    c.cv[e.passage.start : e.passage.end] == e.passage.text for e in c.evidence
                ),
            }
        )
    return [r | {"ok": r["got"] in r["accepted"]} for r in rows]


def nli_only(cases: list[Case]) -> list[Row]:
    """Diagnostic baseline without any rule: the status that the class names alone suggest."""
    rows = []
    for c in cases:
        said = {e.verdict.relation for e in c.evidence if e.verdict}
        if not said:
            got = "insufficient_information"
        elif {"entailment", "contradiction"} <= said:
            got = "contradiction"
        elif "entailment" in said:
            got = "confirmed"
        else:
            got = "not_evidenced" if "contradiction" in said else "insufficient_information"
        rows.append(
            {k: c.row.get(k) for k in ("id", "group", "kind", "domain", "accepted", "denied",
                                       "number")}
            | {"before": c.match.status.value if c.match else "nothing_extracted", "got": got,
               "ok": got in c.row["accepted"]}
        )  # fmt: skip
    return rows


# ---------------------------------------------------------------------- metrics
def relation_metrics(rows: list[Row]) -> Row:
    """Pair-level NLI quality. It says nothing about the accuracy of the ATS."""
    table = {g: {p: 0 for p in RELATIONS} for g in RELATIONS}
    for r in rows:
        table[r["relation"]][r["predicted"]] += 1
    per: dict[str, Row] = {}
    for c in RELATIONS:
        hit, said = table[c][c], sum(table[g][c] for g in RELATIONS)
        n = sum(table[c].values())
        precision, recall = hit / said if said else 0.0, hit / n if n else 0.0
        f1 = 2 * precision * recall / (precision + recall) if hit else 0.0
        per[c] = {"precision": precision, "recall": recall, "f1": f1, "n": n}
    other = [r for r in rows if r["relation"] != "entailment"]
    return {
        "n": len(rows),
        "accuracy": statistics.mean(r["relation"] == r["predicted"] for r in rows),
        **{f"macro_{k}": statistics.mean(p[k] for p in per.values())
           for k in ("precision", "recall", "f1")},
        "per_class": per,
        "confusion": table,
        "entailment_false_positive_rate": (
            statistics.mean(r["predicted"] == "entailment" for r in other) if other else None
        ),
    }  # fmt: skip


def by(rows: list[Row], key: str) -> Row:
    return {
        str(v): {"n": len(part), "correct": sum(r["relation"] == r["predicted"] for r in part)}
        for v in dict.fromkeys(r[key] for r in rows)
        for part in [[r for r in rows if r[key] == v]]
    }


def status_metrics(rows: list[Row]) -> Row:
    """Requirement level, with the metric code of step 4.2 and the changes of the policy."""
    out: Row = metrics(rows)
    lost = [r for r in rows if r["before"] == "confirmed" != r["got"]]
    gained = [r for r in rows if r["got"] == "confirmed" != r["before"]]
    denial_said = [r for r in rows if r["got"] in {"not_evidenced", "contradiction"}]
    denials = [r for r in rows if r["denied"]]
    caught = sum(r["denied"] for r in denial_said)
    return out | {
        "false_confirmations_stopped": sum("confirmed" not in r["accepted"] for r in lost),
        "right_confirmations_lost": [r["id"] for r in lost if "confirmed" in r["accepted"]],
        "right_confirmations_added": [r["id"] for r in gained if "confirmed" in r["accepted"]],
        "false_confirmations_added": [r["id"] for r in gained if "confirmed" not in r["accepted"]],
        "numeric_violations": [r["id"] for r in gained if r["number"] == "short"],
        "denial_precision": round(caught / len(denial_said), 4) if denial_said else None,
        "denial_recall": round(caught / len(denials), 4) if denials else None,
        "false_confirmed_ids": [
            r["id"] for r in rows if r["got"] == "confirmed" and "confirmed" not in r["accepted"]
        ],
    }


def classify(reader: NliReader, rows: list[Row]) -> list[Row]:
    """One prediction per labelled pair, with the hypothesis written by the author."""
    got = reader.read([Pair(r["id"], r["premise"], r["hypothesis"]) for r in rows])
    assert not got.skipped, got.skipped
    out = []
    for r, v in zip(rows, got.verdicts, strict=True):
        assert v is not None
        out.append(r | {"predicted": v.relation, "margin": round(v.margin, 4)} | shown(v))
    return out


def shown(v: Verdict | None) -> Row:
    if v is None:
        return {"logits": None, "scores": None}
    return {
        "logits": {k: round(x, 3) for k, x in v.logits.items()},
        "scores": {k: round(x, 4) for k, x in v.scores.items()},
        "warnings": list(v.warnings),
    }


def confidence(rows: list[Row]) -> Row:
    """Is a high score a reason to trust the class? Precision and coverage by threshold."""
    out: Row = {}
    for c in RELATIONS:
        out[c] = []
        for t in (0.0, 0.5, 0.7, 0.8, 0.9, 0.95, 0.99):
            said = [r for r in rows if r["predicted"] == c and r["scores"][c] >= t]
            right = sum(r["relation"] == c for r in said)
            out[c].append(
                {"threshold": t, "predicted": len(said), "correct": right,
                 "precision": round(right / len(said), 4) if said else None,
                 "coverage": round(len(said) / len(rows), 4)}
            )  # fmt: skip
    bins = [(0.0, 0.2), (0.2, 0.5), (0.5, 0.8), (0.8, 0.95), (0.95, 1.01)]
    out["margin"] = [
        {"from": a, "to": min(b, 1.0), "n": len(part),
         "correct": sum(r["relation"] == r["predicted"] for r in part)}
        for a, b in bins
        for part in [[r for r in rows if a <= r["margin"] < b]]
    ]  # fmt: skip
    return out


# ---------------------------------------------------------------------- calibration
def preference(m: Row, p: Policy) -> tuple[float, ...]:
    """criteria.yaml: fewest errors, then fewest lost confirmations, then least interference."""
    lost = len(m["right_confirmations_lost"])
    wrong = m["false_confirmed"] + lost
    return (wrong, lost, -p.contradiction, -p.neutral, -p.entailment, -p.margin)


def grid(variant: Any, g: Row) -> list[Policy]:
    """Thresholds that a variant does not use stay at the highest value."""
    top = {k: [max(v)] for k, v in g.items()}
    used = {"B-contradiction": ("contradiction", "margin"),
            "B-neutral": ("contradiction", "neutral", "margin"),
            "C": ("contradiction", "neutral", "entailment", "margin")}[variant]  # fmt: skip
    values = top | {k: g[k] for k in used}
    return [Policy(variant, **dict(zip(values, v, strict=True)))
            for v in itertools.product(*values.values())]  # fmt: skip


def calibrate() -> dict[str, Row]:
    rule = read("criteria")
    engine, reader = Engine(), NliReader(get_nli_model(), OPEN_LIMITS)
    rows = {s: pair_rows(s) for s in ("dev", "val")}
    cases = {s: prepare(engine, rows[s]) for s in rows}
    for c in cases.values():
        attach(c, reader)
    baseline = {s: status_metrics(decided(engine, cases[s], Policy())) for s in cases}
    best: dict[str, Row] = {}
    for variant in rule["policy_variants"]:
        tried = [
            (status_metrics(decided(engine, cases["dev"], p)), p)
            for p in grid(variant, rule["grid"])
        ]
        tried.sort(key=lambda x: preference(*x))
        m, p = tried[0]
        best[variant] = {
            "policy": thresholds(p),
            "dev": m,
            "val": status_metrics(decided(engine, cases["val"], p)),
            "dev_errors_over_the_grid": sorted(
                {x["false_confirmed"] + len(x["right_confirmations_lost"]) for x, _ in tried}
            ),
        }
    # Ties keep the order of criteria.yaml, which starts with the variant that does least.
    chosen = min(best, key=lambda v: preference(best[v]["val"], Policy())[:2])
    pairs = classify(reader, rows["dev"] + rows["val"])
    return {
        "policy": {"variant": chosen, **best[chosen]["policy"],
                   "frozen_before_test": True, "selected_on": "dev (thresholds), val (variant)"},
        "calibration": {
            "baseline": baseline,
            "variants": best,
            "chosen": chosen,
            "pairs": {s: relation_metrics([r for r in pairs if r["split"] == s]) for s in rows},
            "confidence_dev_and_val": confidence(pairs),
            "rows": pairs,
            "cases": {s: case_rows(engine, cases[s], Policy()) for s in cases},
        },
    }  # fmt: skip


def thresholds(p: Policy) -> Row:
    return {k: v for k, v in asdict(p).items() if k not in {"variant", "only"}}


def case_rows(engine: Engine, cases: list[Case], policy: Policy) -> list[Row]:
    """Decisions with everything that was read for them."""
    return [
        {k: v for k, v in row.items() if k != "cv"}
        | {
            "hypothesis": asdict(c.hypothesis) if c.hypothesis else None,
            "evidence": [
                {"id": e.passage.id, "premise": e.passage.text, "section": e.passage.section,
                 "supports": e.supports, "named": e.named,
                 "relation": e.verdict.relation if e.verdict else None, **shown(e.verdict)}
                for e in c.evidence
                # the 44 filler lines of the long CVs are only counted
                if e.supports or e.named or len(c.evidence) < 8
            ],
            "passages_read": sum(e.verdict is not None for e in c.evidence),
        }
        for row, c in zip(decided(engine, cases, policy), cases, strict=True)
    ]  # fmt: skip


# ---------------------------------------------------------------------- held-out test
def precision_interval(rows: list[Row], seed: int, samples: int) -> list[float]:
    """95% interval of the gain in confirmed precision (points), resampling whole groups."""
    groups = list(dict.fromkeys(r["group"] for r in rows))
    counts = np.zeros((len(groups), 4))  # right and false, after and before
    for r in rows:
        g, right = groups.index(r["group"]), r["accepted"][0] == "confirmed"
        for at, status in ((0, r["got"]), (2, r["before"])):
            if status == "confirmed" and (right or "confirmed" not in r["accepted"]):
                counts[g, at + (not right)] += 1
    picks = np.random.default_rng(seed).integers(0, len(groups), (samples, len(groups)))
    a, b, c, d = counts[picks].sum(axis=1).T
    with np.errstate(invalid="ignore"):
        gain = 100 * (a / (a + b) - c / (c + d))
    low, high = np.nanpercentile(gain, [2.5, 97.5])
    return [round(float(low), 2), round(float(high), 2)]


def test(frozen: Row) -> Row:
    rule = read("criteria")
    policy = Policy(**{k: frozen[k] for k in ("variant", *rule["grid"])})
    engine, model, embedder = Engine(), get_nli_model(), get_model(MINILM)
    reader = NliReader(model, OPEN_LIMITS)
    reader.read([Pair("warm-up", "Managed a bakery.", "The candidate can bake.")])  # loads it
    rows = pair_rows("test")
    out: Row = {"policy": frozen, "strategies": {}}

    def record(name: str, cases: list[Case], used: Policy | None, read_: Reading | None) -> None:
        found = decided(engine, cases, used) if used else nli_only(cases)
        out["strategies"][name] = {
            "metrics": status_metrics(found),
            "precision_gain_95_interval": precision_interval(found, **rule["bootstrap"]),
            "pairs": read_.pairs_scored if read_ else 0,
            "nli_ms": read_.milliseconds if read_ else 0.0,
            "evidence_valid": all(r.get("evidence_valid", True) for r in found),
            "rows": [{k: v for k, v in r.items() if k != "cv"} for r in found],
        }

    short = prepare(engine, rows)
    record("A engine (step 4.2)", short, Policy(), None)
    got = attach(short, reader)
    record("C engine + NLI, advisory", short, Policy(), got)
    for variant, p in calibrated(out["policy"]).items():
        record(f"C engine + NLI, {variant}", short, p, got)
    out["cases"] = case_rows(engine, short, policy)
    every = prepare(engine, rows, every_passage=True)
    record("B NLI only", every, None, attach(every, reader))

    for name, only in SELECTIVE.items():
        fresh = prepare(engine, rows)
        record(f"selective: {name}", fresh, replace(policy, only=only), attach(fresh, reader, only))

    long = with_filler(rows)
    base = prepare(engine, long)
    record("A engine, long CV", base, Policy(), None)
    record("C engine + NLI, long CV", base, policy, attach(base, reader))
    for k in rule["retrieval_top_k"]:
        cases = prepare(engine, long, embedder, k)
        name = f"D MiniLM top {k} + NLI, long CV"
        record(name, cases, policy, attach(cases, reader))
        out["strategies"][name]["retrieval"] = coverage(rows, cases, k, embedder)

    out["pairs"] = classify(reader, rows)
    out["regression"] = regression(engine, reader, policy)
    out["older_pairs"] = older_pairs(engine, reader)
    smoke = [(p, h, want) for p, h, want in read("smoke")]
    verdicts = reader.read([Pair(str(i), p, h) for i, (p, h, _) in enumerate(smoke)]).verdicts
    out["smoke"] = [
        {"premise": p, "hypothesis": h, "expected": want,
         "predicted": v.relation if v else None, **shown(v)}
        for (p, h, want), v in zip(smoke, verdicts, strict=True)
    ]  # fmt: skip
    out["engine_evidence"] = {"valid": engine.evidence[True], "total": engine.evidence.total()}
    out["labels"] = list(model.labels)
    out["revisions"] = {m.lock["model_id"]: m.lock["revision"] for m in (model, embedder)}
    out["network_attempts"] = list(network_attempts)
    return out


SELECTIVE: dict[str, frozenset[MatchStatus]] = {
    "confirmed only": frozenset({S.CONFIRMED}),
    "unresolved only": frozenset({S.INSUFFICIENT_INFORMATION, S.NOT_EVIDENCED, S.AMBIGUOUS}),
}


def calibrated(frozen: Row) -> dict[str, Policy]:
    """The best policy of every variant, as calibration stored them; the frozen one included."""
    return {v: Policy(v, **p) for v, p in frozen["variants"].items()}


def coverage(rows: list[Row], cases: list[Case], k: int, embedder: EmbeddingModel) -> Row:
    """Is the labelled line among the MiniLM top k, before the engine's own lines are added?"""
    hits = []
    for r, c in zip(rows, cases, strict=True):
        units = [p for p in (c.cv[a:b] for a, b in lines(c.cv)) if p]
        wanted = next(i for i, t in enumerate(units) if r["premise"] in t)
        scores = cosine(embedder.encode([r["requirement"].rstrip(".")]), embedder.encode(units))
        hits.append(wanted in step7.rank(scores[0])[:k])
    about = [h for h, r in zip(hits, rows, strict=True) if r["kind"] != "related_skill"]
    contra = [
        sum(e.verdict is not None and e.verdict.relation == "contradiction"
            for e in c.evidence if not e.named and not e.supports)
        for c in cases
    ]  # fmt: skip
    return {
        "labelled_line_in_top_k": round(statistics.mean(about), 4),
        "unrelated_lines_called_contradiction": sum(contra),
        "unrelated_lines_read": sum(
            e.verdict is not None and not e.named and not e.supports
            for c in cases
            for e in c.evidence
        ),
    }


def regression(engine: Engine, reader: NliReader, policy: Policy) -> Row:
    """Exposed cases of earlier steps: a check for damage, not an independent measurement."""
    stored = {r["id"]: r["got"] for r in json.loads(STEP42.read_text(encoding="utf-8"))["rows"]}
    out = {}
    for name, rows in (
        ("challenge_82", challenge_rows()),
        ("reliability_v1", reliability_rows(engine)),
    ):
        cases = prepare(engine, rows)
        attach(cases, reader)
        before, after = (decided(engine, cases, p) for p in (Policy(), policy))
        if name == "challenge_82":
            assert {r["id"]: r["got"] for r in before} == stored, "the engine has changed"
        detail = case_rows(engine, cases, policy)
        out[name] = {
            "before": status_metrics(before),
            "after": status_metrics(after),
            "rows": [
                r for r in detail
                if r["got"] != r["before"] or not r["ok"]
            ],
        }  # fmt: skip
    return out


def older_pairs(engine: Engine, reader: NliReader) -> list[Row]:
    """Matched pairs of steps 4 and 7: does the satisfying text entail, and the other one not?"""
    rows: list[Row] = [
        {"source": "step 7", "group": kind, "requirement": c[1], "good": c[2], "bad": c[3]}
        for kind, cases in step7.read("contrast").items()
        for c in cases
    ]
    pairs = step4.read("pairs")
    rows += [
        {"source": "step 4", "group": g, "requirement": c[2], "good": c[4], "bad": c[3]}
        for g in ("negation", "numerical")
        for c in pairs[g]
    ]
    for r in rows:
        _, reqs, _ = engine.analyse("Summary\nOffice worker.\n", [r["requirement"] + "."])
        built = [h for h in hypotheses(reqs) if h.text]
        r["template"] = len(built) == 1
        r["hypothesis"] = built[0].text if r["template"] else plain_hypothesis(r["requirement"])
    got = reader.read(
        [Pair("", r[side], r["hypothesis"]) for r in rows for side in ("good", "bad")]
    )
    verdicts = iter(got.verdicts)
    for r in rows:
        for side in ("good", "bad"):
            v = next(verdicts)
            r[f"{side}_relation"] = v.relation if v else None
            r[f"{side}_scores"] = shown(v)["scores"]
    return rows


def plain_hypothesis(requirement: str) -> str:
    """For old requirement phrases that no template covers. Diagnosis only."""
    text = requirement if requirement[1:2].isupper() else requirement[0].lower() + requirement[1:]
    has = any(w in text for w in ("experience", "skills", "degree", "certification", "licence"))
    return f"The candidate has {text}." if has else f"The candidate has experience with {text}."


# ---------------------------------------------------------------------- speed
def speed_alone() -> Row:
    texts = pair_rows("dev", "val", "test")
    hyps = list(dict.fromkeys(r["hypothesis"] for r in texts))
    pairs = [(r["premise"], h) for h in hyps[:3] for r in texts]
    return step8.performance_alone(NliModel(), pairs, PAIR_COUNTS, repeats=3)


def speed_together() -> Row:
    """Engine, MiniLM and NLI model in one process on three sizes of CV and job."""
    state = step7.machine()
    memory: Row = {"start": memory_mb()}
    embedder, model = EmbeddingModel(MINILM), NliModel()
    for m in (embedder, model):
        m.verify()
    out: Row = {"import_ms": step8.timed(step8.import_libraries)}
    for m in (embedder, model):
        drop_file_cache((m.folder / "model.safetensors").resolve())
    memory["imported"] = memory_mb()
    engine = Engine()

    def load_embedder() -> None:
        vars(embedder)["_model"] = load(embedder.lock, embedder.cache)

    def load_nli() -> None:
        vars(model)["_model"] = load_cross_encoder(model.lock, model.cache)

    out["load_minilm_ms"] = step8.timed(load_embedder)
    memory["minilm_loaded"] = memory_mb()
    out["load_nli_ms"] = step8.timed(load_nli)
    memory["both_loaded"] = memory_mb()
    reader = NliReader(model, Limits(pairs=2000, seconds=600))
    rows = pair_rows("dev", "val", "test")
    needs = list(dict.fromkeys(r["requirement"] for r in rows))
    # The first line of every group, then the second, ...: all requirements are touched early.
    texts = [r["premise"] for n in range(1, 5) for r in rows if r["id"].endswith(f":{n}")]

    def request(workload: str, mode: str) -> Row:
        size, wanted = step7.WORKLOADS[workload]
        cv = "Summary\n" + "\n".join(texts[:size]) + "\n"
        start = last = time.perf_counter()
        stages: Row = {}

        def lap(stage: str) -> None:
            nonlocal last
            now = time.perf_counter()
            stages[stage], last = (now - last) * 1000, now

        matches, reqs, passages = engine.analyse(cv, needs[:wanted])
        lap("engine")
        cases = [
            Case({}, cv, m, r, h, chosen_passages(m, r, passages))
            for m, r, h in zip(matches, reqs, hypotheses(reqs), strict=True)
        ]
        lap("hypotheses")
        if mode.startswith("top"):
            evidence = embedder.encode([p.text for p in passages], 16)
            matrix = cosine(
                embedder.encode([c.req.clause_text for c in cases if c.req], 16), evidence
            )
            for case, scores in zip(cases, matrix, strict=True):
                have = {e.passage.id for e in case.evidence}
                best = [passages[i] for i in step7.rank(scores)[: int(mode[4:])]]
                case.evidence += [Evidence(p, None, False, False) for p in best if p.id not in have]
            lap("minilm")
        scored = 0
        if mode != "engine":
            got = attach(cases, reader, frozenset({S.CONFIRMED}) if mode == "confirmed" else None)
            assert not got.skipped, got.skipped
            scored = got.pairs_scored
            lap("nli")
            for c in cases:
                assert c.match is not None
                assert c.req is not None
                decide(c.match, c.req, c.evidence, Policy("C"), engine.service.engine.guard, cv)
            lap("policy")
        return stages | {"total": (last - start) * 1000, "pairs": scored}

    out["first_small_request_ms"] = request("small", "top 10")["total"]
    out["cold_start_ms"] = sum(
        out[k] for k in ("import_ms", "load_minilm_ms", "load_nli_ms", "first_small_request_ms")
    )
    latency: Row = {}
    for workload in step7.WORKLOADS:
        for mode in ("engine", "confirmed", "named", "top 5", "top 10", "top 20"):
            runs = [request(workload, mode) for _ in range(3)]
            latency.setdefault(workload, {})[mode] = step7.middle(runs) | {
                "max_total": max(r["total"] for r in runs)
            }
            memory[f"after {workload}, {mode}"] = memory_mb()
    memory["end"] = memory_mb()
    return out | {
        "machine": state, "latency": latency, "memory_mb": memory,
        "network_attempts": list(network_attempts),
    }  # fmt: skip


# ---------------------------------------------------------------------- decision and output
def assess(strategy: Row, base: Row, regress: Row, rule: Row, ms: float, peak: float) -> Row:
    """criteria.yaml, which was written before the model was downloaded."""
    a, b = strategy["metrics"], base["metrics"]
    stopped = 1 - a["false_confirmed"] / b["false_confirmed"] if b["false_confirmed"] else 0.0
    checks = {
        "precision_gain": a["confirmed_precision"] - b["confirmed_precision"]
        >= rule["min_precision_gain_points"],
        "fewer_false_confirmations": stopped >= rule["min_false_confirmation_reduction"],
        "recall_kept": b["confirmed_recall"] - a["confirmed_recall"]
        <= rule["max_recall_loss_points"],
        "interval_excludes_zero": strategy["precision_gain_95_interval"][0] > 0,
        "no_numeric_violation": len(a["numeric_violations"]) <= rule["max_numeric_violations"],
        # Every added confirmation passed the engine's guard; a false one means the guard and
        # the model were wrong together.
        "no_model_only_confirmation": len(a["false_confirmations_added"])
        <= rule["max_model_only_confirmations"],
        "evidence_valid": strategy["evidence_valid"],
        "regression_confirmations_kept": len(regress["after"]["right_confirmations_lost"])
        <= rule["max_regression_lost_confirmations"],
        "fast_enough": ms <= rule["max_medium_request_ms"],
        "memory_acceptable": peak <= rule["max_peak_memory_mb"],
    }
    return {"false_confirmation_reduction": round(stopped, 4), "medium_ms": ms, "peak_mb": peak,
            "checks": checks, "passes": all(checks.values())}  # fmt: skip


def summarize(test_: Row, calibration: Row, runs: list[Row]) -> Row:
    rule = read("criteria")
    alone = [r["alone"] for r in runs]
    together = [r["together"] for r in runs]
    keys = ("import_ms", "load_cold_ms", "load_warm_ms", "first_inference_ms", "warm_inference_ms")
    speed: Row = {
        "alone": {k: step7.middle([r[k] for r in alone]) for k in keys}
        | {"pair_tokens": alone[0]["pair_tokens"],
           "peak_mb": max(r["memory_mb"]["end"]["peak"] for r in alone),
           "batches": [step7.middle([r["batches"][i] for r in alone])
                       for i in range(len(alone[0]["batches"]))]},
        "together": {k: step7.middle([r[k] for r in together])
                     for k in ("import_ms", "load_minilm_ms", "load_nli_ms",
                               "first_small_request_ms", "cold_start_ms", "latency", "memory_mb")}
        | {"peak_mb": max(r["memory_mb"]["end"]["peak"] for r in together)},
    }  # fmt: skip
    found, peak = test_["strategies"], speed["together"]["peak_mb"]
    medium = speed["together"]["latency"]["medium"]
    variant = test_["policy"]["variant"]
    modes = {f"C engine + NLI, {variant}": ("named", "A engine (step 4.2)")} | {
        f"D MiniLM top {k} + NLI, long CV": (f"top {k}", "A engine, long CV")
        for k in rule["retrieval_top_k"]
    }
    assessed = {
        name: assess(found[name], found[base], test_["regression"]["challenge_82"], rule,
                     medium[mode]["total"], peak)
        for name, (mode, base) in modes.items()
    }  # fmt: skip
    relations = relation_metrics(test_["pairs"])
    return {
        "human_reviewed": False,
        "environment": step7.environment(f"python -m {MODULE}", (DATA,)),
        "policy": test_["policy"],
        "assessment": assessed,
        "adopted": [k for k, v in assessed.items() if v["passes"]],
        "targets": rule["targets"],
        "nli_test": relations
        | {"by_category": by(test_["pairs"], "kind"), "by_domain": by(test_["pairs"], "domain")},
        "nli_confidence_test": confidence(test_["pairs"]),
        "nli_dev_val": calibration["pairs"],
        "strategies": {k: {x: y for x, y in v.items() if x != "rows"} for k, v in found.items()},
        "regression": {
            k: {x: v[x] for x in ("before", "after")} for k, v in test_["regression"].items()
        },
        "older_pairs": {
            f"{s}: {g}": {
                "n": len(part),
                "satisfying_text_entails": sum(r["good_relation"] == "entailment" for r in part),
                "failing_text_entails": sum(r["bad_relation"] == "entailment" for r in part),
                "failing_text_contradicts": sum(r["bad_relation"] == "contradiction" for r in part),
            }
            for s, g in dict.fromkeys((r["source"], r["group"]) for r in test_["older_pairs"])
            for part in [[r for r in test_["older_pairs"] if (r["source"], r["group"]) == (s, g)]]
        },
        "speed": speed,
    }


def tables(summary: Row, test_: Row) -> str:
    table = step4.table
    out = ["# NLI evaluation: generated tables",
           "Synthetic cases with the author's labels, not human-reviewed."]  # fmt: skip

    def pct(x: float) -> str:
        return f"{100 * x:.1f}%"

    def relation_table(m: Row) -> str:
        rows = [[c, pct(p["precision"]), pct(p["recall"]), pct(p["f1"]), p["n"]]
                for c, p in m["per_class"].items()]  # fmt: skip
        rows.append(
            ["macro", *(pct(m[f"macro_{k}"]) for k in ("precision", "recall", "f1")), m["n"]]
        )
        return table("NLI Class | Precision | Recall | F1 | Sample Count", rows)

    out += ["## NLI classes, held-out test", relation_table(summary["nli_test"])]
    for split, m in summary["nli_dev_val"].items():
        out += [f"## NLI classes, {split}", relation_table(m)]
    out.append("## Confusion, held-out test (rows: label, columns: prediction)")
    out.append(table("Label | " + " | ".join(RELATIONS),
                     [[g, *c.values()] for g, c in summary["nli_test"]["confusion"].items()]))  # fmt: skip
    rows = []
    for name, s in summary["strategies"].items():
        m = s["metrics"]
        rows.append([name, m["confirmed_precision"], m["confirmed_recall"], m["confirmed_f1"],
                     m["false_confirmed"], len(m["right_confirmations_lost"]),
                     m["abstention_rate"], m["confirmation_coverage"], s["pairs"]])  # fmt: skip
    head = ("Strategy | Confirmed Precision | Confirmed Recall | F1 | False Confirmations | "
            "False Downgrades | Abstention")  # fmt: skip
    out += ["## Requirement matching, held-out test", table(f"{head} | Coverage | Pairs", rows)]
    rows = []
    for name, r in summary["regression"].items():
        for when in ("before", "after"):
            m = r[when]
            rows.append([f"{name}, {when}", m["confirmed_precision"], m["confirmed_recall"],
                         m["confirmed_f1"], m["false_confirmed"],
                         len(m["right_confirmations_lost"]), m["abstention_rate"]])  # fmt: skip
    out += ["## Requirement matching, exposed regression sets", table(head, rows)]
    lat = summary["speed"]["together"]["latency"]
    rows = [
        [mode, " / ".join(f"{lat[w][mode]['pairs']:.0f}" for w in lat),
         *(round(lat[w][mode]["total"]) for w in lat),
         round(summary["speed"]["together"]["memory_mb"][f"after large, {mode}"]["peak"])]
        for mode in lat["small"]
    ]  # fmt: skip
    out += ["## Latency (ms, engine included)",
            table("Strategy | Pair Count (S / M / L) | Small | Medium | Large | Peak MB", rows)]  # fmt: skip
    rows = [[b["pairs"], b["batch_size"], round(b["median_ms"]), round(b["pairs_per_second"], 1)]
            for b in summary["speed"]["alone"]["batches"]]  # fmt: skip
    out += ["## Batches", table("Pairs | Batch | Median ms | Pairs per second", rows)]
    out.append("## Every held-out pair")
    out.append(
        table("Id | Category | Premise | Hypothesis | Label | Prediction | C / E / N",
              [[r["id"], r["kind"], r["premise"], r["hypothesis"], r["relation"], r["predicted"],
                " / ".join(f"{r['scores'][c]:.2f}" for c in RELATIONS)]
               for r in test_["pairs"]])
    )  # fmt: skip
    return "\n\n".join(out) + "\n"


def write_review_sheet() -> None:
    """60 cases, 20 of each relation, in a mixed order. No label or prediction, and new ids,
    because the position of a pair in its group would hint at the label."""
    path = DATA / "human_review.csv"
    if path.exists():
        sys.exit(f"{path} exists; a reviewer may have written in it")
    rng = random.Random(81)
    chosen = []
    for relation in RELATIONS:
        rows = [r for r in pair_rows("dev", "val", "test") if r["relation"] == relation]
        kinds = list(dict.fromkeys(r["kind"] for r in rows))
        # one of every category first, then at random
        first = [rng.choice([r for r in rows if r["kind"] == k]) for k in kinds]
        rest = [r for r in rows if r not in first]
        chosen += first + rng.sample(rest, 20 - len(first))
    rng.shuffle(chosen)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["case_id", "premise", "hypothesis", "job_requirement",
                    "reviewer_relationship", "reviewer_requirement_status",
                    "reviewer_comments"])  # fmt: skip
        for n, r in enumerate(chosen, start=1):
            w.writerow([f"N{n:02}", r["premise"], r["hypothesis"], r["requirement"], "", "", ""])
    print(f"written: {path}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = ("calibrate", "test", "speed", "report", "review")
    parser.add_argument("action", nargs="?", choices=actions)
    parser.add_argument("--out", help="name of the result folder")
    parser.add_argument("--rounds", type=int, default=2, help="timed processes of each kind")
    parser.add_argument("--worker", nargs=2, metavar=("ACTION", "NAME"), help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        block_network()
        print(json.dumps(speed_alone() if args.worker[0] == "alone" else speed_together()))
        return 0
    if args.action == "review":
        write_review_sheet()
        return 0
    if not args.action or not args.out:
        parser.error("an action and --out are required")
    folder = OUT / args.out

    def save(name: str, content: object) -> None:
        path = folder / f"{name}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:  # never overwrites
            f.write(json.dumps(content, indent=1, ensure_ascii=False) + "\n")

    def stored(name: str) -> Any:
        return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))

    made = {"calibrate": "policy", "test": "test", "speed": "speed", "report": "summary"}
    if (folder / f"{made[args.action]}.json").exists():
        sys.exit(f"{folder} already has the results of {args.action}; nothing is overwritten")
    block_network()
    if args.action == "calibrate":
        got = calibrate()
        variants = {v: b["policy"] for v, b in got["calibration"]["variants"].items()}
        save("policy", got["policy"] | {"variants": variants})
        save("calibration", got["calibration"])
    elif args.action == "test":
        save("test", test(stored("policy")))
    elif args.action == "speed":
        runs = []
        for n in range(args.rounds):
            print(f"round {n + 1}", flush=True)
            runs.append({k: step7.spawn(k, "-", MODULE) for k in ("alone", "together")})
        save("speed", runs)
    else:
        result = stored("test")
        summary = summarize(result, stored("calibration"), stored("speed"))
        save("summary", summary)
        (folder / "tables.md").write_text(tables(summary, result), encoding="utf-8")
    print(f"written to {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
