"""What extraction errors do to matching and to the Job Match Score (step 8.5).

The same matcher and scoring policy read three versions of every labelled job description:

* A: requirements of extraction 1.0.0
* B: requirements of extraction 1.1.0
* C: the labelled requirements (reference)

Every system gets the same extracted CV, so a difference comes from the job description alone.
The CVs are made from the labels: each shows about half of the named skills, and the labelled
degree of every second job. C is a yardstick for the job side, not a measurement of the matcher.

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_extraction_end_to_end.py dev --out NAME
"""
# ruff: noqa: E402, I001 - the project root must be importable first

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.domain.extraction import EvidenceTextBasis, ExtractionStatus
from ats_engine.domain.job import (
    ExperienceRequirement,
    GroupRelation,
    JobDescriptionInput,
    JobDescriptionProfile,
    JobExtractionResult,
    JobRequirement,
    PriorityBasis,
    RequirementGroup,
    RequirementPriority,
    RequirementCategory,
    RequirementPolarity,
)
from ats_engine.extraction.education import find_qualification
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.text import ExtractionText
from ats_engine.matching.service import MatchingService
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.scoring.job_match import JobMatchScorer
from ats_engine.scoring.policy import load_scoring_policy
from evaluation.tools.run_extraction_v2 import OUT, REF, Case, Label, _fits, load, render

C = RequirementCategory
MATCHING, SCORING = "1.3.0", "2.4.0"
KINDS = {
    "exp": C.WORK_EXPERIENCE, "edu": C.EDUCATION, "cert": C.CERTIFICATION, "lang": C.LANGUAGE,
    "resp": C.RESPONSIBILITY, "other": C.OTHER,
}  # fmt: skip


def cv_text(case: Case, turn: int) -> str:
    """A CV that shows every second skill in one job, by a rule that never looks at a result."""
    skills = [x.parts[1] for x in case.of(">") if x.parts[0] == "skill"]
    shown = dict.fromkeys(skills[turn % 2 :: 2])
    degree = [x for x in case.of(">") if x.parts[0] == "edu"] if turn % 2 else []
    field = next((x.kv.get("field") for x in degree if x.kv.get("field")), "Computer Science")
    rows = ["Alex Example", "Experience", "Specialist, Finch Ltd, Jan 2020 - Present"]
    rows += [f"- Worked with {s} every week in this role." for s in shown]
    rows += ["Education", f"BSc {field}, Southmere University, 2012 - 2015"] if degree else []
    return "\n".join(rows)


def reference(
    case: Case, service: ExtractionService, base: JobExtractionResult
) -> JobExtractionResult:
    """The labels as an extraction result."""
    text = ExtractionText.from_plain_text(case.text, EvidenceTextBasis.JOB_DESCRIPTION_TEXT)
    ids = {r.canonical_name: r for r in service.taxonomy.records.values()}
    kinds = {"soft": C.SOFT_SKILL, "domain": C.DOMAIN_KNOWLEDGE}
    reqs: list[JobRequirement] = []
    tokens: dict[tuple[int, str], str] = {}
    for label in case.of(">"):
        cat, name, priority = label.parts[:3]
        rid = f"req-{len(reqs) + 1:03d}"
        tokens[label.line, label.token] = tokens[-1, label.token] = rid  # -1: on any line
        clause = case.text[slice(*label.span)]
        ev = text.evidence(*label.span, method="label", extractor="reference", version="1")
        fields: dict[str, Any] = {}
        named = ev
        category = KINDS.get(cat)
        if cat == "skill":
            rec = ids[name]
            category = kinds.get(rec.category.value, C.TECHNICAL_SKILL)
            fields = {"canonical_skill_id": rec.skill_id, "canonical_name": name}
            # Where the name stands, so that the words around it ("advanced") are its own.
            at = next(
                (m for line in text.lines if line.start < label.span[1] and line.end > label.span[0]
                 for m in service.jobs.skills.match_line(line)
                 if m.skill_id == rec.skill_id and m.start >= label.span[0]), None,
            )  # fmt: skip
            if at:
                named = text.evidence(
                    at.start, at.end, method="label", extractor="reference", version="1"
                )
        elif cat == "exp":
            skills = [ids[n].skill_id for n in name.split(", ") if n in ids]
            years = {k: int(label.kv[k]) / 12 if k in label.kv else None for k in ("min", "max")}
            kind = "none_required" if name == "none" else label.kv.get("type")
            fields["experience"] = ExperienceRequirement(
                min_years=0.0 if name == "none" else years["min"], max_years=years["max"],
                experience_type=kind or ("skill_specific" if skills else "general"),
                associated_skill_ids=skills, original_text=clause,
                associated_role="equivalent experience" if name == "equivalent"
                else name.removeprefix("role:") if name.startswith("role:") else None,
            )  # fmt: skip
        elif cat == "edu":
            found = find_qualification(clause)
            fields = {
                "qualification": clause[found[1].start() :] if found else clause,
                "qualification_level": None if name in {"-", "degree"} else name,
            }
        elif cat in {"cert", "lang"}:
            fields = {"certification" if cat == "cert" else "language": name}
        assert category is not None
        reqs.append(
            JobRequirement(
                requirement_id=rid, category=category, original_text=named.snippet, clause_text=ev.snippet,
                normalized_text=name, priority=RequirementPriority(priority),
                priority_basis=PriorityBasis.LOCAL_CUE, condition=label.kv.get("cond"),
                polarity=RequirementPolarity.NEGATED if priority == "not_required" else RequirementPolarity.POSITIVE,
                is_explicit=cat != "resp", evidence=[named], **fields,
            )
        )  # fmt: skip
    groups: list[RequirementGroup] = []

    def build(expression: str, label: Label) -> str:
        head, _, inner = expression.partition("(")
        if not inner:
            token = expression.strip()
            # "3 years with Java or C#": the label of the length names both skills.
            joined = next((i for (n, t), i in tokens.items() if n == label.line and token in t), "")
            return tokens.get((label.line, token)) or joined or tokens[-1, token]
        parts, depth, start = [], 0, 0
        body = inner[: inner.rindex(")")]
        for i, ch in enumerate(body + ","):
            depth += (ch == "(") - (ch == ")")
            if ch == "," and not depth:
                parts.append(body[start:i].strip())
                start = i + 1
        members = list(dict.fromkeys(build(p, label) for p in parts))
        if len(members) == 1:
            return members[0]
        n = int(head.strip()[3:] or 1) if head.strip().startswith("ANY") else None
        ev = text.evidence(*label.span, method="label", extractor="reference", version="1")
        groups.append(
            RequirementGroup(
                group_id=f"grp-{len(groups) + 1:03d}", member_ids=members, min_count=n,
                relation=GroupRelation.ANY_OF if n else GroupRelation.ALL_OF, basis="label",
                priority=RequirementPriority(label.parts[1]), evidence=[ev],
            )
        )  # fmt: skip
        return groups[-1].group_id

    for label in case.of("G"):
        build(label.parts[0], label)
    return base.model_copy(
        update={
            "profile": JobDescriptionProfile(
                title=base.profile.title, requirements=reqs, groups=groups
            ),
            "status": ExtractionStatus.CLEAR, "warnings": [], "completeness": None,
        }
    )  # fmt: skip


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    p.add_argument("split", choices=["dev", "val", "test"])
    p.add_argument("--out")
    p.add_argument("--show", action="store_true")
    args = p.parse_args()
    base = {"environment": Environment.TEST, "matching_config_version": MATCHING}
    old, new = (
        ExtractionService(Settings(**base, extraction_config_version=v)) for v in ("1.0.0", "1.1.0")
    )
    matcher = MatchingService(Settings(**base, extraction_config_version="1.1.0"), new)
    policy = load_scoring_policy(ROOT / "config" / "scoring", SCORING)
    parser = DocumentParsingService(
        Settings(environment=Environment.TEST, parser_isolation=ParserIsolation.IN_PROCESS)
    )
    names = {k: r.canonical_name for k, r in new.taxonomy.records.items()}
    cases = load(args.split, "jobs")
    total: dict[str, Counter[str]] = {k: Counter() for k in "ABC"}
    values: dict[str, dict[str, Any]] = {}
    diffs: dict[str, list[float]] = {"A": [], "B": []}
    coverage: dict[str, list[float]] = {k: [] for k in "ABC"}
    for case in cases:
        render(case, parser)
        job = JobDescriptionInput(text=case.text)
        for turn in (0, 1):
            source = cv_text(case, turn)
            cv = new.extract_cv_text(source, REF)
            needs = {"A": old.extract_job(job, REF), "B": new.extract_job(job, REF)}
            needs["C"] = reference(case, new, needs["B"])
            status: dict[str, dict[int, str]] = {}
            row: dict[str, Any] = {}
            for system, need in needs.items():
                report = matcher.engine.match(cv, need, REF, cv_text=source, job_text=case.text)
                score = JobMatchScorer().score(need, report, policy)
                by_id = {m.requirement_id: m.status.value for m in report.requirement_matches}
                reqs, used = list(need.profile.requirements), set()
                status[system] = {}
                for i, label in enumerate(case.of(">")):
                    hit = next(
                        (r for j, r in enumerate(reqs) if r.requirement_id not in used
                         and (j == i if system == "C" else _fits(label, r, names))), None,
                    )  # fmt: skip
                    if hit:
                        used.add(hit.requirement_id)
                        status[system][i] = by_id[hit.requirement_id]
                n = total[system]
                n["requirements"] += len(reqs)
                n["confirmed"] += sum(v == "confirmed" for v in status[system].values())
                n["confirmed_without_label"] += sum(
                    by_id[r.requirement_id] == "confirmed" and r.is_explicit
                    for r in reqs if r.requirement_id not in used
                )  # fmt: skip
                n["scores_with_value"] += score.value is not None
                n["scores_computed"] += score.status.value == "computed"
                n["bounds_given"] += score.bounds is not None
                if score.coverage and score.coverage.ratio is not None:
                    coverage[system].append(score.coverage.ratio)
                must = score.mandatory
                row[system] = {
                    "status": score.status.value,
                    "value": score.value,
                    "bounds": [score.bounds.lower, score.bounds.upper] if score.bounds else None,
                    "mandatory": sorted(Counter(r.state.value for r in must.requirements).items())
                    if must
                    else None,
                }
            for system in "AB":
                n = total[system]
                for i, want in status["C"].items():
                    got = status[system].get(i)
                    n["same_status_as_reference"] += got == want
                    n["labels"] += 1
                    n["missing"] += got is None
                    n["confirmed_like_reference"] += got == want == "confirmed"
                    n["false_confirmations"] += got == "confirmed" != want
                    n["false_downgrades"] += got not in {None, "confirmed"} and want == "confirmed"
                n["same_mandatory_summary"] += row[system]["mandatory"] == row["C"]["mandatory"]
                n["pairs"] += 1
                a, c = row[system]["value"], row["C"]["value"]
                n["same_availability"] += (a is None) == (c is None)
                if a is not None and c is not None:
                    diffs[system].append(abs(a - c))
                    n["same_value_within_1"] += abs(a - c) <= 1
                if args.show and (status[system] != status["C"] or row[system] != row["C"]):
                    bad = {
                        case.of(">")[i].parts[1]: (status[system].get(i), w)
                        for i, w in status["C"].items() if status[system].get(i) != w
                    }  # fmt: skip
                    print(system, case.case_id, turn, bad, row[system], row["C"])
            values[f"{case.case_id}/{turn}"] = row
    report_: dict[str, Any] = {
        "split": args.split,
        "matching": MATCHING,
        "scoring": SCORING,
        "systems": {},
    }
    for system, n in total.items():
        out: dict[str, Any] = dict(n)
        out["mean_weighted_coverage"] = (
            round(mean(coverage[system]), 4) if coverage[system] else None
        )
        if system in diffs:
            tp = n["confirmed_like_reference"]
            shown = tp + n["false_confirmations"] + n["confirmed_without_label"]
            out["confirmed_precision"] = round(tp / shown, 4) if shown else None
            out["confirmed_recall"] = round(tp / total["C"]["confirmed"], 4)
            out["mean_score_difference"] = round(mean(diffs[system]), 2) if diffs[system] else None
            out["largest_score_difference"] = round(max(diffs[system], default=0), 2)
        report_["systems"][system] = out
        print(system, json.dumps(out))
    report_["pairs"] = values
    if args.out:
        path = OUT / args.out / args.split / "end_to_end.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(report_, f, indent=2, ensure_ascii=False)
        print(f"written: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
