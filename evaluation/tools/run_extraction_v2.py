"""Compare extraction configurations on extraction_v2 (Phase 8, step 8.5).

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_extraction_v2.py dev --show
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_extraction_v2.py test --out step85

The cases are synthetic and were labelled by the author of the rules; nobody else reviewed them.
Each case is a job description or a CV with its labels under the line they belong to
(evaluation/datasets/extraction_v2/README.md). PDF and DOCX cases are drawn and parsed first.
An existing result file is never overwritten.
"""

# ruff: noqa: E402, I001 - the project root must be importable first

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from math import sqrt
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.domain.job import JobDescriptionInput, JobExtractionResult, JobRequirement
from ats_engine.extraction.cv_extractor import iter_evidence
from ats_engine.extraction.service import ExtractionService
from ats_engine.extraction.text import evidence_is_valid
from ats_engine.parsing.service import DocumentParsingService
from tests.eligibility.documents import docx, pdf

DATA = ROOT / "evaluation" / "datasets" / "extraction_v2"
OUT = ROOT / "evaluation" / "benchmarks" / "extraction_v2"
REF = date(2026, 6, 30)
CATEGORIES = {
    "skill": {"technical_skill", "soft_skill", "domain_knowledge"},
    "exp": {"work_experience"},
    "edu": {"education"},
    "cert": {"certification"},
    "lang": {"language"},
    "resp": {"responsibility"},
    "other": {"other"},
}
_KV = re.compile(r"(\w+)=(.*?)(?=\s+\w+=|$)")
_BULLET = re.compile(r"^\s*(?:[-*•]\s+|\d+[.)]\s+)")


@dataclass
class Label:
    kind: str  # "S" section, ">" requirement, "G" group, "L" level, "E" education, "C" certificate
    parts: list[str]
    kv: dict[str, str]
    line: int  # index of the text line it belongs to
    span: tuple[int, int] = (0, 0)

    @property
    def token(self) -> str:
        """The name of a requirement label inside a group label."""
        cat, name = self.parts[0], self.parts[1]
        name = name.removeprefix("role:")
        return {"skill": name, "edu": "edu", "exp": f"exp:{name}"}.get(cat, f"{cat}:{name}")


@dataclass
class Case:
    case_id: str
    domain: str
    fmt: str
    lines: list[str] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    text: str = ""
    document: Any = None

    def of(self, kind: str) -> list[Label]:
        return [x for x in self.labels if x.kind == kind]


def load(split: str, what: str) -> list[Case]:
    cases: list[Case] = []
    for raw in (DATA / f"{split}_{what}.txt").read_text(encoding="utf-8").splitlines():
        if raw.startswith("@@ "):
            cases.append(Case(*(p.strip() for p in raw[3:].split("|"))))
        elif m := re.match(r"=([S>GLEC]) (.*)", raw):
            parts = [p.strip() for p in m[2].split(" | ")]
            has_kv = m[1] == ">" and len(parts) > 3
            kv = dict(_KV.findall(parts.pop())) if has_kv else {}
            cases[-1].labels.append(Label(m[1], parts, kv, len(cases[-1].lines) - 1))
        else:
            cases[-1].lines.append(raw)
    return cases


def render(case: Case, parser: DocumentParsingService) -> None:
    """The text the extractor reads, and where each labelled line is in it."""
    heads = {x.line for x in case.of("S")}
    if case.fmt == "text":
        case.text = "\n".join(case.lines)
    else:
        draw = {"pdf": pdf, "docx": docx}[case.fmt]
        rows = [
            (t, 13 if i in heads or not i else 10, i in heads or not i, "normal")
            for i, t in enumerate(case.lines)
            if t.strip()
        ]
        case.document = parser.parse_upload(f"case.{case.fmt}", draw(rows))
        case.text = case.document.normalized_text
    keep = [i for i, ch in enumerate(case.text) if not ch.isspace()]
    flat = "".join(case.text[i] for i in keep)
    at, spans = 0, {}
    for i, line in enumerate(case.lines):
        wanted = "".join(_BULLET.sub("", line).split())
        found = flat.find(wanted, at) if wanted else -1
        if found >= 0:
            spans[i] = (keep[found], keep[found + len(wanted) - 1] + 1)
            at = found + len(wanted)
    for label in case.labels:
        if label.line not in spans:
            raise SystemExit(
                f"{case.case_id}: line not found in the text: {case.lines[label.line]}"
            )
        label.span = spans[label.line]
        before = label.line - 1  # "...results to / non-technical colleagues": a wrapped statement
        if before in spans and case.lines[label.line].startswith("   "):
            label.span = (spans[before][0], label.span[1])


# ------------------------------------------------------------------------------- job scoring
def _names(req: JobRequirement, names: dict[str, str]) -> set[str]:
    return {names[s] for s in req.experience.associated_skill_ids} if req.experience else set()


def _fits(label: Label, req: JobRequirement, names: dict[str, str]) -> bool:
    cat, name = label.parts[0], label.parts[1]
    start = req.evidence[0].span.start if req.evidence[0].span else -1
    if req.category.value not in CATEGORIES[cat] or not label.span[0] <= start < label.span[1]:
        return False
    if cat == "skill":
        return req.canonical_name == name
    if cat == "lang":
        return req.language == name
    if cat == "cert":
        return set(name.casefold().split()) <= set(
            re.findall(r"[\w+]+", (req.certification or "").casefold())
        )
    if cat == "exp" and req.experience:
        kind = req.experience.experience_type
        if name == "none" or kind == "none_required":
            return name == "none" and kind == "none_required"
        same_length = _months(req.experience.min_years) == _want(label, "min")
        if name in {"equivalent", "relevant"}:
            return same_length
        if name.startswith("role:"):
            return name[5:].casefold() in req.clause_text.casefold()
        return bool(_names(req, names) & set(name.split(", "))) or (
            same_length and not req.experience.associated_skill_ids
        )
    return cat != "other" or name.casefold() in req.clause_text.casefold()


def _months(years: float | None) -> int | None:
    return None if years is None else round(years * 12)


def _want(label: Label, key: str) -> int | None:
    return int(label.kv[key]) if key in label.kv else None


def _same_words(a: str | None, b: str | None) -> bool:
    x, y = (set(re.findall(r"\w+", (t or "").casefold())) for t in (a, b))
    return x == y if not x or not y else len(x & y) / len(x | y) >= 0.75


def _group_label(text: str) -> tuple[Any, ...]:
    """``ALL(A, ANY2(B, C))`` as a nested, order-free structure."""
    tokens = re.findall(r"ALL\(|ANY\d?\(|\)|,|[^(),]+", re.sub(r",\s+", ",", text))
    stack: list[list[Any]] = [[]]
    for tok in tokens:
        if tok.endswith("("):
            stack.append([tok[:-1]])
        elif tok == ")":
            head, *members = stack.pop()
            stack[-1].append((head if head != "ANY1" else "ANY", frozenset(members)))
        elif tok.strip() and tok != ",":
            stack[-1].append(tok.strip())
    result: tuple[Any, ...] = stack[0][0]
    return result


def _group_found(result: JobExtractionResult, tokens: dict[str, str], gid: str) -> Any:
    group = next(g for g in result.profile.groups if g.group_id == gid)
    ids = {g.group_id for g in result.profile.groups}
    members = frozenset(
        _group_found(result, tokens, m) if m in ids else tokens.get(m, f"?{m}")
        for m in group.member_ids
    )
    n = group.min_count or 1
    head = {"all_of": "ALL", "ambiguous": "MIX"}.get(
        group.relation.value, "ANY" if n == 1 else f"ANY{n}"
    )
    return head, members


class Score:
    """Counts per case, so that intervals can be drawn over whole documents."""

    def __init__(self) -> None:
        self.cases: list[Counter[str]] = []
        self.priority: list[list[tuple[str, str]]] = []
        self.domains: list[str] = []
        self.errors: list[str] = []

    def job(self, case: Case, result: JobExtractionResult, names: dict[str, str]) -> None:
        n: Counter[str] = Counter()
        pairs: list[tuple[str, str]] = []
        reqs = list(result.profile.requirements)
        say = self.errors.append
        wanted = case.of(">")
        used: dict[int, Label] = {}
        found: dict[int, JobRequirement] = {}
        for k, label in enumerate(wanted):
            hit = next(
                (i for i, r in enumerate(reqs) if i not in used and _fits(label, r, names)), None
            )
            if hit is not None:
                used[hit] = label
                found[k] = reqs[hit]
        experienced = {(r.clause_text, s) for r in reqs for s in _names(r, names)}
        for i, r in enumerate(reqs):
            if i in used:
                n["req_tp"] += 1
            elif not r.is_explicit or (r.clause_text, r.canonical_name or "") in experienced:
                n["companions"] += (
                    1  # named inside a duty, or by the length of experience next to it
                )
            else:
                n["req_fp"] += 1
                say(
                    f"{case.case_id} EXTRA {r.category.value} '{r.original_text}' {r.priority.value}"
                )
        unresolved = getattr(getattr(result, "completeness", None), "unresolved", [])
        for k, label in enumerate(wanted):
            r = found.get(k)
            cat, name = label.parts[:2]
            if r is None:
                n["req_fn"] += 1
                flagged = any(
                    u.span.start < label.span[1] and u.span.end > label.span[0] for u in unresolved
                )
                n["missed_and_reported"] += flagged
                n["cond_fn"] += "cond" in label.kv
                say(f"{case.case_id} MISSED {cat} '{name}' in '{case.lines[label.line]}'")
                if cat == "skill":
                    wrong = any(
                        i not in used and x.canonical_name and _on(label, x)
                        for i, x in enumerate(reqs)
                    )
                    n["norm_wrong"] += wrong
                continue
            checks: dict[str, bool] = {"priority": r.priority.value == label.parts[2]}
            pairs.append((label.parts[2], r.priority.value))
            if cat == "skill":
                n["norm_ok"] += 1
            cond = label.kv.get("cond")
            checks["condition"] = _same_words(cond, r.condition)
            if cond or r.condition:
                n["cond_tp"] += bool(cond and checks["condition"])
                n["cond_fn"] += bool(cond and not checks["condition"])
                n["cond_fp"] += bool(r.condition and not checks["condition"])
            if cat == "exp" and r.experience and name != "none":
                lengths = (_months(r.experience.min_years), _months(r.experience.max_years))
                checks["length"] = lengths == (_want(label, "min"), _want(label, "max"))
                n["length_n"] += 1
                n["length_ok"] += checks["length"]
                if "type" in label.kv:
                    checks["type"] = r.experience.experience_type == label.kv["type"]
                if not name.startswith("role:") and name not in {"equivalent", "relevant"}:
                    checks["subject"] = _names(r, names) == set(name.split(", "))
            if cat == "edu":
                checks["level"] = (r.qualification_level or "-") == name
                if "field" in label.kv:
                    checks["field"] = label.kv["field"] in (r.qualification or "")
            for key in ("depth", "level"):
                if key in label.kv:
                    got = getattr(getattr(r, "qualifiers", None), key, None) or ""
                    ok = label.kv[key] in str(got).casefold()
                    n[f"{key}_n"] += 1
                    n[f"{key}_ok"] += ok
                    checks[key] = ok
            n["exact"] += all(checks.values())
            if bad := [k for k, ok in checks.items() if not ok]:
                say(
                    f"{case.case_id} {'/'.join(bad)} {cat} '{name}': wanted {label.parts[2:]} "
                    f"{label.kv}; got {r.priority.value} cond={r.condition} "
                    f"{r.experience and (r.experience.min_years, r.experience.max_years, r.experience.experience_type)}"
                    f" {getattr(r, 'qualifiers', None)}"
                )
        n["req_n"] = len(wanted)
        self._groups(case, result, reqs, used, n)
        self._sections(case, result, n)
        spans = [e for r in reqs for e in r.evidence]
        spans += [e for r in reqs if (e := getattr(r, "condition_evidence", None)) is not None]
        spans += [e for g in result.profile.groups for e in g.evidence]
        n["evidence_n"] = len(spans)
        n["evidence_ok"] = sum(evidence_is_valid(case.text, e) for e in spans)
        self.cases.append(n)
        self.priority.append(pairs)
        self.domains.append(case.domain)

    def _groups(
        self,
        case: Case,
        result: JobExtractionResult,
        reqs: list[JobRequirement],
        used: dict[int, Label],
        n: Counter[str],
    ) -> None:
        tokens = {reqs[i].requirement_id: x.token for i, x in used.items()}
        for r in reqs:
            tokens.setdefault(r.requirement_id, r.canonical_name or f"?{r.original_text}")
        nested = {m for g in result.profile.groups for m in g.member_ids}
        got = [
            (_group_found(result, tokens, g.group_id), g.priority.value)
            for g in result.profile.groups
            if g.group_id not in nested
        ]
        for label in case.of("G"):
            want = (_group_label(label.parts[0]), label.parts[1])
            if want in got:
                got.remove(want)
                n["group_tp"] += 1
            else:
                n["group_fn"] += 1
                self.errors.append(f"{case.case_id} GROUP missing {label.parts}")
        n["group_fp"] += len(got)
        self.errors += [f"{case.case_id} GROUP extra {g}" for g in got]

    def _sections(self, case: Case, result: JobExtractionResult, n: Counter[str]) -> None:
        got = [(s.section_type.value, s.char_start) for s in result.profile.sections if s.heading]
        for label in case.of("S"):
            hit = next(
                (
                    g
                    for g in got
                    if g[0] == label.parts[0] and label.span[0] - 8 <= g[1] < label.span[1]
                ),
                None,
            )
            if hit:
                got.remove(hit)
                n["section_tp"] += 1
            else:
                n["section_fn"] += 1
                self.errors.append(f"{case.case_id} SECTION missing '{case.lines[label.line]}'")
        n["section_fp"] += len(got)
        self.errors += [f"{case.case_id} SECTION extra {g}" for g in got]

    def cv(self, case: Case, result: Any) -> None:
        n: Counter[str] = Counter()
        say = self.errors.append
        skills = {s.canonical_name: s for s in result.profile.skills}
        for label in case.of("L"):
            name, level, status = label.parts
            s = skills.pop(name, None)
            stated = " ".join(s.self_reported_proficiency).casefold() if s else ""
            ok = (
                s is not None
                # "listed", "uncertain" and "demonstrated" depend on the rest of the CV; learning
                # must not be read as having the skill, and the other way round
                and (s.evidence_status.value == "learning_only") == (status == "learning_only")
                and (status == "learning_only" or level.casefold() in stated)
            )
            n["cv_level_n"] += 1
            n["cv_level_ok"] += ok
            n["cv_skill_found"] += s is not None
            if not ok:
                say(
                    f"{case.case_id} LEVEL {label.parts}: {s and (s.evidence_status.value, stated)}"
                )
        for name, s in skills.items():
            if s.self_reported_proficiency:
                n["cv_level_fp"] += 1
                say(f"{case.case_id} LEVEL extra {name} {s.self_reported_proficiency}")
        edu = [
            (
                e.qualification_type.value,
                e.field_of_study or "-",
                (e.institution or "-"),
                e.completion_status.value,
            )
            for e in result.profile.education
        ]
        _strict(case, "edu", [tuple(x.parts) for x in case.of("E")], edu, n, say)
        certs = [
            (
                c.name,
                "exam_passed"
                if getattr(c, "exam_result", None) == "passed"
                and c.certification_status.value == "unknown"
                else c.certification_status.value,
            )
            for c in result.profile.certifications
        ]
        _strict(case, "cert", [tuple(x.parts) for x in case.of("C")], certs, n, say)
        spans = list(iter_evidence(result.profile, result.contact))
        n["evidence_n"] = len(spans)
        n["evidence_ok"] = sum(evidence_is_valid(case.text, e) for e in spans)
        self.cases.append(n)
        self.priority.append([])
        self.domains.append(case.domain)

    # --------------------------------------------------------------------------- summary
    def summary(self) -> dict[str, Any]:
        t: Counter[str] = Counter()
        for c in self.cases:
            t.update(c)
        out: dict[str, Any] = {}
        for name, key in (
            ("requirements", "req"),
            ("groups", "group"),
            ("sections", "section"),
            ("conditionals", "cond"),
            ("cv_education", "edu"),
            ("cv_certifications", "cert"),
        ):
            if sum(t[f"{key}_{x}"] for x in ("tp", "fp", "fn")):
                out[name] = self._prf(t, key)
        for name, good, total in (
            ("requirements_exactly_complete", "exact", "req_n"),
            ("stated_lengths", "length_ok", "length_n"),
            ("kind_of_knowledge_asked", "depth_ok", "depth_n"),
            ("requested_level", "level_ok", "level_n"),
            ("missed_requirements_reported_as_unresolved", "missed_and_reported", "req_fn"),
            ("cv_skill_levels", "cv_level_ok", "cv_level_n"),
            ("evidence_spans_valid", "evidence_ok", "evidence_n"),
        ):
            if t[total]:
                out[name] = proportion(t[good], t[total])
        if t["norm_ok"]:
            out["skill_normalisation"] = proportion(t["norm_ok"], t["norm_ok"] + t["norm_wrong"])
        out["cv_levels_not_in_the_text"] = t["cv_level_fp"]
        pairs = [p for c in self.priority for p in c]
        if pairs:
            out["priority"] = self._priority(pairs)
        by_domain: dict[str, Counter[str]] = defaultdict(Counter)
        for d, c in zip(self.domains, self.cases, strict=True):
            by_domain[d].update(c)
        out["requirement_f1_by_occupation"] = {
            d: _f1(c, "req") for d, c in sorted(by_domain.items()) if c["req_n"]
        }
        return out

    def _prf(self, t: Counter[str], key: str) -> dict[str, Any]:
        tp, fp, fn = (t[f"{key}_{x}"] for x in ("tp", "fp", "fn"))
        return {
            "true_positives": tp,
            "false_positives": fp,
            "false_negatives": fn,
            "precision": proportion(tp, tp + fp),
            "recall": proportion(tp, tp + fn),
            "f1": _f1(t, key),
            "f1_interval_95": self._bootstrap(lambda c, _p: _f1(c, key)),
        }

    def _priority(self, pairs: list[tuple[str, str]]) -> dict[str, Any]:
        return {
            **proportion(sum(a == b for a, b in pairs), len(pairs)),
            "macro_f1": _macro(pairs),
            "macro_f1_interval_95": self._bootstrap(lambda _c, p: _macro(p)),
            "confusion": {f"{a} -> {b}": k for (a, b), k in sorted(Counter(pairs).items())},
        }

    def _bootstrap(
        self, metric: Callable[[Counter[str], list[tuple[str, str]]], float | None]
    ) -> list[float] | None:
        """Percentile interval over resampled documents (500 draws, fixed seed)."""
        rng, values = random.Random(85), []
        for _ in range(500):
            picks = rng.choices(range(len(self.cases)), k=len(self.cases))
            t: Counter[str] = Counter()
            for i in picks:
                t.update(self.cases[i])
            value = metric(t, [p for i in picks for p in self.priority[i]])
            if value is not None:
                values.append(value)
        values.sort()
        return [values[int(len(values) * q)] for q in (0.025, 0.975)] if values else None


def _on(label: Label, req: JobRequirement) -> bool:
    span = req.evidence[0].span
    return span is not None and label.span[0] <= span.start < label.span[1]


def _strict(
    case: Case,
    key: str,
    wanted: list[tuple[str, ...]],
    got: list[tuple[str, ...]],
    n: Counter[str],
    say: Callable[[str], None],
) -> None:
    """A record counts when its name and status are right (certificates may have a longer name)."""
    left = list(got)
    for w in wanted:
        hit = next(
            (
                g
                for g in left
                if (w == g if key == "edu" else w[1] == g[1] and w[0].casefold() in g[0].casefold())
            ),
            None,
        )
        if hit is None:
            n[f"{key}_fn"] += 1
            say(f"{case.case_id} {key.upper()} missing {w}")
        else:
            left.remove(hit)
            n[f"{key}_tp"] += 1
    n[f"{key}_fp"] += len(left)
    for g in left:
        say(f"{case.case_id} {key.upper()} extra {g}")


def _f1(t: Counter[str], key: str) -> float | None:
    tp, wrong = t[f"{key}_tp"], t[f"{key}_fp"] + t[f"{key}_fn"]
    return round(2 * tp / (2 * tp + wrong), 4) if tp + wrong else None


def _macro(pairs: list[tuple[str, str]]) -> float | None:
    scores = []
    for c in {a for a, _ in pairs}:
        tp = sum(a == b == c for a, b in pairs)
        scores.append(2 * tp / (sum(a == c for a, _ in pairs) + sum(b == c for _, b in pairs)))
    return round(sum(scores) / len(scores), 4) if scores else None


def proportion(good: int, total: int) -> dict[str, Any]:
    if not total:
        return {"correct": 0, "n": 0, "rate": None}
    p, z = good / total, 1.96
    mid = (p + z * z / (2 * total)) / (1 + z * z / total)
    half = z * sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / (1 + z * z / total)
    return {
        "correct": good,
        "n": total,
        "rate": round(p, 4),
        "wilson_95": [round(max(0.0, mid - half), 4), round(min(1.0, mid + half), 4)],
    }


def run(version: str, jobs: list[Case], cvs: list[Case]) -> tuple[dict[str, Any], list[str]]:
    service = ExtractionService(
        Settings(environment=Environment.TEST, extraction_config_version=version)
    )
    names = {k: r.canonical_name for k, r in service.taxonomy.records.items()}
    job_score, cv_score = Score(), Score()
    same = 0
    for case in jobs:
        job = JobDescriptionInput(text=case.text)
        a, b = service.extract_job(job, REF), service.extract_job(job, REF)
        same += a.profile == b.profile
        job_score.job(case, a, names)
    for case in cvs:
        runs = [
            service.extract_cv(case.document, REF)
            if case.document
            else service.extract_cv_text(case.text, REF)
            for _ in range(2)
        ]
        same += runs[0].profile == runs[1].profile
        cv_score.cv(case, runs[0])
    return {
        "job_descriptions": job_score.summary(),
        "cvs": cv_score.summary(),
        "repeatability": proportion(same, len(jobs) + len(cvs)),
    }, [*job_score.errors, *cv_score.errors]


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    p.add_argument("split", choices=["dev", "val", "test"])
    p.add_argument("--versions", nargs="+", default=["1.0.0", "1.1.0"])
    p.add_argument("--show", action="store_true", help="print the errors of the last version")
    p.add_argument("--out", help="write evaluation/benchmarks/extraction_v2/OUT/results.json")
    args = p.parse_args()
    parser = DocumentParsingService(
        Settings(environment=Environment.TEST, parser_isolation=ParserIsolation.IN_PROCESS)
    )
    jobs, cvs = load(args.split, "jobs"), load(args.split, "cvs")
    for case in jobs + cvs:
        render(case, parser)
    report: dict[str, Any] = {
        "split": args.split,
        "labels": "synthetic, written by the author of the rules, not independently reviewed",
        "data_sha256": {
            f"{args.split}_{w}.txt": hashlib.sha256(
                (DATA / f"{args.split}_{w}.txt").read_bytes()
            ).hexdigest()
            for w in ("jobs", "cvs")
        },
        "job_descriptions": len(jobs),
        "cvs": len(cvs),
        "systems": {},
        "errors": {},
    }
    for version in args.versions:
        report["systems"][version], report["errors"][version] = run(version, jobs, cvs)
        print(f"== extraction {version}")
        for part in ("job_descriptions", "cvs"):
            for name, m in report["systems"][version][part].items():
                if isinstance(m, dict) and "f1" in m:
                    print(f"  {name:45} P {m['precision']['rate']} R {m['recall']['rate']} F1 {m['f1']}"
                          f"  ({m['true_positives']}/{m['false_positives']}/{m['false_negatives']})")  # fmt: skip
                elif isinstance(m, dict) and "rate" in m:
                    extra = f"  macro-F1 {m['macro_f1']}" if "macro_f1" in m else ""
                    print(f"  {name:45} {m['correct']}/{m['n']} {m['rate']}{extra}")
        print(f"  repeatability {report['systems'][version]['repeatability']['rate']}")
    if args.show:
        print("\n".join(report["errors"][args.versions[-1]]))
    if args.out:
        path = OUT / args.out / args.split / "results.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="\n") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        print(f"written: {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
