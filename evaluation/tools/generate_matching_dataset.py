"""Generate the synthetic Phase 4 matching dataset (candidate-job pairs).

Each pair is built from scenarios. A scenario decides what the CV says and what the job
asks, and the expected status comes from the labelling tables in ``matching_specs`` and
this module's own date arithmetic. No function of ``ats_engine.matching`` is imported;
``ats_engine.domain`` is used only as the schema of the structured profiles.

Per pair: ``pairs/<id>.json`` (texts, gold profiles, gold decisions), ``pdf/<id>.pdf``,
``docx/<id>.docx``. Usage (deterministic; test only after the freeze)::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\generate_matching_dataset.py --split dev

Synthetic, machine-labelled, NOT human-reviewed. Generator and engine share an author.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import sys
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

import matching_specs as ms
from extraction_specs import CITIES, DOMAINS, FIRST, INSTITUTIONS, LAST, SURFACES
from generate_extraction_dataset import Doc, fmt_date, render_docx, render_pdf

from ats_engine.domain.cv import (
    CandidateProfile,
    CertificationRecord,
    CVExtractionResult,
    EducationRecord,
    EmploymentRecord,
    LanguageRecord,
    SkillEntity,
)
from ats_engine.domain.job import JobDescriptionProfile, JobExtractionResult

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "evaluation" / "datasets" / "matching_v1"
DATASET_VERSION = "1.0.0"
REFERENCE_DATE = date(2026, 6, 30)
SPLITS = {"dev": (60, 41_001), "val": (45, 42_002), "test": (120, 43_003)}
SPLIT_INDEX = {"dev": 0, "val": 1, "test": 2}
SOFT = {
    "skill:communication": "communication",
    "skill:teamwork": "teamwork",
    "skill:problem_solving": "problem-solving",
    "skill:time_management": "time management",
}
YM = tuple[int, int]


def sid(slug: str) -> str:
    return slug if slug.startswith("skill:") else f"skill:{slug}"


def surface(rng: random.Random, skill: str) -> str:
    fallback = {"skill:mysql": ["MySQL"]}
    return rng.choice(SURFACES.get(skill) or fallback[skill])


# ---------------------------------------------------------------------- dates (own code)
def idx(ym: YM) -> int:
    return ym[0] * 12 + ym[1] - 1


def back(ym: YM, months: int) -> YM:
    i = idx(ym) - months
    return i // 12, i % 12 + 1


def covered(periods: list[tuple[int, int]]) -> int:
    """Distinct calendar months covered by inclusive month-index periods."""
    return len({m for a, b in periods for m in range(a, b + 1)})


@dataclass
class Role:
    title: str
    employer: str
    start: YM
    end: YM | None
    kind: str = "unspecified"
    relevant: bool = True
    bullets: list[str] = field(default_factory=list)

    def months(self, year_only: bool) -> tuple[tuple[int, int], tuple[int, int]]:
        """(shortest, longest) inclusive month-index period the printed dates allow."""
        now = REFERENCE_DATE.year * 12 + REFERENCE_DATE.month - 1
        a, b = idx(self.start), now if self.end is None else idx(self.end)
        if not year_only:
            return (a, b), (a, b)
        lo_end = b if self.end is None else self.end[0] * 12
        hi_end = b if self.end is None else self.end[0] * 12 + 11
        return (self.start[0] * 12 + 11, lo_end), (self.start[0] * 12, min(hi_end, now))


# ---------------------------------------------------------------------- pair builder
class Pair:
    """Collects CV facts and job lines, then renders text, gold profiles and labels."""

    def __init__(self, i: int, split: str, rng: random.Random) -> None:
        self.i, self.split, self.rng = i, split, rng
        self.s = SPLIT_INDEX[split]
        self.domain = list(DOMAINS)[i % len(DOMAINS)]
        self.spec: dict[str, Any] = DOMAINS[self.domain]  # type: ignore[assignment]
        self.tags: list[str] = []
        self.skills: dict[str, str] = {}  # skill id -> state
        self.forms: dict[str, str] = {}
        self.soft: dict[str, str] = {}
        self.skill_years: dict[str, int] = {}
        self.roles: list[Role] = []
        self.year_only = False
        self.edu: list[dict[str, Any]] = []
        self.certs: list[dict[str, Any]] = []
        self.langs: list[tuple[str, str | None, str | None]] = []
        self.lines: list[dict[str, Any]] = []  # job lines
        self.incomplete = False
        self.job_title = ""
        self.repeat: str | None = None
        self.gold_req: list[dict[str, Any]] = []
        self.gold_grp: list[dict[str, Any]] = []
        pool = [
            s
            for s in self.spec["skills"]
            if s not in ms.EXCLUDED_SKILLS.get(self.domain, set()) and s in SURFACES
        ]
        rng.shuffle(pool)
        self.pool = pool

    # -------------------------------------------------------------- CV facts
    def state(self, skill: str, state: str) -> str:
        self.skills.setdefault(skill, state)
        self.forms.setdefault(skill, surface(self.rng, skill))
        return skill

    def take(self) -> str | None:
        """An in-domain skill with no link to anything used so far."""
        for s in list(self.pool):
            self.pool.remove(s)
            if s not in self.skills and not any(
                frozenset({s, o}) in ms.RELATED for o in self.skills
            ):
                return s
        return None

    def far(self) -> str:
        names = ms.FAR["tech" if self.domain in ms.TECH_DOMAINS else "other"]
        if self.domain == "engineering":
            names = [n for n in names if n != "solidworks"]
        free = [sid(n) for n in names if sid(n) not in self.skills]
        skill = self.rng.choice(free)
        self.state(skill, "absent")
        return skill

    def label(self, skill: str, table: dict[str, str]) -> str:
        state = self.skills[skill]
        expected = table[state]
        if state in {"absent", "third_party"} and any(
            st in ms.POSITIVE and frozenset({skill, o}) in ms.RELATED
            for o, st in self.skills.items()
        ):
            expected = "related"
        if expected == "not_evidenced" and state != "negated" and self.incomplete:
            expected = "insufficient_information"
        return expected

    def job_form(self, skill: str) -> tuple[str, bool]:
        """Surface used by the job; True when it differs from the CV's surface."""
        options = SURFACES.get(skill) or [surface(self.rng, skill)]
        other = [o for o in options if o != self.forms[skill]]
        if other and self.rng.random() < 0.5:
            return self.rng.choice(other), True
        return self.forms[skill], False

    # -------------------------------------------------------------- job lines
    def ask(self, text: str, reqs: list[dict[str, Any]], group: dict[str, Any] | None = None,
            section: str | None = None) -> None:  # fmt: skip
        section = section or ("preferred" if self.rng.random() < 0.3 else "required")
        self.lines.append({"text": text, "reqs": reqs, "group": group, "section": section})

    def skill_req(self, skill: str, *, duty: bool = False) -> dict[str, Any]:
        form, alias = self.job_form(skill)
        return {"kind": "skill", "skill": skill, "form": form, "duty": duty, "alias": alias}


# ---------------------------------------------------------------------- scenarios
def sc_skill(p: Pair, state: str) -> None:
    skill = p.take()
    if skill is None:
        return
    p.state(skill, state)
    r = p.skill_req(skill)
    p.ask(p.rng.choice(ms.JD_SKILL[p.split]).format(a=r["form"]), [r])


def sc_far(p: Pair) -> None:
    r = p.skill_req(p.far())
    p.ask(p.rng.choice(ms.JD_SKILL[p.split]).format(a=r["form"]), [r])


def sc_pairwise(p: Pair, table: dict[str, list[tuple[str, str]]], tag: str) -> None:
    cases = table.get(p.domain)
    if not cases:
        return
    want, have = (sid(x) for x in p.rng.choice(cases))
    if want in p.skills or have in p.skills:
        return
    p.state(have, p.rng.choice(["demonstrated", "listed"]))
    p.state(want, "absent")
    p.tags.append(tag)
    r = p.skill_req(want)
    p.ask(p.rng.choice(ms.JD_SKILL[p.split]).format(a=r["form"]), [r])


def sc_skill_years(p: Pair, case: str) -> None:
    skill = p.take()
    if skill is None:
        return
    need = p.rng.choice([3, 4, 5])
    if case == "role_only":
        p.state(skill, "demonstrated")
    elif case == "absent":
        p.state(skill, "absent")
    else:
        p.state(skill, "listed")
        p.skill_years[skill] = need + 1 if case == "enough" else need - 1
    r = p.skill_req(skill)
    exp = {"kind": "skill_years", "skill": skill, "years": need, "case": case}
    p.ask(ms.JD_SKILL_YEARS[p.split].format(n=need, a=r["form"]), [exp, r])


def sc_soft(p: Pair, and_pair: bool) -> None:
    names = list(SOFT)
    p.rng.shuffle(names)
    a, b = names[:2]
    if p.soft and and_pair:
        a = next(iter(p.soft))
        b = next(n for n in names if n != a)
    p.soft.setdefault(a, "claim")
    reqs = [{"kind": "soft", "skill": a, "form": SOFT[a]}]
    if and_pair:
        p.soft.setdefault(b, "absent")
        reqs.append({"kind": "soft", "skill": b, "form": SOFT[b]})
        text = ms.JD_SOFT_AND[p.split].format(a=SOFT[a], b=SOFT[b])
        p.ask(text, reqs, {"relation": "all_of", "min": None})
    else:
        p.ask(ms.JD_SOFT[p.split].format(a=SOFT[a]), reqs)


def sc_leadership(p: Pair) -> None:
    present = p.rng.random() < 0.6 and bool(p.roles)
    p.soft["skill:leadership"] = "activity" if present else "absent"
    req = {"kind": "soft", "skill": "skill:leadership", "form": "leadership"}
    p.ask(ms.JD_SOFT[p.split].format(a="leadership"), [req])


def sc_group(p: Pair, case: str) -> None:
    """Groups over in-domain (present) and far (absent) skills."""
    present = [s for s in (p.take(), p.take()) if s is not None]
    if len(present) < 2:
        return
    a = p.state(present[0], "demonstrated")
    b = p.state(present[1], "listed")
    if case == "or_one":
        members, text, rel, need = [a, p.far()], ms.JD_OR, "any_of", 1
    elif case == "or_none":
        members, text, rel, need = [p.far(), p.far()], ms.JD_OR, "any_of", 1
    elif case == "and_both":
        members, text, rel, need = [a, b], ms.JD_AND, "all_of", None
    elif case == "and_one":
        members, text, rel, need = [a, p.far()], ms.JD_AND, "all_of", None
    elif case == "min_met":
        members, text, rel, need = [a, p.far(), b], ms.JD_MIN2, "any_of", 2
    else:
        members, text, rel, need = [a, p.far(), p.far()], ms.JD_MIN2, "any_of", 2
    if p.rng.random() < 0.5 and len(members) == 2:
        members.reverse()
    reqs = [p.skill_req(m) for m in members]
    forms = dict(zip("abc", (r["form"] for r in reqs), strict=False))
    p.ask(text[p.split].format(**forms), reqs, {"relation": rel, "min": need})


def sc_years(p: Pair, case: str) -> None:
    """General experience in the domain. Boundaries are avoided by at least 3 months."""
    rel = [r for r in p.roles if r.relevant and r.kind not in {"internship", "volunteer"}]
    lo = covered(
        [
            r.months(p.year_only)[0]
            for r in rel
            if r.months(p.year_only)[0][1] >= r.months(p.year_only)[0][0]
        ]
    )
    hi = covered([r.months(p.year_only)[1] for r in rel])
    options: dict[str, list[int]] = {"confirmed": [], "partial": [], "ambiguous": []}
    for n in range(1, 16):
        if lo >= 12 * n + 3:
            options["confirmed"].append(n)
        elif 0 < hi <= 12 * n - 3 and 12 * n - hi <= 48:
            options["partial"].append(n)
        elif lo + 3 <= 12 * n <= hi - 3:
            options["ambiguous"].append(n)
    if not rel:
        n, expected = 2, "not_evidenced"
    else:
        want = case if options[case] else next(k for k in options if options[k])
        expected = want
        n = options[want][-1] if want == "confirmed" else options[want][0]
    if p.incomplete and expected in {"partial", "not_evidenced"}:
        expected = "insufficient_information"
    role = ms.ROLE_PHRASES[p.domain][p.s]
    use_range = case == "confirmed" and p.i % 4 == 1 and rel
    req = {"kind": "years", "years": n, "max": n + 2 if use_range else None, "role": role,
           "expected": expected}  # fmt: skip
    text = (ms.JD_RANGE if use_range else ms.JD_YEARS)[p.split].format(n=n, m=n + 2, r=role)
    p.ask(text, [req], section="required")


EDU_CASES = [
    "same", "related_field", "other_field", "ongoing", "lower", "school", "higher",
    "needs_master", "no_field", "discontinued",
]  # fmt: skip


def sc_education(p: Pair, case: str) -> None:
    f = p.rng.choice(p.spec["fields"])
    inst = p.rng.choice(INSTITUTIONS)
    need, want_field, suffix = "bachelor", f, ""
    rec: dict[str, Any] = {"level": "bachelor", "field": f, "inst": inst, "status": "completed"}
    expected = "confirmed"
    if case == "related_field":
        if p.domain not in ms.SIMILAR_FIELDS:
            case = "same"
        else:
            rec["field"], want_field = ms.SIMILAR_FIELDS[p.domain]
            suffix = " or a related field"
    if case == "other_field":
        rec["field"], expected = ms.UNRELATED_FIELD[p.domain], "partial"
    elif case == "ongoing":
        rec["status"], expected = "expected", "partial"
    elif case == "lower":
        rec["level"], expected = "higher_diploma", "partial"
    elif case == "school":
        rec.update(level="school", field=None)
        expected = "not_evidenced"
    elif case == "higher":
        rec["level"] = "master"
    elif case == "needs_master":
        need, expected = "master", "partial"
    elif case == "no_field":
        rec["field"], expected = None, "ambiguous"
    elif case == "discontinued":
        rec["status"], expected = "incomplete", "not_evidenced"
    if expected == "not_evidenced" and p.incomplete:
        expected = "insufficient_information"
    p.edu.append(rec)
    text = ms.DEGREE[need][p.s].format(f=want_field) + suffix
    req = {"kind": "education", "level": need, "text": text, "expected": expected, "case": case}
    p.ask(text + ".", [req], section="required")


def sc_certification(p: Pair, case: str) -> None:
    name, issuer, linked = p.rng.choice(p.spec["certs"])
    if linked and linked in p.skills:
        return
    expected = {
        "completed": "confirmed", "in_progress": "partial", "expired": "partial",
        "course": "related", "absent": "not_evidenced",
    }[case]  # fmt: skip
    if case == "absent":
        if p.incomplete:
            expected = "insufficient_information"
        if linked:
            p.state(linked, "absent")
    else:
        p.certs.append({"name": name, "issuer": issuer, "case": case, "skill": linked})
        if linked:
            p.state(linked, {"completed": "certified", "expired": "certified",
                             "course": "training"}.get(case, "learning"))  # fmt: skip
    core = name.removesuffix(" Certification").removesuffix(" Certificate")
    acronym = core[core.index("(") + 1 : core.index(")")] if "(" in core else None
    asked = acronym if acronym and p.rng.random() < 0.5 else core
    req = {"kind": "certification", "text": asked, "expected": expected, "case": case}
    p.ask(ms.JD_CERT[p.split].format(a=asked), [req])


def sc_language(p: Pair, case: str) -> None:
    lang = p.rng.choice(["English", "Sinhala", "Tamil", "French", "German"])
    level, norm, expected = {
        "met": ("Fluent", "fluent", "confirmed"),
        "above": ("Native", "native", "confirmed"),
        "below": ("Basic", "basic", "partial"),
        "unstated": (None, None, "partial"),
        "absent": ("", None, "not_evidenced"),
    }[case]
    if case != "absent":
        p.langs.append((lang, level, norm))
    else:
        p.langs.append(("Japanese", "Basic", "basic"))
        if p.incomplete:
            expected = "insufficient_information"
    wording = ms.LANGUAGE_LEVEL[p.split]
    req = {"kind": "language", "language": lang, "level": wording, "expected": expected}
    p.ask(ms.JD_LANGUAGE[p.split].format(l=wording, a=lang), [req])


def sc_duty(p: Pair) -> None:
    named = [s for s, st in p.skills.items() if st in {"demonstrated", "listed"}]
    asked = {r["skill"] for ln in p.lines for r in ln["reqs"] if r["kind"] == "skill"}
    free = [s for s in named if s not in asked] or (
        [p.state(s, p.rng.choice(["demonstrated", "listed"]))] if (s := p.take()) else []
    )
    if free:
        r = p.skill_req(p.rng.choice(free), duty=True)
        text = ms.JD_DUTY[p.split].format(a=r["form"])
        duty = {"kind": "duty", "text": text, "expected": "partial"}
        p.ask(text, [r, duty], section="duty")
    plain = ms.JD_PLAIN_DUTY[p.split]
    p.ask(plain, [{"kind": "duty", "text": plain, "expected": "insufficient_information"}],
          section="duty")  # fmt: skip


# ---------------------------------------------------------------------- assembling a pair
SKILL_STATES = ["demonstrated", "listed", "learning", "uncertain", "training", "third_party",
                "negated", "conflict"]  # fmt: skip
GROUP_CASES = ["or_one", "or_none", "and_both", "and_one", "min_met", "min_unmet"]
CERT_CASES = ["completed", "in_progress", "expired", "course", "absent"]
LANG_CASES = ["met", "above", "below", "unstated", "absent"]
YEAR_SKILL_CASES = ["enough", "short", "role_only", "absent"]


def build_roles(p: Pair) -> None:
    rng = p.rng
    titles = [t for t in p.spec["titles"] if t not in ms.EXCLUDED_TITLES]
    title = rng.choice(titles)
    p.job_title = title
    p.year_only = p.i % 7 == 3
    career = ["normal", "normal", "overlap", "other_job", "normal", "intern_only"][p.i % 6]
    employers = list(p.spec["employers"])
    rng.shuffle(employers)
    if career == "intern_only":
        p.tags.append("internship_only")
        p.roles.append(
            Role(f"{title} Intern", employers[0], (2025, 1), (2025, 8), "internship", True)
        )
        p.year_only = False
        return
    end: YM = (2026, rng.randint(1, 5))
    for j in range(rng.choice([1, 2, 3])):
        start = back(end, rng.randint(14, 40))
        current = j == 0 and rng.random() < 0.6
        p.roles.append(Role(title, employers[j % len(employers)], start, None if current else end))
        end = back(start, 1)
    if p.year_only:
        p.tags.append("year_only_dates")
    if career == "overlap" and not p.year_only:
        first = p.roles[-1]
        p.roles.append(
            Role(
                f"Part-time {title}", employers[-1], first.start, back(first.start, -9), "part_time"
            )
        )
        p.tags.append("overlapping_roles")
    if career == "other_job":
        other = DOMAINS[ms.OTHER_DOMAIN[p.domain]]
        p.roles.append(
            Role(other["titles"][0], other["employers"][0], back(end, 40), end, relevant=False)  # type: ignore[index]
        )
        p.tags.append("irrelevant_role")


def build(i: int, split: str, rng: random.Random) -> Pair:
    p = Pair(i, split, rng)
    p.incomplete = i % 12 == 10
    if p.incomplete:
        p.tags.append("incomplete_cv")
    build_roles(p)
    no_role = not any(r.kind != "internship" for r in p.roles)
    sc_certification(p, CERT_CASES[i % 5])
    if i % 3 == 0:
        sc_pairwise(p, ms.RELATED_CASES, "related_skill")
    if i % 6 == 0:
        sc_pairwise(p, ms.CONFUSABLE, "confusable_skill")
    sc_skill(p, SKILL_STATES[i % 8])
    sc_skill(p, SKILL_STATES[(i // 2 + 3) % 8])
    sc_group(p, GROUP_CASES[(i + i // 6) % 6])
    sc_skill_years(p, YEAR_SKILL_CASES[(i + i // 4) % 4])
    if i % 2 == 0:
        sc_far(p)
    sc_soft(p, and_pair=i % 2 == 1)
    if i % 3 == 1:
        sc_leadership(p)
    sc_education(p, EDU_CASES[(i + i // 10) % 10])
    sc_language(p, LANG_CASES[(i + i // 5) % 5])
    if no_role and i % 4 < 2:
        text = ms.JD_NO_EXPERIENCE[split]
        p.ask(text, [{"kind": "no_experience", "expected": "not_applicable"}], section="required")
    else:
        sc_years(p, ["confirmed", "partial", "ambiguous"][i % 3])
    sc_duty(p)
    if i % 9 == 4:
        listed = [s for s, st in p.skills.items() if st == "listed"]
        p.repeat = listed[0] if listed else None
        p.tags += ["keyword_stuffing"] if p.repeat else []
    return p


# ---------------------------------------------------------------------- rendering
class Located:
    """Finds the span of a fact in the rendered text."""

    def __init__(self, text: str, basis: str) -> None:
        self.text, self.basis = text, basis

    def ev(self, line: str, snippet: str | None = None) -> dict[str, Any]:
        snippet = snippet or line
        start = self.text.index(line) + line.index(snippet)
        return {
            "origin": "job_description" if self.basis == "job_description_text" else "cv",
            "snippet": snippet,
            "span": {"start": start, "end": start + len(snippet)},
            "text_basis": self.basis,
            "extraction_method": "gold",
            "extractor": "gold",
            "extractor_version": DATASET_VERSION,
        }


def metadata(basis: str) -> dict[str, Any]:
    return {
        "extraction_config_version": "gold",
        "taxonomy_version": "1.1.0",
        "reference_date": REFERENCE_DATE,
        "text_basis": basis,
    }


def duration(months: int, basis: str) -> dict[str, Any]:
    return {"months_estimate": months, "months_min": months, "precision": "approximate",
            "basis": basis}  # fmt: skip


def partial_date(ym: YM, year_only: bool, text: str) -> dict[str, Any]:
    return {"year": ym[0], "month": None if year_only else ym[1],
            "precision": "year" if year_only else "month", "original_text": text}  # fmt: skip


def render_cv(p: Pair) -> tuple[str, CVExtractionResult, Doc]:
    rng, split, s = p.rng, p.split, p.s
    doc = Doc()
    mentions: dict[str, list[tuple[str, str, str | None]]] = {}  # skill -> (ctx, line, record)

    def note(skill: str, ctx: str, line: str, rec: str | None = None) -> None:
        mentions.setdefault(skill, []).append((ctx, line, rec))

    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    doc.text(name)
    doc.text(f"{name.split(maxsplit=1)[0].lower()}{p.i}@example.com | +94 77 {rng.randint(100, 999)} "
             f"{rng.randint(1000, 9999)} | {rng.choice(CITIES)}")  # fmt: skip
    claims = [k for k, st in p.soft.items() if st == "claim"]
    if claims:
        doc.heading(ms.CV_HEADINGS["summary"][s])
        line = ms.SUMMARY[split].format(
            title=p.job_title.lower(), soft=" and ".join(SOFT[c] for c in claims)
        )
        doc.text(line[0].upper() + line[1:])
        for c in claims:
            note(c, "self_reported_claim", doc.lines[-1].text)

    by_state: dict[str, list[str]] = {}
    for skill, st in p.skills.items():
        by_state.setdefault(st, []).append(skill)

    doc.heading(ms.CV_HEADINGS["skills"][s])
    listed = by_state.get("listed", []) + by_state.get("conflict", [])
    plain = [k for k in listed if split != "dev" or k not in p.skill_years]
    forms = [p.forms[k] for k in plain] + ["record keeping"]
    if p.repeat:
        forms += [p.forms[p.repeat]] * 5
    line = ", ".join(forms)
    doc.text(line)
    for k in plain:
        note(k, "skill_list", line)
    if p.repeat:
        for _ in range(5):
            note(p.repeat, "skill_list", line)
    years_line: dict[str, str] = {}
    for k, n in p.skill_years.items():
        years_line[k] = ms.SKILL_YEARS[split].format(a=p.forms[k], n=n)
        doc.text(years_line[k])
        note(k, "skill_list", years_line[k])
    for st, template, ctx in (
        ("learning", ms.LEARNING, "learning"),
        ("uncertain", ms.UNCERTAIN, "uncertain"),
        ("negated", ms.NEGATED, "negated"),
        ("conflict", ms.NEGATED, "negated"),
    ):
        for k in by_state.get(st, []):
            if any(c["skill"] == k for c in p.certs):
                continue  # already evidenced by an in-progress certification
            doc.text(template[split].format(a=p.forms[k]))
            note(k, ctx, doc.lines[-1].text)

    # employment
    doc.heading(ms.CV_HEADINGS["experience"][s])
    demo = by_state.get("demonstrated", [])
    bullets: list[list[tuple[str, str | None, str]]] = [[] for _ in p.roles]
    for n, k in enumerate(demo):
        text = ms.WORK[split][n % 2].format(a=p.forms[k])
        bullets[n % len(p.roles)].append((text, k, "work_experience"))
    for k in by_state.get("third_party", []):
        bullets[0].append((ms.THIRD[split].format(a=p.forms[k]), k, "third_party"))
    if p.soft.get("skill:leadership") == "activity":
        text = ms.LEAD[split].format(n=rng.choice([4, 6, 9]))
        bullets[0].append((text, "skill:leadership", "demonstrated_activity"))
    style = "year_only" if p.year_only else ("mon", "month_full", "numeric_slash")[p.i % 3]
    loc_jobs: list[tuple[dict[str, Any], str, str]] = []
    for j, role in enumerate(p.roles):
        if j:
            doc.gap()
        rid = f"emp-{j + 1:03d}"
        a = fmt_date(*role.start, style)
        b = "Present" if role.end is None else fmt_date(*role.end, style)
        head = f"{role.title} | {role.employer} | {a} - {b}"
        doc.text(head)
        body = bullets[j] + [(ms.FILLER[(p.i + j) % 3], None, "")]
        for text, k, ctx in body:
            doc.bullet(text)
            if k:
                note(k, ctx, text, rid)
        period = {
            "start": partial_date(role.start, p.year_only, a),
            "end": None if role.end is None else partial_date(role.end, p.year_only, b),
            "is_current": role.end is None,
            "original_text": f"{a} - {b}",
        }
        job = {"record_id": rid, "job_title": role.title, "employer": role.employer,
               "period": period, "is_current": role.end is None, "employment_type": role.kind,
               "responsibilities": [t for t, _, _ in body]}  # fmt: skip
        loc_jobs.append((job, head, role.title))

    # education
    doc.heading(ms.CV_HEADINGS["education"][s])
    edus: list[tuple[dict[str, Any], str]] = []
    for n, e in enumerate(p.edu):
        label = {
            "bachelor": "BSc (Hons) in {f}" if e["field"] else "Bachelor of Science",
            "master": "MSc in {f}",
            "higher_diploma": "Higher National Diploma in {f}",
            "school": "GCE Advanced Level",
        }[e["level"]].format(f=e["field"])
        when = {"completed": "2012 - 2016", "expected": "Expected 2027",
                "incomplete": "2012 - 2014 (not completed)"}[e["status"]]  # fmt: skip
        line = f"{label} | {e['inst']} | {when}"
        doc.text(line)
        edus.append(
            (
                {
                    "record_id": f"edu-{n + 1:03d}", "qualification": label,
                    "qualification_type": e["level"], "field_of_study": e["field"],
                    "institution": e["inst"], "completion_status": e["status"],
                },
                line,
            )
        )  # fmt: skip

    # certifications and courses
    courses = [k for k in by_state.get("training", []) if not any(c["skill"] == k for c in p.certs)]
    certs: list[tuple[dict[str, Any], str]] = []
    if p.certs or courses:
        doc.heading(ms.CV_HEADINGS["certifications"][s])
        status = {"completed": "completed", "in_progress": "in_progress", "expired": "expired",
                  "course": "training_course"}  # fmt: skip
        tail = {"completed": "2022", "in_progress": "In progress", "expired": "Expired 2021",
                "course": "2023"}  # fmt: skip
        for c in p.certs:
            shown = c["name"] + (" preparation course" if c["case"] == "course" else "")
            line = f"{shown} | {c['issuer']} | {tail[c['case']]}"
            doc.text(line)
            certs.append(({"record_id": f"cert-{len(certs) + 1:03d}", "name": shown,
                           "issuer": c["issuer"], "certification_status": status[c["case"]]}, line))  # fmt: skip
            if c["skill"]:
                ctx = {"course": "training", "in_progress": "learning"}.get(c["case"])
                note(c["skill"], ctx or "certification", line)
        for k in courses:
            line = ms.COURSE[split].format(a=p.forms[k])
            doc.text(line)
            certs.append(({"record_id": f"cert-{len(certs) + 1:03d}",
                           "name": line.split(" (")[0], "certification_status": "training_course"},
                          line))  # fmt: skip
            note(k, "training", line)
    if p.langs:
        doc.heading(ms.CV_HEADINGS["languages"][s])
        for lang, level, _ in p.langs:
            doc.text(f"{lang} ({level})" if level else lang)

    text = doc.plain()
    loc = Located(text, "plain_text")
    agg = {"activity": "demonstrated", "claim": "listed", "certified": "certified",
           "training": "education_or_training", "third_party": "third_party_only",
           "negated": "negated_only", "learning": "learning_only", "conflict": "conflicting"}  # fmt: skip
    entities = []
    for k, found in mentions.items():
        st = p.soft.get(k) or p.skills[k]
        occs = []
        form = p.forms.get(k)
        for ctx, line, rec in found:
            shown = form if form and form in line else SOFT.get(k, "")
            snippet = shown if shown and shown in line else line
            occs.append({
                "surface_form": snippet, "match_method": "exact", "matched_alias": snippet,
                "context": ctx, "record_id": rec, "section_type": "unclassified",
                "context_cue": line if ctx == "negated" else None, "evidence": loc.ev(line, snippet),
            })  # fmt: skip
        status_ = agg.get(st, st)
        entity: dict[str, Any] = {
            "skill_id": k, "canonical_name": form or SOFT.get(k, "leadership"),
            "category": "soft" if k in p.soft else "technical", "taxonomy_source": "gold",
            "evidence_status": status_, "occurrences": occs, "distinct_context_count": 1,
            "is_asserted": status_ in {"demonstrated", "listed", "certified",
                                       "education_or_training"},
        }  # fmt: skip
        if k in p.skill_years:
            entity["explicit_skill_duration"] = duration(
                p.skill_years[k] * 12, "explicit_statement"
            )
        recs = sorted({r for c, _, r in found if r and c == "work_experience"})
        entity["experience"] = [
            {"kind": "role_associated", "record_id": r, "duration": duration(12, "role")}
            for r in recs
        ]
        entities.append(SkillEntity.model_validate(entity))
    profile = CandidateProfile(
        skills=entities,
        employment=[
            EmploymentRecord.model_validate({**job, "evidence": [loc.ev(head, title)]})
            for job, head, title in loc_jobs
        ],
        education=[
            EducationRecord.model_validate({**e, "evidence": [loc.ev(line)]}) for e, line in edus
        ],
        certifications=[
            CertificationRecord.model_validate({**c, "evidence": [loc.ev(line)]})
            for c, line in certs
        ],
        languages=[
            LanguageRecord.model_validate(
                {"record_id": f"lang-{n + 1:03d}", "language": lang, "proficiency_text": level,
                 "normalized_proficiency": norm,
                 "evidence": [loc.ev(f"{lang} ({level})" if level else lang)]}
            )
            for n, (lang, level, norm) in enumerate(p.langs)
        ],
    )  # fmt: skip
    result = CVExtractionResult.model_validate(
        {
            "status": "partial" if p.incomplete else "clear",
            "is_complete": not p.incomplete,
            "profile": profile,
            "metadata": metadata("plain_text"),
        }
    )
    return text, result, doc


# ---------------------------------------------------------------------- job + labels
def group_label(relation: str, need: int | None, st: list[str]) -> str:
    """Expected group status, written from the labelling guide (not from engine code)."""
    ok = st.count("confirmed")
    unknown = sum(x in {"insufficient_information", "ambiguous"} for x in st)
    some = ok or "partial" in st
    if relation == "any_of":
        if ok >= (need or 1):
            return "confirmed"
        if unknown and (ok + unknown >= (need or 1) or not some):
            return "insufficient_information"
        if some:
            return "partial"
    else:
        if ok == len(st):
            return "confirmed"
        if unknown and ok + unknown == len(st):
            return "insufficient_information"
        if some:
            return "partial"
        if unknown:
            return "insufficient_information"
    if "related" in st:
        return "related"
    return "contradiction" if "contradiction" in st else "not_evidenced"


def render_job(p: Pair) -> tuple[str, JobExtractionResult]:
    duties, required, preferred = ms.JD_HEADINGS[p.split]
    blocks = [p.job_title, ""]
    for section, heading in (("duty", duties), ("required", required), ("preferred", preferred)):
        lines = [ln for ln in p.lines if ln["section"] == section]
        if lines:
            blocks += [heading, *(f"- {ln['text']}" for ln in lines), ""]
    text = "\n".join(blocks).strip() + "\n"
    loc = Located(text, "job_description_text")
    reqs: list[dict[str, Any]] = []
    groups: list[dict[str, Any]] = []

    def add(ln: dict[str, Any], key: list[Any], expected: str, snippet: str, category: str,
            facets: list[str], **fields: Any) -> str:  # fmt: skip
        rid = f"req-{len(reqs) + 1:03d}"
        priority = {"duty": "unspecified"}.get(ln["section"], ln["section"])
        reqs.append({
            "requirement_id": rid, "category": category, "original_text": snippet,
            "clause_text": ln["text"], "normalized_text": snippet.casefold(),
            "priority": priority, "priority_basis": "section_heading",
            "is_explicit": ln["section"] != "duty", "evidence": [loc.ev(ln["text"], snippet)],
            **fields,
        })  # fmt: skip
        p.gold_req.append({"id": rid, "key": key, "expected": expected, "category": category,
                           "priority": priority, "facets": facets, "text": snippet})  # fmt: skip
        return rid

    for section in ("duty", "required", "preferred"):
        for ln in (x for x in p.lines if x["section"] == section):
            ids = []
            t = ln["text"]
            for r in ln["reqs"]:
                kind = r["kind"]
                if kind in {"skill", "soft"}:
                    k = r["skill"]
                    if kind == "soft":
                        expected, state = ms.SOFT_LABEL[p.soft[k]], p.soft[k]
                        if expected == "not_evidenced" and p.incomplete:
                            expected = "insufficient_information"
                        category = "soft_skill"
                    else:
                        table = dict(ms.DUTY_LABEL if r["duty"] else ms.TECHNICAL_LABEL)
                        table["certified"] = "partial" if r["duty"] else "confirmed"
                        expected, state = p.label(k, table), p.skills[k]
                        category = "technical_skill"
                    facets = [f"state:{state}"] + (["alias"] if r.get("alias") else [])
                    ids.append(add(ln, ["skill", k, r.get("duty", False)], expected, r["form"],
                                   category, facets, canonical_skill_id=k, canonical_name=r["form"]))  # fmt: skip
                elif kind == "skill_years":
                    k = r["skill"]
                    expected = {"enough": "confirmed", "short": "partial", "role_only": "partial",
                                "absent": p.label(k, ms.TECHNICAL_LABEL)}[r["case"]]  # fmt: skip
                    exp = {"min_years": r["years"], "experience_type": "skill_specific",
                           "associated_skill_ids": [k], "original_text": t.rstrip(".")}  # fmt: skip
                    ids.append(add(ln, ["experience", float(r["years"]), [k]], expected,
                                   t.rstrip("."), "work_experience",
                                   ["skill_specific", f"case:{r['case']}"], experience=exp))  # fmt: skip
                elif kind == "years":
                    exp = {"min_years": r["years"], "max_years": r["max"],
                           "experience_type": "general", "associated_role": r["role"],
                           "original_text": t.rstrip(".")}  # fmt: skip
                    ids.append(add(ln, ["experience", float(r["years"]), []], r["expected"],
                                   t.rstrip("."), "work_experience", ["general"], experience=exp))  # fmt: skip
                elif kind == "no_experience":
                    exp = {"min_years": 0, "experience_type": "none_required", "original_text": t}
                    ids.append(add(ln, ["experience", 0.0, []], r["expected"], t.rstrip("."),
                                   "work_experience", ["none_required"], experience=exp,
                                   polarity="negated"))  # fmt: skip
                elif kind == "education":
                    ids.append(add(ln, ["education", r["level"]], r["expected"], r["text"],
                                   "education", [f"case:{r['case']}"], qualification=r["text"],
                                   qualification_level=r["level"]))  # fmt: skip
                elif kind == "certification":
                    ids.append(add(ln, ["certification"], r["expected"], r["text"],
                                   "certification", [f"case:{r['case']}"], certification=r["text"]))  # fmt: skip
                elif kind == "language":
                    ids.append(add(ln, ["language", r["language"]], r["expected"], r["language"],
                                   "language", [], language=r["language"]))  # fmt: skip
                else:
                    expected = r["expected"]
                    ids.append(add(ln, ["duty", t.rstrip(".")], expected, t, "responsibility", []))
            if ln["group"]:
                g = ln["group"]
                st = [q["expected"] for q in p.gold_req if q["id"] in ids]
                gid = f"grp-{len(groups) + 1:03d}"
                groups.append({
                    "group_id": gid, "relation": g["relation"], "member_ids": ids,
                    "min_count": g["min"], "basis": "gold", "evidence": [loc.ev(t)],
                    "priority": reqs[-1]["priority"],
                })  # fmt: skip
                keys = [q["key"] for q in p.gold_req if q["id"] in ids]
                p.gold_grp.append({"id": gid, "relation": g["relation"], "min": g["min"],
                                   "members": keys,
                                   "expected": group_label(g["relation"], g["min"], st)})  # fmt: skip
    profile = JobDescriptionProfile.model_validate(
        {"title": p.job_title, "requirements": reqs, "groups": groups}
    )
    return text, JobExtractionResult.model_validate(
        {"status": "clear", "profile": profile, "metadata": metadata("job_description_text")}
    )


def add_scanned_page(pdf: bytes) -> bytes:
    """Append an image-only page (text the parser cannot read without OCR)."""
    from PIL import Image, ImageDraw
    from pypdf import PdfReader, PdfWriter
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    image = Image.new("RGB", (1000, 1400), "white")
    draw = ImageDraw.Draw(image)
    for n in range(30):
        draw.text((60, 60 + 40 * n), "Scanned line of additional information", fill="black")
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(595, 842), invariant=1)
    c.drawImage(ImageReader(image), 0, 0, 595, 842)
    c.save()
    writer = PdfWriter()
    for source in (pdf, buf.getvalue()):
        for page in PdfReader(io.BytesIO(source)).pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def stable_zip(data: bytes) -> bytes:
    """Rewrite a DOCX with fixed zip timestamps so that regeneration is byte-identical."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            info = zipfile.ZipInfo(item.filename, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(info, src.read(item))
    return out.getvalue()


def generate(split: str, out_root: Path = OUT) -> dict[str, Any]:
    n, seed = SPLITS[split]
    out = out_root / split
    for sub in ("pairs", "pdf", "docx"):
        (out / sub).mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    stats: dict[str, Counter[str]] = {"status": Counter(), "category": Counter(), "domain": Counter(),
                                      "tags": Counter(), "groups": Counter()}  # fmt: skip
    for i in range(n):
        rng = random.Random(seed + i)
        p = build(i, split, rng)
        pid = f"pair-{split}-{i:03d}"
        # The job is labelled first: labels depend only on the collected facts.
        cv_text, cv, doc = render_cv(p)
        job_text, job = render_job(p)
        payload = {
            "id": pid, "domain": p.domain, "tags": p.tags, "incomplete_cv": p.incomplete,
            "cv_text": cv_text, "job_text": job_text,
            "cv": cv.model_dump(mode="json"), "job": job.model_dump(mode="json"),
            "requirements": p.gold_req, "groups": p.gold_grp,
            "keyword_stuffing": p.repeat is not None,
        }  # fmt: skip
        raw = json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True).encode()
        (out / "pairs" / f"{pid}.json").write_bytes(raw)
        digest.update(raw)
        pdf = render_pdf(doc)
        (out / "pdf" / f"{pid}.pdf").write_bytes(add_scanned_page(pdf) if p.incomplete else pdf)
        if not p.incomplete:  # an image-only page has no DOCX counterpart
            (out / "docx" / f"{pid}.docx").write_bytes(stable_zip(render_docx(doc)))
        stats["domain"][p.domain] += 1
        stats["tags"].update(p.tags)
        stats["groups"].update(g["relation"] for g in p.gold_grp)
        for q in p.gold_req:
            stats["status"][q["expected"]] += 1
            stats["category"][q["category"]] += 1
    documents = hashlib.sha256()
    for path in sorted(q for sub in ("pdf", "docx") for q in (out / sub).iterdir()):
        documents.update(path.name.encode() + hashlib.sha256(path.read_bytes()).digest())
    manifest = {
        "dataset": "matching_v1", "version": DATASET_VERSION, "split": split, "seed": seed,
        "pairs": n, "requirement_decisions": sum(stats["status"].values()),
        "group_decisions": sum(stats["groups"].values()),
        "reference_date": REFERENCE_DATE.isoformat(), "pairs_sha256": digest.hexdigest(),
        "documents_sha256": documents.hexdigest(),
        "labels": "synthetic; machine-generated by construction; not human-reviewed; "
        "generator and engine share an author",
        **{k: dict(sorted(v.items())) for k, v in stats.items()},
    }  # fmt: skip
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", required=True, choices=list(SPLITS))
    args = ap.parse_args()
    if args.split == "test" and not (ROOT / "evaluation/benchmarks/freeze/phase4.json").is_file():
        raise SystemExit("the test split is generated only after the Phase 4 freeze")
    print(json.dumps(generate(args.split), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
