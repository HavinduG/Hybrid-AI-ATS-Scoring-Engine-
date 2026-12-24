"""Step 8.6: experience calculation on experience_v1 (synthetic, labelled by the author's AI
assistant; never human-reviewed).

The expected months are not taken from the engine: a label names calendar periods, and the
months are enumerated here one by one as a set.

    python -m evaluation.tools.run_experience_evaluation dev|val|test LABEL
        [--extraction 1.2.0] [--matching 1.4.0] [--errors]

The test split is run once, after the freeze (docs/EXPERIENCE_EVALUATION.md).
"""

from __future__ import annotations

import argparse
import io
import json
import logging
import math
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.domain.cv import CVExtractionResult, EmploymentRecord, EmploymentType
from ats_engine.domain.extraction import DatePrecision, DateRange, PartialDate
from ats_engine.domain.job import (
    ExperienceRequirement,
    JobDescriptionInput,
    JobExtractionResult,
    JobRequirement,
)
from ats_engine.extraction.dates import extended_dates, find_dates
from ats_engine.extraction.service import ExtractionService
from ats_engine.matching.experience_analysis import documented_work
from ats_engine.matching.service import MatchingService
from ats_engine.parsing.service import DocumentParsingService
from ats_engine.scoring.job_match import JobMatchScorer
from ats_engine.scoring.policy import load_scoring_policy

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "evaluation" / "datasets" / "experience_v1"
OUT = ROOT / "evaluation" / "benchmarks" / "experience_v1"
REF = date(2026, 6, 30)
NOW = "2026-06"
SCORING = {"1.1.0": "2.2.0", "1.2.0": "2.3.0", "1.3.0": "2.4.0", "1.4.0": "2.5.0"}


def month_set(period: str, certain: bool) -> set[int]:
    """The months of "2021-03..2023"; a bare year gives its last (first) month when certain."""
    a, b = (NOW if x == "now" else x for x in period.split(".."))

    def at(text: str, first: bool) -> int:
        y, _, m = text.partition("-")
        return int(y) * 12 + (int(m) - 1 if m else 0 if first else 11)

    end = min(at(b, certain), at(NOW, True))
    return set(range(at(a, not certain), end + 1))


def months(periods: list[str], certain: bool) -> int:
    return len(set().union(*(month_set(p, certain) for p in periods))) if periods else 0


def prop(good: int, total: int) -> dict[str, Any]:
    """Share with its 95% Wilson interval."""
    if not total:
        return {"value": None, "n": 0}
    p, z = good / total, 1.96
    d = 1 + z * z / total
    c, h = p + z * z / (2 * total), z * math.sqrt(p * (1 - p) / total + z * z / (4 * total**2))
    return {
        "value": round(100 * p, 1), "correct": good, "n": total,
        "ci95": [round(100 * (c - h) / d, 1), round(100 * (c + h) / d, 1)],
    }  # fmt: skip


def _pdf(text: str) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen.canvas import Canvas

    buffer = io.BytesIO()
    page = Canvas(buffer, pagesize=A4)
    y = 800
    for i, line in enumerate(text.splitlines()):
        blank_before = i and not text.splitlines()[i - 1].strip()
        heading = blank_before and line and not line.startswith("-") and len(line.split()) <= 3
        page.setFont("Helvetica-Bold" if heading or not i else "Helvetica", 13 if heading else 10)
        page.drawString(56, y, line)
        y -= 15
    page.save()
    return buffer.getvalue()


def _docx(text: str) -> bytes:
    from docx import Document

    doc = Document()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if not line.strip():
            continue
        if i and not lines[i - 1].strip() and not line.startswith("-") and len(line.split()) <= 3:
            doc.add_heading(line, 1)
        elif line.startswith("- "):
            doc.add_paragraph(line[2:], style="List Bullet")
        else:
            doc.add_paragraph(line)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


def settings(extraction: str, matching: str) -> Settings:
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        parser_isolation=ParserIsolation.IN_PROCESS,
        extraction_config_version=extraction,
        matching_config_version=matching,
        scoring_config_version=SCORING[matching],
    )


def ideal_job(asks: list[dict[str, Any]], job: JobExtractionResult) -> JobExtractionResult:
    """The requirements with the labelled bounds, so that only matching can be wrong."""
    by_line = {r.clause_text: r for r in job.profile.requirements if r.experience}
    fixed: list[JobRequirement] = []
    for r in job.profile.requirements:
        ask = next((a for a in asks if a["text"] == r.clause_text), None)
        if ask is None or r.experience is None or by_line[r.clause_text] is not r:
            fixed.append(r)
            continue
        low, high = ask["need"]
        if low and any(w in ask["text"].casefold() for w in ("more than", "over ")):
            low -= 1  # the policy adds the month
        exp = ExperienceRequirement(
            **r.experience.model_dump()
            | {"min_years": low / 12 if low else None, "max_years": high / 12 if high else None}
        )
        fixed.append(r.model_copy(update={"experience": exp}))
    return job.model_copy(
        update={"profile": job.profile.model_copy(update={"requirements": fixed})}
    )


def ideal_records(work: list[str], cv: CVExtractionResult) -> CVExtractionResult:
    """The labelled jobs and projects: an extracted record with a wrong period or type is
    corrected in order, a missing one is added."""
    profile = cv.profile
    spans = {s.record_id: s for s in documented_work(profile, REF).spans}
    records = [*profile.employment, *profile.projects]
    open_ids = [r.record_id for r in records]
    missing = []
    for item in work:
        kind, period = item.split()
        size = (months([period], True), months([period], False))
        hit = next(
            (i for i in open_ids if i in spans and spans[i].kind == kind
             and tuple(max(0, b - a + 1) for a, b in (spans[i].low, spans[i].high)) == size),
            None,
        )  # fmt: skip
        if hit is None:
            missing.append((kind, period))
        else:
            open_ids.remove(hit)
    jobs = list(profile.employment)
    for n, (kind, period) in enumerate(missing):
        if kind.endswith("project"):
            continue  # none was ever missing; a project needs no correction here
        a, b = period.split("..")

        def point(text: str) -> PartialDate:
            y, _, m = text.partition("-")
            return PartialDate(
                year=int(y), month=int(m) if m else None, original_text=text,
                precision=DatePrecision.MONTH if m else DatePrecision.YEAR,
            )  # fmt: skip

        fixed = {
            "period": DateRange(
                start=point(a), end=None if b == "now" else point(b), is_current=b == "now",
                original_text=period,
            ),
            "employment_type": EmploymentType("unspecified" if kind == "employment" else kind),
        }  # fmt: skip
        at = next((i for i, r in enumerate(jobs) if r.record_id in open_ids), None)
        if at is None:
            jobs.append(EmploymentRecord(record_id=f"emp-9{n:02d}", **fixed))  # type: ignore[arg-type]
        else:
            open_ids.remove(jobs[at].record_id)
            jobs[at] = jobs[at].model_copy(update=fixed)
    return cv.model_copy(update={"profile": profile.model_copy(update={"employment": jobs})})


def period_of(match: Any) -> tuple[int | None, int | None]:
    x = match.experience
    if x is None:
        return None, None
    if x.analysis is not None:
        return x.analysis.documented_months_min, x.analysis.documented_months_max
    return x.candidate_months_min, x.candidate_months_max


class Run:
    def __init__(self, extraction: str, matching: str, reference: bool = False) -> None:
        base = settings(extraction, matching)
        self.parser = DocumentParsingService(base)
        self.extraction = ExtractionService(base)
        self.engine = MatchingService(base, self.extraction).engine
        self.policy = load_scoring_policy(ROOT / "config" / "scoring", SCORING[matching])
        self.reference = reference
        self.errors: list[str] = []
        self.rows: list[dict[str, Any]] = []
        self.tally: dict[str, Counter[str]] = defaultdict(Counter)

    def _hit(self, name: str, ok: bool, error: str) -> None:
        self.tally[name]["n"] += 1
        self.tally[name]["ok"] += ok
        if not ok:
            self.errors.append(f"{name}: {error}")

    def dates(self, items: list[list[str | None]], extended: bool) -> None:
        for text, start, end in items:
            with extended_dates(extended):
                found = find_dates(str(text).rstrip())
            got: tuple[str | None, str | None] = (None, None)
            if len(found) == 1:
                r = found[0].range
                got = (r.start.iso if r.start else None, "now" if r.is_current else r.end.iso if r.end else None)  # fmt: skip
            self._hit("dates", got == (start, end), f"{text!r}: {got}")

    def case(self, case: dict[str, Any]) -> None:
        text = case["cv"]
        if case["format"] == "text":
            cv = self.extraction.extract_cv_text(text, REF)
        else:
            make, name = (_pdf, "cv.pdf") if case["format"] == "pdf" else (_docx, "cv.docx")
            document = self.parser.parse_upload(name, make(text))
            text = document.normalized_text
            cv = self.extraction.extract_cv(document, REF)
        self._records(case, cv)
        asks = case["ask"]
        job = JobDescriptionInput(
            text="Role\n\nRequirements\n" + "".join(f"- {a['text']}\n" for a in asks)
        )
        found = self.extraction.extract_job(job, REF)
        read = {r.clause_text: r.experience for r in found.profile.requirements if r.experience}
        if self.reference:
            found = ideal_job(asks, found)
            cv = ideal_records(case["work"], cv)
        report = self.engine.match(cv, found, REF, cv_text=text, job_text=job.text)
        by_text = {
            q.clause_text: m
            for q, m in zip(found.profile.requirements, report.requirement_matches, strict=True)
            if q.experience is not None
        }
        for a in asks:
            self._ask(case, a, by_text.get(a["text"]), read.get(a["text"]))
        self._integrity(case, report, text)
        score = JobMatchScorer().score(found, report, self.policy)
        self.rows[-1]["score"] = {
            "value": score.value,
            "coverage": score.coverage.ratio if score.coverage else None,
            "status": score.status.value,
            "bounds": [score.bounds.lower, score.bounds.upper] if score.bounds else None,
            "mandatory": score.mandatory.model_dump(mode="json") if score.mandatory else None,
        }

    def _records(self, case: dict[str, Any], cv: Any) -> None:
        got = Counter(
            (s.kind, *(max(0, i[1] - i[0] + 1) for i in (s.low, s.high)))
            for s in documented_work(cv.profile, REF).spans
        )
        want: Counter[tuple[str, int, int]] = Counter()
        for item in case["work"]:
            kind, period = item.split()
            want[kind, months([period], True), months([period], False)] += 1
        for key, n in want.items():
            for _ in range(n):
                ok = got[key] > 0
                got[key] -= ok
                self._hit("records", ok, f"{case['id']} {key} not found")
                kinds = {k for k, *m in got if got[k, *m] > 0 and tuple(m) == key[1:]}
                self._hit("types", ok or key[0] in kinds, f"{case['id']} {key}")
        extra = sum(n for n in got.values() if n > 0)
        self.tally["records"]["extra"] += extra
        if extra:
            self.errors.append(f"records: {case['id']} extra {+got}")

    def _ask(self, case: dict[str, Any], a: dict[str, Any], m: Any, req: Any) -> None:
        name = f"{case['id']} {a['text']!r}"
        low, high = months(a["counts"], True), months(a["counts"], False)
        need = [
            round(x * 12) if x is not None else None
            for x in ((req.min_years, req.max_years) if req else (None, None))
        ]
        if req and need[0] and any(w in a["text"].casefold() for w in ("more than", "over ")):
            need[0] += 1
        self._hit("constraints", need == a["need"], f"{name}: {need} for {a['need']}")
        status = m.status.value if m is not None else "not_found"
        got_low, got_high = period_of(m) if m is not None else (None, None)
        if "stated" in a and a["scope"] == "skill":  # the stated length is the documented one
            stated = m.experience.analysis if m is not None and m.experience else None
            self._hit(
                "stated",
                stated is not None and stated.stated_months == a["stated"],
                f"{name}: {stated.stated_months if stated else None}",
            )
        exact = (got_low or 0) == low and (got_high or 0) == high
        self._hit(
            f"duration_{a['scope']}", exact, f"{name}: {got_low}..{got_high} for {low}..{high}"
        )
        self._hit("duration_all", exact, "")
        self.errors.pop() if not exact else None
        if low == high and a["counts"]:
            self.tally["error_months"]["n"] += 1
            self.tally["error_months"]["sum"] += abs((got_low or 0) - low)
            self.tally["error_months"]["over"] += (got_low or 0) > low
            self.tally["error_months"]["under"] += (got_low or 0) < low
        self._hit(
            "status",
            status == a["status"],
            f"{name}: {status} for {a['status']} [{m.rule_ids if m else ''}]",
        )
        want_yes, got_yes = a["status"] == "confirmed", status == "confirmed"
        t = self.tally["confirmed"]
        t["tp"] += want_yes and got_yes
        t["fp"] += got_yes and not want_yes
        t["fn"] += want_yes and not got_yes
        t["unresolved"] += status in {"ambiguous", "insufficient_information", "not_found"}
        t["n"] += 1
        self.rows.append(
            {"id": case["id"], "text": a["text"], "scope": a["scope"], "tags": case["tags"], "status": status,
             "expected": a["status"], "months": [got_low, got_high], "expected_months": [low, high]}
        )  # fmt: skip

    def _integrity(self, case: dict[str, Any], report: Any, text: str) -> None:
        for m in report.requirement_matches:
            x = m.experience.analysis if m.experience else None
            parts = [*m.cv_evidence, *m.observations]
            if x is not None:
                parts += [i.evidence for i in x.counted_intervals if i.evidence is not None]
                self._hit(
                    "provenance",
                    all(i.evidence is not None for i in x.counted_intervals),
                    f"{case['id']} interval without evidence",
                )
            for e in parts:
                inside = e.span is not None and " ".join(e.snippet.split())[:60] in " ".join(
                    text[e.span.start : e.span.end + 60].split()
                )
                self._hit("evidence", inside, f"{case['id']} {e.snippet[:50]!r}")

    def summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            k: prop(v["ok"], v["n"]) for k, v in sorted(self.tally.items()) if "ok" in v
        }
        r = self.tally["records"]
        got = r["ok"] + r["extra"]
        out["records"] |= {"extra": r["extra"], "precision": prop(r["ok"], got)["value"]}
        c = self.tally["confirmed"]
        p = c["tp"] / (c["tp"] + c["fp"]) if c["tp"] + c["fp"] else 0.0
        q = c["tp"] / (c["tp"] + c["fn"]) if c["tp"] + c["fn"] else 0.0
        out["confirmed"] = {
            "precision": round(100 * p, 1), "recall": round(100 * q, 1),
            "f1": round(200 * p * q / (p + q), 1) if p + q else None,
            "false_confirmations": c["fp"], "false_downgrades": c["fn"],
            "unresolved": c["unresolved"], "n": c["n"],
        }  # fmt: skip
        e = self.tally["error_months"]
        out["exact_periods"] = {
            "mean_absolute_error_months": round(e["sum"] / e["n"], 2) if e["n"] else None,
            "overestimated": e["over"], "underestimated": e["under"], "n": e["n"],
        }  # fmt: skip
        scores = [r["score"] for r in self.rows if "score" in r]
        values = [s["value"] for s in scores if s["value"] is not None]
        out["scores"] = {
            "with_value": len(values), "cases": len(scores),
            "mean_value": round(sum(values) / len(values), 1) if values else None,
            "mean_coverage": round(sum(s["coverage"] or 0 for s in scores) / len(scores), 3),
        }  # fmt: skip
        return out


def run(split: str, extraction: str, matching: str, reference: bool = False) -> Run:
    data = yaml.safe_load((DATA / f"{split}.yaml").read_text(encoding="utf-8"))
    r = Run(extraction, matching, reference)
    r.dates(data["dates"], extraction >= "1.2.0")
    for case in data["cases"]:
        r.case(case)
    return r


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("split", choices=["dev", "val", "test"])
    parser.add_argument("label")
    parser.add_argument("--extraction", default="1.2.0")
    parser.add_argument("--matching", default="1.4.0")
    parser.add_argument(
        "--reference", action="store_true", help="use the labelled records and bounds"
    )
    parser.add_argument("--errors", action="store_true")
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    result = run(args.split, args.extraction, args.matching, args.reference)
    summary = {
        "dataset": f"experience_v1/{args.split}", "extraction": args.extraction, "matching": args.matching,
        "scoring": SCORING[args.matching], "reference_records": args.reference,
        "labels": "synthetic; written by an AI assistant; not reviewed by a human",
        "metrics": result.summary(),
    }  # fmt: skip
    folder = OUT / args.label / args.split
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "results.json").write_text(
        json.dumps(summary | {"rows": result.rows, "errors": result.errors}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8", newline="\n",
    )  # fmt: skip
    print(json.dumps(summary, indent=1))
    if args.errors:
        print("\n".join(result.errors))
    return 0


if __name__ == "__main__":
    sys.exit(main())
