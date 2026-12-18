"""Phase 3 extraction metrics: matching predictions to gold annotations.

Predictions and gold use one plain-dict *evaluation format* (documented in
docs/EXTRACTION_EVALUATION.md); adapters turn engine results into it. Matching is by
values, never by character offsets, so oracle-text (Mode A) and end-to-end (Mode B)
results are comparable. Evidence validity is the one span-based metric.

Nothing here reads engine internals or changes gold labels.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from ats_engine.domain.cv import CVExtractionResult
from ats_engine.domain.job import JobExtractionResult, RequirementCategory

POSITIVE = {"demonstrated", "certified", "education_or_training", "listed"}


# ---------------------------------------------------------------------- counting
@dataclass
class PRF:
    tp: int = 0
    fp: int = 0
    fn: int = 0

    def add(self, other: PRF) -> None:
        self.tp += other.tp
        self.fp += other.fp
        self.fn += other.fn

    @property
    def precision(self) -> float | None:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else None

    @property
    def recall(self) -> float | None:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else None

    @property
    def f1(self) -> float | None:
        p, r = self.precision, self.recall
        if r is None:
            return None  # no gold items: undefined
        if p is None:
            return 0.0  # gold items exist but nothing was predicted: recall 0, F1 0
        return 2 * p * r / (p + r) if p + r else 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "tp": self.tp,
            "fp": self.fp,
            "fn": self.fn,
            "precision": self.precision,
            "recall": self.recall,
            "f1": self.f1,
        }


@dataclass
class Ratio:
    hit: int = 0
    total: int = 0

    def add(self, ok: bool) -> None:
        self.hit += int(ok)
        self.total += 1

    @property
    def value(self) -> float | None:
        return self.hit / self.total if self.total else None

    def as_dict(self) -> dict[str, Any]:
        return {"hit": self.hit, "total": self.total, "value": self.value}


def set_prf(gold: Iterable[Any], pred: Iterable[Any]) -> PRF:
    g, p = set(gold), set(pred)
    return PRF(len(g & p), len(p - g), len(g - p))


def multiset_prf(gold: list[Any], pred: list[Any]) -> PRF:
    remaining = list(gold)
    tp = 0
    for item in pred:
        if item in remaining:
            remaining.remove(item)
            tp += 1
    return PRF(tp, len(pred) - tp, len(remaining))


def norm(text: str | None) -> str:
    return re.sub(r"[^a-z0-9+#]+", " ", (text or "").casefold()).strip()


def token_jaccard(a: str | None, b: str | None) -> float:
    ta, tb = set(norm(a).split()), set(norm(b).split())
    return len(ta & tb) / len(ta | tb) if ta | tb else 0.0


def greedy_match(
    gold: list[dict[str, Any]],
    pred: list[dict[str, Any]],
    score: Callable[[dict[str, Any], dict[str, Any]], float],
    threshold: float,
) -> list[tuple[int, int]]:
    pairs = sorted(
        ((score(g, p), gi, pi) for gi, g in enumerate(gold) for pi, p in enumerate(pred)),
        reverse=True,
    )
    used_g: set[int] = set()
    used_p: set[int] = set()
    out = []
    for s, gi, pi in pairs:
        if s < threshold or gi in used_g or pi in used_p:
            continue
        used_g.add(gi)
        used_p.add(pi)
        out.append((gi, pi))
    return sorted(out)


# ---------------------------------------------------------------------- adapters
def _date(d: Any) -> dict[str, int | None] | None:
    if d is None:
        return None
    return {"year": d.year, "month": d.month}


def cv_prediction(result: CVExtractionResult, text: str | None = None) -> dict[str, Any]:
    """Engine result -> evaluation format."""
    from ats_engine.extraction.cv_extractor import iter_evidence
    from ats_engine.extraction.text import evidence_is_valid

    p = result.profile
    emp_index = {e.record_id: i for i, e in enumerate(p.employment)}
    skill_records: dict[str, list[int]] = {}
    for e in p.employment:
        for sid in e.skill_ids:
            skill_records.setdefault(sid, []).append(emp_index[e.record_id])
    ev_total = ev_valid = 0
    if text is not None:
        for ev in iter_evidence(p, result.contact):
            ev_total += 1
            ev_valid += int(evidence_is_valid(text, ev))
    total = next(
        (
            d.months_estimate
            for d in p.experience_durations
            if d.basis == "total_documented_employment"
        ),
        None,
    )
    return {
        "status": result.status.value,
        "sections": [
            {"type": s.section_type.value, "heading": s.heading} for s in p.sections if s.heading
        ],
        "skills": [
            {
                "skill_id": s.skill_id,
                "status": s.evidence_status.value,
                "asserted": s.evidence_status.value in POSITIVE,
            }
            for s in p.skills
        ],
        "skill_records": skill_records,
        "employment": [
            {
                "title": e.job_title,
                "employer": e.employer,
                "start": _date(e.period.start) if e.period else None,
                "end": _date(e.period.end) if e.period and e.period.end else None,
                "is_current": e.is_current,
                "employment_type": e.employment_type.value,
            }
            for e in p.employment
        ],
        "total_months": total,
        "education": [
            {
                "qualification_type": e.qualification_type.value,
                "field": e.field_of_study,
                "institution": e.institution,
                "status": e.completion_status.value,
            }
            for e in p.education
        ],
        "certifications": [
            {"name": c.name, "status": c.certification_status.value} for c in p.certifications
        ],
        "projects": [{"name": pr.name} for pr in p.projects if pr.name],
        "achievements": [
            {"value": a.value, "type": a.metric_type.value}
            for a in p.achievements
            if a.value is not None
        ],
        "languages": [
            {"language": lang.language, "level_text": lang.proficiency_text} for lang in p.languages
        ],
        "contact": {
            "name": result.contact.name if result.contact else None,
            "emails": result.contact.emails if result.contact else [],
            "phones": result.contact.phones if result.contact else [],
        },
        "evidence": {"total": ev_total, "valid": ev_valid},
    }


def _num(v: float | None) -> str:
    if v is None:
        return "-"
    return str(int(v)) if float(v).is_integer() else str(v)


def requirement_key(q: Any) -> str:
    """Engine JobRequirement -> evaluation key (see docs/EXTRACTION_EVALUATION.md)."""
    c = q.category
    if q.canonical_skill_id:
        return str(q.canonical_skill_id)
    if c is RequirementCategory.WORK_EXPERIENCE and q.experience is not None:
        e = q.experience
        if e.experience_type == "none_required":
            return "exp:none"
        if e.associated_role == "equivalent experience":
            return "exp:-:-:equivalent:"
        skills = ",".join(e.associated_skill_ids)
        return f"exp:{_num(e.min_years)}:{_num(e.max_years)}:{e.experience_type}:{skills}"
    if c is RequirementCategory.EDUCATION:
        return f"edu:{q.qualification_level or 'degree'}"
    if c is RequirementCategory.CERTIFICATION:
        return f"cert:{(q.certification or '').casefold()}"
    if c is RequirementCategory.LANGUAGE:
        return f"lang:{(q.language or '').casefold()}"
    return f"other:{norm(q.original_text)}"


def jd_prediction(result: JobExtractionResult) -> dict[str, Any]:
    p = result.profile
    key_of = {q.requirement_id: requirement_key(q) for q in p.requirements}
    return {
        "title": p.title,
        "sections": [
            {"type": s.section_type.value, "heading": s.heading} for s in p.sections if s.heading
        ],
        "requirements": [
            {
                "key": key_of[q.requirement_id],
                "category": q.category.value,
                "priority": q.priority.value,
                "explicit": q.is_explicit,
                "polarity": q.polarity.value,
            }
            for q in p.requirements
        ],
        "groups": [
            {
                "relation": g.relation.value,
                "members": [key_of[m] for m in g.member_ids],
                "min_count": g.min_count,
            }
            for g in p.groups
        ],
    }


# ---------------------------------------------------------------------- CV scoring
@dataclass
class CVScores:
    sections: PRF = field(default_factory=PRF)
    skills: PRF = field(default_factory=PRF)  # asserted, in-taxonomy
    skills_all: PRF = field(default_factory=PRF)  # asserted incl. out-of-taxonomy gold
    skill_status: Ratio = field(default_factory=Ratio)
    context_fp: Ratio = field(default_factory=Ratio)  # non-asserted gold predicted as asserted
    normalisation: Ratio = field(default_factory=Ratio)
    association: Ratio = field(default_factory=Ratio)
    employment_exact: PRF = field(default_factory=PRF)
    employment_relaxed: PRF = field(default_factory=PRF)
    employer: Ratio = field(default_factory=Ratio)
    dates: Ratio = field(default_factory=Ratio)
    employment_type: Ratio = field(default_factory=Ratio)
    duration_abs_error: list[float] = field(default_factory=list)
    education: PRF = field(default_factory=PRF)
    education_status: Ratio = field(default_factory=Ratio)
    certifications: PRF = field(default_factory=PRF)
    certification_status: Ratio = field(default_factory=Ratio)
    projects: PRF = field(default_factory=PRF)
    achievements: PRF = field(default_factory=PRF)
    languages: PRF = field(default_factory=PRF)
    contact: Ratio = field(default_factory=Ratio)
    evidence: Ratio = field(default_factory=Ratio)

    def add(self, o: CVScores) -> None:
        for name, value in vars(o).items():
            mine = getattr(self, name)
            if isinstance(value, PRF):
                mine.add(value)
            elif isinstance(value, Ratio):
                mine.hit += value.hit
                mine.total += value.total
            else:
                mine.extend(value)

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, value in vars(self).items():
            if isinstance(value, PRF | Ratio):
                out[name] = value.as_dict()
            else:
                out[name] = {"mean": sum(value) / len(value) if value else None, "n": len(value)}
        return out


def _ym(d: dict[str, Any] | None) -> tuple[int, int | None] | None:
    return None if d is None else (d["year"], d.get("month"))


def score_cv(gold: dict[str, Any], pred: dict[str, Any], canonical: dict[str, str]) -> CVScores:
    s = CVScores()
    s.sections = multiset_prf(
        [g["type"] for g in gold["sections"]], [p["type"] for p in pred["sections"]]
    )
    gold_sk = {g["skill_id"]: g for g in gold["skills"]}
    pred_sk = {p["skill_id"]: p for p in pred["skills"]}
    gold_pos = {k for k, g in gold_sk.items() if g["asserted"] and g["in_taxonomy"]}
    pred_pos = {k for k, p in pred_sk.items() if p["asserted"]}
    s.skills = set_prf(gold_pos, pred_pos)
    s.skills_all = set_prf({k for k, g in gold_sk.items() if g["asserted"]}, pred_pos)
    for k, g in gold_sk.items():
        if not g["in_taxonomy"]:
            continue
        if k in pred_sk:
            s.skill_status.add(pred_sk[k]["status"] == g["status"])
        if not g["asserted"]:
            s.context_fp.add(k in pred_pos)
        elif all(
            f.casefold() != canonical.get(k, "").casefold()
            for f in g["forms"]
            if f not in {"cert", "team"}
        ):
            s.normalisation.add(k in pred_pos)
    # employment
    ge, pe = gold["employment"], pred["employment"]
    pairs = greedy_match(
        ge,
        pe,
        lambda g, p: (
            token_jaccard(g["title"], p["title"])
            + 0.5
            * (
                _ym(g["start"]) is not None
                and _ym(p["start"]) is not None
                and g["start"]["year"] == p["start"]["year"]
            )
        ),
        0.6,
    )
    exact = 0
    for gi, pi in pairs:
        g, p = ge[gi], pe[pi]
        s.employer.add(norm(g["employer"]) == norm(p["employer"]))
        same_dates = _ym(g["start"]) == _ym(p["start"]) and (
            (g["is_current"] and p["is_current"]) or _ym(g["end"]) == _ym(p["end"])
        )
        s.dates.add(same_dates)
        s.employment_type.add(g["employment_type"] == p["employment_type"])
        exact += int(
            norm(g["title"]) == norm(p["title"])
            and norm(g["employer"]) == norm(p["employer"])
            and same_dates
        )
    s.employment_relaxed = PRF(len(pairs), len(pe) - len(pairs), len(ge) - len(pairs))
    s.employment_exact = PRF(exact, len(pe) - exact, len(ge) - exact)
    job_map = dict(pairs)
    for link in gold.get("skill_record_links", []):
        if link["skill_id"].startswith("oot:"):
            continue
        pidx = job_map.get(link["job_index"])
        s.association.add(
            pidx is not None and pidx in pred["skill_records"].get(link["skill_id"], [])
        )
    if gold.get("total_months") is not None and pred.get("total_months") is not None:
        s.duration_abs_error.append(abs(gold["total_months"] - pred["total_months"]))
    # education
    edu_pairs = greedy_match(
        gold["education"],
        pred["education"],
        lambda g, p: (
            (g["qualification_type"] == p["qualification_type"])
            + token_jaccard(g["institution"], p["institution"])
        ),
        1.5,
    )
    s.education = PRF(
        len(edu_pairs),
        len(pred["education"]) - len(edu_pairs),
        len(gold["education"]) - len(edu_pairs),
    )
    for gi, pi in edu_pairs:
        s.education_status.add(gold["education"][gi]["status"] == pred["education"][pi]["status"])
    cert_pairs = greedy_match(
        gold["certifications"],
        pred["certifications"],
        lambda g, p: token_jaccard(g["name"], p["name"]),
        0.6,
    )
    s.certifications = PRF(
        len(cert_pairs),
        len(pred["certifications"]) - len(cert_pairs),
        len(gold["certifications"]) - len(cert_pairs),
    )
    for gi, pi in cert_pairs:
        s.certification_status.add(
            gold["certifications"][gi]["status"] == pred["certifications"][pi]["status"]
        )
    s.projects = set_prf(
        {norm(p["name"]) for p in gold["projects"]}, {norm(p["name"]) for p in pred["projects"]}
    )
    s.achievements = multiset_prf(
        [g["value"] for g in gold["achievements"]], [p["value"] for p in pred["achievements"]]
    )
    s.languages = set_prf(
        {g["language"] for g in gold["languages"]}, {p["language"] for p in pred["languages"]}
    )
    gc, pc = gold["contact"], pred["contact"]
    s.contact.add(norm(gc["name"]) == norm(pc["name"]))
    s.contact.add(set(gc["emails"]) == set(pc["emails"]))
    s.contact.add(
        {re.sub(r"\D", "", x) for x in gc["phones"]} == {re.sub(r"\D", "", x) for x in pc["phones"]}
    )
    ev = pred.get("evidence")
    if ev and ev["total"]:
        s.evidence.hit, s.evidence.total = ev["valid"], ev["total"]
    return s


# ---------------------------------------------------------------------- JD scoring
@dataclass
class JDScores:
    requirements: PRF = field(default_factory=PRF)  # in-taxonomy / recognisable gold
    requirements_all: PRF = field(default_factory=PRF)
    skill_requirements: PRF = field(default_factory=PRF)
    priority_pairs: list[tuple[str, str]] = field(default_factory=list)
    groups: PRF = field(default_factory=PRF)
    excluded_sections_fp: Ratio = field(
        default_factory=Ratio
    )  # distractor skills predicted as requirements
    polarity: Ratio = field(default_factory=Ratio)
    sections: PRF = field(default_factory=PRF)

    def add(self, o: JDScores) -> None:
        for name, value in vars(o).items():
            mine = getattr(self, name)
            if isinstance(value, PRF):
                mine.add(value)
            elif isinstance(value, Ratio):
                mine.hit += value.hit
                mine.total += value.total
            else:
                mine.extend(value)

    def priority_macro_f1(self) -> float | None:
        if not self.priority_pairs:
            return None
        labels = sorted({g for g, _ in self.priority_pairs})
        f1s = []
        for lab in labels:
            tp = sum(1 for g, p in self.priority_pairs if g == lab and p == lab)
            fp = sum(1 for g, p in self.priority_pairs if g != lab and p == lab)
            fn = sum(1 for g, p in self.priority_pairs if g == lab and p != lab)
            f1s.append(2 * tp / (2 * tp + fp + fn) if tp + fp + fn else 0.0)
        return sum(f1s) / len(f1s)

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for name, value in vars(self).items():
            if isinstance(value, PRF | Ratio):
                out[name] = value.as_dict()
        out["priority_macro_f1"] = self.priority_macro_f1()
        out["priority_accuracy"] = (
            sum(g == p for g, p in self.priority_pairs) / len(self.priority_pairs)
            if self.priority_pairs
            else None
        )
        return out


def _req_match(g: dict[str, Any], p: dict[str, Any]) -> float:
    if g["key"] == p["key"]:
        return 2.0
    if g["key"].startswith("cert:") and p["key"].startswith("cert:"):
        return (
            1.0 + token_jaccard(g["key"][5:], p["key"][5:])
            if token_jaccard(g["key"][5:], p["key"][5:]) >= 0.4
            else 0.0
        )
    return 0.0


def score_jd(gold: dict[str, Any], pred: dict[str, Any]) -> JDScores:
    s = JDScores()
    preds = [
        p
        for p in pred["requirements"]
        if p.get("explicit", True) and not p["key"].startswith("other:")
    ]
    pairs = greedy_match(gold["requirements"], preds, _req_match, 1.0)
    matched_g = {gi for gi, _ in pairs}
    gold_in = [i for i, g in enumerate(gold["requirements"]) if g.get("in_taxonomy", True)]
    tp_in = len([gi for gi in matched_g if gi in gold_in])
    s.requirements = PRF(tp_in, len(preds) - len(pairs), len(gold_in) - tp_in)
    s.requirements_all = PRF(
        len(pairs), len(preds) - len(pairs), len(gold["requirements"]) - len(pairs)
    )
    g_sk = [g["key"] for g in gold["requirements"] if g["key"].startswith("skill:")]
    p_sk = [p["key"] for p in preds if p["key"].startswith("skill:")]
    s.skill_requirements = multiset_prf(g_sk, p_sk)
    for gi, pi in pairs:
        s.priority_pairs.append((gold["requirements"][gi]["priority"], preds[pi]["priority"]))
        s.polarity.add(
            gold["requirements"][gi].get("polarity", "positive")
            == preds[pi].get("polarity", "positive")
        )
    key_map = {preds[pi]["key"]: gold["requirements"][gi]["key"] for gi, pi in pairs}

    def gkey(
        grp: dict[str, Any], mapper: dict[str, str] | None
    ) -> tuple[str, frozenset[str], int | None]:
        members = frozenset(mapper.get(m, m) if mapper else m for m in grp["members"])
        return grp["relation"], members, grp.get("min_count")

    s.groups = multiset_prf(
        [gkey(g, None) for g in gold["groups"]], [gkey(g, key_map) for g in pred["groups"]]
    )
    explicit_keys = {p["key"] for p in preds}
    for k in gold.get("not_requirements", []):
        s.excluded_sections_fp.add(
            k in explicit_keys and k not in {g["key"] for g in gold["requirements"]}
        )
    s.sections = multiset_prf(
        [g["type"] for g in gold["sections"]], [p["type"] for p in pred["sections"]]
    )
    return s
