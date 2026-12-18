"""Score the known matching cases: distribution, oracle comparison, causes, sensitivity, time.

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.run_job_match_scoring
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.run_job_match_scoring --save run1

Diagnostic only. All cases are synthetic, were seen before and carry labels of the engine's
author. Nobody has judged a score, so nothing here is an accuracy. Saved results are never
replaced. The policy was fixed before the first run and was not changed after it.

Oracle of matching_v1
    The labelled profiles and the labelled decisions, scored with the same policy. The stages
    then show where a difference comes from: ``structured`` is matching alone, ``text`` adds
    extraction, ``pdf`` and ``docx`` add parsing.

Composites
    The other sets have one requirement per CV, where a score can only be 0, 100 or missing. So
    ten random cases at a time become one imaginary job. Labels and engine decisions go through
    the same calculation.
"""

from __future__ import annotations

import argparse
import copy
import json
import platform
import random
import statistics
import time
import tracemalloc
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import yaml
from evaluation.semantic.integration import REF, labelled_cases
from evaluation.tools.run_matching_benchmark import align

from ats_engine.core.config import PROJECT_ROOT, Environment, ParserIsolation, Settings
from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.job import GroupRelation, JobDescriptionInput, JobExtractionResult
from ats_engine.domain.matching import (
    CandidateJobMatchReport,
    MatchEvidence,
    MatchStatus,
    RequirementMatch,
)
from ats_engine.domain.scoring import (
    CriterionState,
    MandatoryState,
    ScoreCriterion,
    ScoreResult,
    ScoreType,
)
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.service import MatchingService
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.scoring.aggregation import calculate_score
from ats_engine.scoring.job_match import (
    JOB_POLICY_VERSION,
    JobMatchScorer,
    criteria,
    evaluate_units,
)
from ats_engine.scoring.policy import ScoringPolicy

DATA = PROJECT_ROOT / "evaluation" / "datasets" / "matching_v1"
RESULTS = PROJECT_ROOT / "evaluation" / "benchmarks" / "job_match_score_v1"
RAW = yaml.safe_load(
    (PROJECT_ROOT / "config" / "scoring" / f"v{JOB_POLICY_VERSION}.yaml").read_text("utf-8")
)
POLICY = ScoringPolicy.model_validate(RAW)
SCORER = JobMatchScorer()
S = MatchStatus
Pair = tuple[JobExtractionResult, CandidateJobMatchReport]


# --------------------------------------------------------------------------- decisions by hand
def relabel(match: RequirementMatch, status: str, evidence: list[MatchEvidence]) -> Any:
    """The match with another decision, and with details that fit to it."""
    new = S(status)
    supports = new in {S.CONFIRMED, S.PARTIAL, S.RELATED}
    update: dict[str, Any] = {
        # Both give no credit; a contradiction would need a second quotation.
        "status": S.NOT_EVIDENCED if new is S.CONTRADICTION else new,
        "cv_evidence": (match.cv_evidence or evidence) if supports else [],
        "method": (match.method or "exact") if supports else None,
        "rule_ids": [],
        "explanation": "Label of the author.",
    }
    if new is S.PARTIAL:  # what a label "partial" means in the generator of the data set
        if match.experience and match.experience.required_min_years:
            short = round(match.experience.required_min_years * 12) - 1
            update["experience"] = match.experience.model_copy(
                update={"candidate_months_min": short, "candidate_months_max": short}
            )
        for name, values in (
            ("education", {"level_met": False}),
            ("certification", {"candidate_status": "in_progress"}),
            ("language", {"proficiency_met": False}),
        ):
            if detail := getattr(match, name):
                update[name] = detail.model_copy(update=values)
    return match.model_copy(update=update)


def corrected(
    pair: Pair,
    gold: dict[str, Any],
    wrong: Callable[[str, str], bool],
    evidence: list[MatchEvidence],
) -> Pair:
    """The decisions for which ``wrong(expected, got)`` holds, replaced by their labels."""
    job, report = pair
    mapping, _ = align(gold, report, job)
    expected = {mapping[q["id"]]: q["expected"] for q in gold["requirements"] if q["id"] in mapping}
    changed = [
        relabel(m, expected[m.requirement_id], evidence)
        if m.requirement_id in expected and wrong(expected[m.requirement_id], m.status.value)
        else m
        for m in report.requirement_matches
    ]
    return job, report.model_copy(update={"requirement_matches": changed})


# --------------------------------------------------------------------------- matching_v1
def load(files: bool) -> list[dict[str, Any]]:
    settings = Settings(environment=Environment.TEST, parser_isolation=ParserIsolation.IN_PROCESS)
    extraction = ExtractionService(settings)
    engine = MatchingService(settings, extraction).engine
    parser = DocumentParsingService(settings)
    rows = []
    for path in sorted(DATA.glob("*/pairs/*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        text, job_text = gold["cv_text"], gold["job_text"]
        job = extraction.extract_job(JobDescriptionInput(text=job_text), REF)
        cv = extraction.extract_cv_text(text, REF)
        if gold["incomplete_cv"]:
            cv = cv.model_copy(update={"is_complete": False})
        gold_job = JobExtractionResult.model_validate(gold["job"])
        gold_cv = CVExtractionResult.model_validate(gold["cv"])
        stages: dict[str, Pair] = {
            "structured": (gold_job, engine.match(gold_cv, gold_job, REF, cv_text=text)),
            "text": (job, engine.match(cv, job, REF, cv_text=text, job_text=job_text)),
        }
        for kind in ("pdf", "docx") if files else ():
            source = path.parents[1] / kind / f"{gold['id']}.{kind}"
            if source.is_file():
                document = parser.parse_upload(source.name, source.read_bytes())
                stages[kind] = (
                    job,
                    engine.match(
                        extraction.extract_cv(document, REF), job, REF,
                        cv_text=document.normalized_text, job_text=job_text,
                    ),
                )  # fmt: skip
        rows.append({"gold": gold, "stages": stages})
    return rows


def some_evidence(rows: list[dict[str, Any]]) -> list[MatchEvidence]:
    report = rows[0]["stages"]["text"][1]
    return next(m.cv_evidence for m in report.requirement_matches if m.status is S.CONFIRMED)


def spread(values: Iterable[float]) -> dict[str, float]:
    v = list(values)
    if not v:
        return {"n": 0}
    return {"n": len(v), "min": round(min(v), 2), "median": round(statistics.median(v), 2),
            "mean": round(statistics.fmean(v), 2), "max": round(max(v), 2)}  # fmt: skip


def ratio(result: ScoreResult) -> float:
    return (result.coverage.ratio if result.coverage else None) or 0.0


def describe(results: list[ScoreResult]) -> dict[str, Any]:
    """What the scores of a set look like."""
    scored = [r for r in results if r.value is not None]
    own = [c for r in results for c in r.contributions]
    applied = [c for c in own if c.criterion.state is not CriterionState.NOT_APPLICABLE]
    required = [m for r in results if r.mandatory for m in r.mandatory.requirements]
    points: dict[str, list[float]] = {}
    for r in scored:
        for c in r.components:
            if c.raw_value is not None:
                points.setdefault(c.name, []).append(c.raw_value)
    return {
        "jobs": len(results),
        "status": dict(Counter(r.status.value for r in results)),
        "score": spread(r.value for r in scored if r.value is not None),
        "coverage": spread(ratio(r) for r in results),
        "with_bounds": sum(r.bounds is not None for r in results),
        "width_of_bounds": spread(r.bounds.upper - r.bounds.lower for r in results if r.bounds),
        "units_per_job": spread(len(r.contributions) for r in results),
        "category_value": {k: spread(v) for k, v in sorted(points.items())},
        "credit": dict(
            Counter(
                "open" if c.criterion.credit is None else f"{c.criterion.credit:g}" for c in applied
            )
        ),
        "open_by_match_status": dict(
            Counter(
                c.criterion.job.match_status
                for c in applied
                if c.criterion.job and c.criterion.credit is None
            ).most_common()
        ),
        "merged": dict(
            Counter(m.kind.value for c in own if c.criterion.job for m in c.criterion.job.merged)
        ),
        "warnings": dict(sorted(Counter(w.code for r in results for w in r.warnings).items())),
        "mandatory": dict(Counter(m.state.value for m in required)),
        "months_short": sum(
            bool(m.required_months and (m.evidenced_months or 0) < m.required_months)
            and m.state is MandatoryState.UNSATISFIED
            for m in required
        ),
        "score_at_least_80_with_unmet_required": sum(
            (r.value or 0) >= 80
            and r.mandatory is not None
            and bool(r.mandatory.ids(MandatoryState.UNSATISFIED))
            for r in scored
        ),
    }


def differences(found: list[ScoreResult], hand: list[ScoreResult]) -> dict[str, Any]:
    both = [
        (a.value - b.value, ratio(a) - ratio(b))
        for a, b in zip(found, hand, strict=True)
        if a.value is not None and b.value is not None
    ]
    d = [x for x, _ in both]
    return {
        "jobs": len(found),
        "both_have_a_score": len(both),
        "only_engine": sum(
            a.value is not None and b.value is None for a, b in zip(found, hand, strict=True)
        ),
        "only_oracle": sum(
            a.value is None and b.value is not None for a, b in zip(found, hand, strict=True)
        ),
        "mean_absolute": round(statistics.fmean(map(abs, d)), 2),
        "median_absolute": round(statistics.median(map(abs, d)), 2),
        "largest": round(max(map(abs, d)), 2),
        "mean_signed": round(statistics.fmean(d), 2),
        "same": sum(abs(x) < 0.01 for x in d),
        "overestimated": sum(x >= 0.01 for x in d),
        "underestimated": sum(x <= -0.01 for x in d),
        "coverage_mean_signed": round(statistics.fmean(c for _, c in both), 4),
    }


def oracle(rows: list[dict[str, Any]]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    evidence = some_evidence(rows)
    hand = [
        SCORER.score(
            *corrected(r["stages"]["structured"], r["gold"], lambda e, g: e != g, evidence), POLICY
        )
        for r in rows
    ]
    causes: dict[str, Callable[[str, str], bool]] = {
        "false confirmations corrected": lambda e, g: g == "confirmed" != e,
        "missed confirmations corrected": lambda e, g: e == "confirmed" != g,
        "all decisions corrected": lambda e, g: e != g,
    }
    out: dict[str, Any] = {"oracle_scores": describe(hand), "stages": {}, "causes_in_text": {}}
    for stage in rows[0]["stages"]:
        own = [(r, h) for r, h in zip(rows, hand, strict=True) if stage in r["stages"]]
        results = [SCORER.score(*r["stages"][stage], POLICY) for r, _ in own]
        out["stages"][stage] = differences(results, [h for _, h in own])
        decisions: Counter[str] = Counter()
        extra = 0
        for r, _ in own:
            job, report = r["stages"][stage]
            mapping, matches = align(r["gold"], report, job)
            extra += len(job.profile.requirements) - len(mapping)
            needs = {q.requirement_id: q for q in job.profile.requirements}
            for q in r["gold"]["requirements"]:
                if q["id"] not in mapping:
                    decisions["requirement not extracted"] += 1
                    continue
                got = matches[mapping[q["id"]]].status.value
                decisions["decisions"] += 1
                decisions["false confirmation"] += got == "confirmed" != q["expected"]
                decisions["missed confirmation"] += q["expected"] == "confirmed" != got
                decisions["other status"] += got != q["expected"] and "confirmed" not in {
                    got, q["expected"],
                }  # fmt: skip
                decisions["other priority"] += (
                    needs[mapping[q["id"]]].priority.value != q["priority"]
                )
        out["stages"][stage]["errors"] = dict(decisions) | {"extra requirements": extra}
    base = [SCORER.score(*r["stages"]["text"], POLICY) for r in rows]
    for name, wrong in causes.items():
        fixed = [
            SCORER.score(*corrected(r["stages"]["text"], r["gold"], wrong, evidence), POLICY)
            for r in rows
        ]
        out["causes_in_text"][name] = {
            "engine_minus_corrected": differences(base, fixed),
            "corrected_minus_oracle": differences(fixed, hand),
        }
    documents = [
        {
            "id": r["gold"]["id"],
            "engine": brief(a),
            "oracle": brief(b),
        }
        for r, a, b in zip(rows, base, hand, strict=True)
    ]
    return out, documents


def brief(r: ScoreResult) -> dict[str, Any]:
    return {
        "score": None if r.value is None else round(r.value, 3),
        "status": r.status.value,
        "coverage": round(ratio(r), 4),
        "bounds": r.bounds and [round(r.bounds.lower, 3), round(r.bounds.upper, 3)],
    }


# --------------------------------------------------------------------------- composites
def by_label(accepted: list[str], category: str) -> float | None:
    """Credit of the first accepted status; a partial match here is never a measured one."""
    first = accepted[0]
    if first == "confirmed":
        return 1.0
    closed = first in {"not_evidenced", "related", "contradiction"}
    return 0.0 if closed or (first == "partial" and category == "experience") else None


def composites() -> dict[str, Any]:
    settings = Settings(environment=Environment.TEST)
    service = MatchingService(settings, ExtractionService(settings))
    sets: dict[str, list[tuple[ScoreCriterion, ScoreCriterion]]] = {}
    tally: dict[str, Counter[str]] = {}
    for case in labelled_cases():
        if "gold" in case:
            continue
        job = service.extraction.extract_job(JobDescriptionInput(text=case["job"]), REF)
        report = service.analyze_text(case["cv"], JobDescriptionInput(text=case["job"]), REF)
        result = SCORER.score(job, report, POLICY)
        target = next(
            (m.requirement_id for m in report.requirement_matches
             if case["target"] in {m.category, (m.canonical_skill_id or "")[6:]}), None,
        )  # fmt: skip
        unit = next(
            (c.criterion for c in result.contributions if c.criterion.job
             and target in {*c.criterion.job.requirement_ids,
                            *(i for m in c.criterion.job.merged for i in m.requirement_ids)}), None,
        )  # fmt: skip
        count = tally.setdefault(case["set"], Counter())
        if unit is None or unit.job is None:
            count["requirement not extracted"] += 1
            continue
        hand = by_label(case["accepted"], unit.category)
        status = unit.job.match_status
        if status in case["accepted"]:  # another accepted reading is no difference
            hand = unit.credit if unit.credit is not None or status != "confirmed" else hand
        count["cases"] += 1
        count[f"credit {unit.credit}, label {hand}"] += 1
        count["false confirmation"] += status == "confirmed" and "confirmed" not in case["accepted"]
        count["confirmed"] += status == "confirmed"
        count["false confirmation left open by the score"] += (
            status == "confirmed" and "confirmed" not in case["accepted"] and unit.credit is None
        )
        labelled = unit.model_copy(
            update={
                "credit": hand,
                "state": CriterionState.UNKNOWN if hand is None else CriterionState.EVALUATED,
            }
        )
        sets.setdefault(case["set"], []).append((unit, labelled))
    out: dict[str, Any] = {}
    for name, cases in sets.items():
        rng = random.Random(7)
        found, by_hand = [], []
        for _ in range(500):
            chosen = rng.sample(cases, 10)
            for k, target_list in ((0, found), (1, by_hand)):
                target_list.append(
                    calculate_score(
                        ScoreType.JOB_MATCH,
                        [
                            c[k].model_copy(update={"criterion_id": f"case-{i}"})
                            for i, c in enumerate(chosen)
                        ],
                        POLICY,
                    )
                )
        out[name] = {
            "cases": dict(tally[name]),
            "composites_of_10": differences(found, by_hand),
            "engine_score": spread(r.value for r in found if r.value is not None),
            "label_score": spread(r.value for r in by_hand if r.value is not None),
        }
    return out


# --------------------------------------------------------------------------- sensitivity
def variant(change: Callable[[dict[str, Any]], Any]) -> ScoringPolicy:
    raw = copy.deepcopy(RAW)
    change(raw["job_match"])
    return ScoringPolicy.model_validate(raw)


def scaled(name: str, factor: float) -> ScoringPolicy:
    def change(part: dict[str, Any]) -> None:
        weights = {k: c["weight"] for k, c in part["categories"].items()}
        new = weights[name] * factor
        rest = (1 - new) / (1 - weights[name])
        for k, c in part["categories"].items():
            c["weight"] = new if k == name else weights[k] * rest

    return variant(change)


def sensitivity(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pairs: list[Pair] = [r["stages"]["text"] for r in rows]
    default = [SCORER.score(*p, POLICY) for p in pairs]

    def against(new: list[ScoreResult]) -> dict[str, Any]:
        both = [
            (a.value, b.value)
            for a, b in zip(default, new, strict=True)
            if a.value is not None and b.value is not None
        ]
        moved = [b - a for a, b in both]
        return {
            "with_score": sum(r.value is not None for r in new),
            "mean_change": round(statistics.fmean(moved), 2),
            "mean_absolute_change": round(statistics.fmean(map(abs, moved)), 2),
            "largest_change": round(max(map(abs, moved)), 2),
            "changed": sum(abs(x) > 0.01 for x in moved),
        }

    def policy(p: ScoringPolicy) -> dict[str, Any]:
        return against([SCORER.score(*x, p) for x in pairs])

    def rule(**values: Any) -> dict[str, Any]:
        return policy(variant(lambda p: p["scoring"].update(values)))

    out: dict[str, Any] = {}
    for name in RAW["job_match"]["categories"]:
        out[f"{name} -20%"] = policy(scaled(name, 0.8))
        out[f"{name} +20%"] = policy(scaled(name, 1.2))

    def equal(part: dict[str, Any]) -> None:
        for c in part["categories"].values():
            c["weight"] = 0.2

    out["equal category weights"] = policy(variant(equal))
    for priority in ("preferred", "unspecified"):
        for value in (0.25, 0.75):
            out[f"{priority} counts {value}"] = policy(
                variant(
                    lambda p, k=priority, v=value: p["priority_importance"].update({k: v})  # type: ignore[misc]
                )
            )
    out["proportional experience"] = rule(experience_credit="proportional")
    out["group members share credit"] = rule(group_credit="member_share")
    out["no condition safeguard"] = rule(condition_patterns=[])
    out["no level safeguard"] = rule(unverifiable_levels=[])
    for value in (0.25, 0.75, 0.9):
        out[f"minimum coverage {value}"] = policy(
            variant(lambda p, v=value: p.update(minimum_coverage=v))  # type: ignore[misc]
        )
    out["repetitions counted"] = against(
        [
            calculate_score(
                ScoreType.JOB_MATCH,
                criteria(evaluate_units(*p, POLICY.job_match), POLICY.job_match, p[1]),
                POLICY,
            )
            for p in pairs
        ]
    )
    for text, credit in (("open counts as 0", 0.0), ("open counts as 1", 1.0)):
        out[text] = against(
            [
                calculate_score(
                    ScoreType.JOB_MATCH,
                    [
                        c.criterion.model_copy(
                            update={"credit": credit, "state": CriterionState.EVALUATED}
                        )
                        if c.applied_weight and c.criterion.credit is None
                        else c.criterion
                        for c in r.contributions
                    ],
                    POLICY,
                )
                for r in default
            ]
        )
    return out


def experience_policies() -> list[dict[str, Any]]:
    """One job, and 0 to 36 of 36 months: a satisfied skill next to it."""
    settings = Settings(environment=Environment.TEST)
    service = MatchingService(settings, ExtractionService(settings))
    need = "Engineer\n\nRequirements\n- React is required\n- 3 years of Python experience is required\n"
    share = variant(lambda p: p["scoring"].update(experience_credit="proportional"))
    job_input = JobDescriptionInput(text=need)
    job = service.extraction.extract_job(job_input, REF)
    out = []
    for months in (3, 12, 24, 35, 36):
        report = service.analyze_text(f"Skills\nReact, Python ({months} months)\n", job_input, REF)
        row: dict[str, Any] = {"months": months, "of": 36}
        for name, p in (("binary", POLICY), ("proportional", share)):
            result = SCORER.score(job, report, p)
            assert result.value is not None
            assert result.mandatory is not None
            row[name] = round(result.value, 2)
            row["unmet required"] = len(result.mandatory.ids(MandatoryState.UNSATISFIED))
        out.append(row)
    return out


# --------------------------------------------------------------------------- time
def synthetic(size: int, grouped: bool) -> Pair:
    """A job of real skill names from the taxonomy. Every fifth statement is a repetition."""
    settings = Settings(environment=Environment.TEST)
    service = MatchingService(settings, ExtractionService(settings))
    names = [
        s.canonical_name
        for s in service.extraction.taxonomy.records.values()
        if s.canonical_name.isalpha() and len(s.canonical_name) > 3
    ]
    texts: list[str] = []
    count = k = 0
    while count < size:
        if len(texts) % 5 == 4:
            texts.append(texts[-4])
        elif grouped:
            texts.append(f"{names[k % len(names)]} or {names[(k + 1) % len(names)]} is required")
        elif k % 3 == 0:
            texts.append(f"{k % 7 + 1} years of {names[k % len(names)]} experience is required")
        else:
            texts.append(f"{names[k % len(names)]} is {'required' if k % 2 else 'preferred'}")
        k += 2 if grouped else 1
        job_text = "Engineer\n\nRequirements\n" + "".join(f"- {t}\n" for t in texts)
        job = service.extraction.extract_job(JobDescriptionInput(text=job_text), REF)
        count = len(job.profile.requirements)
    cv = "Skills\n" + ", ".join(names[::2]) + "\n"
    return job, service.analyze_text(cv, JobDescriptionInput(text=job_text), REF)


def speed() -> list[dict[str, Any]]:
    out = []
    for size, grouped in ((10, False), (25, False), (50, False), (100, False), (50, True), (100, True)):  # fmt: skip
        pair = synthetic(size, grouped)
        result = SCORER.score(*pair, POLICY)
        times = []
        for _ in range(100):
            start = time.perf_counter()
            SCORER.score(*pair, POLICY)
            times.append((time.perf_counter() - start) * 1000)
        tracemalloc.start()
        SCORER.score(*pair, POLICY)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        groups = pair[0].profile.groups
        out.append(
            {
                "kind": "groups and repetitions" if grouped else "skills, years, repetitions",
                "requirements": len(pair[0].profile.requirements),
                "groups": len(groups),
                "or_groups": sum(g.relation is GroupRelation.ANY_OF for g in groups),
                "units": len(result.contributions),
                "merged": sum(len(c.criterion.job.merged) for c in result.contributions if c.criterion.job),
                "median_ms": round(statistics.median(times), 2),
                "maximum_ms": round(max(times), 2),
                "peak_kib": round(peak / 1024),
            }
        )  # fmt: skip
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", metavar="NAME")
    parser.add_argument("--no-files", action="store_true", help="skip the PDF and DOCX stages")
    args = parser.parse_args()
    target = RESULTS / args.save if args.save else None
    if target and target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    rows = load(files=not args.no_files)
    comparison, documents = oracle(rows)
    result = {
        "note": "Known synthetic cases, labels by the author of the engine, uncalibrated policy. "
        "Diagnostic, no accuracy.",
        "policy": JOB_POLICY_VERSION,
        "scores": describe([SCORER.score(*r["stages"]["text"], POLICY) for r in rows]),
        "oracle": comparison,
        "single_requirement_sets": composites(),
        "experience_policies": experience_policies(),
        "sensitivity": sensitivity(rows),
        "speed": speed(),
        "python": platform.python_version(),
        "documents": documents,
    }
    if target:
        target.mkdir(parents=True)
        text = json.dumps(result, indent=1, ensure_ascii=False)
        Path(target / "results.json").write_text(text + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "documents"}, indent=1))


if __name__ == "__main__":
    main()
