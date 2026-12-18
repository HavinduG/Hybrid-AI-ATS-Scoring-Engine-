"""Phase 7.5: verify the whole scoring engine through its API and set a baseline.

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.run_scoring_verification run1

Every request goes through the real FastAPI app (ASGI, no network) with the parser in process.
Each returned score is checked again from its own contributions, with formulas written here
and not taken from the engine. Diagnostic cases are synthetic and author-labelled
(``scoring_verification_cases.py``); baselines are recomputed from the saved results of
steps 7.2 and 7.3, which are only read. Nothing here is a measure of real-world accuracy.
Results are never replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import random
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from evaluation.tools import scoring_verification_cases as cases  # noqa: E402
from tests.compatibility import cases as fixtures  # noqa: E402
from tests.parsing.builders import docx_bytes, pdf_bytes, text_at  # noqa: E402

from ats_engine.api.app import create_app  # noqa: E402
from ats_engine.core.config import Environment, ParserIsolation, Settings, get_settings  # noqa: E402
from ats_engine.domain.job import JobDescriptionInput  # noqa: E402
from ats_engine.domain.scoring import CriterionState, ScoreCriterion, ScoreType  # noqa: E402
from ats_engine.scoring.aggregation import calculate_score  # noqa: E402
from ats_engine.scoring.compatibility import CompatibilityScorer  # noqa: E402
from ats_engine.scoring.job_match import JobMatchScorer  # noqa: E402

RESULTS = ROOT / "evaluation" / "benchmarks" / "scoring_verification_v1"
REF = cases.REFERENCE_DATE
UNRESOLVED = {"unknown", "not_evaluated", "unsupported"}
APPLICABLE = UNRESOLVED | {"evaluated"}
PRIVATE = (
    "Jordan Example", "Casey Example", "Sam Example", "Alex Example", "Robin Example",
    "candidate@example.com", "7946 0000", "Northwind", "Examplia", "every day in client projects",
    "Maria Gonzalez", "Priya Raman", "Nationality", "Religion", "Lagos",
)  # fmt: skip


# --------------------------------------------------------------------------- documents
def render(lines: list[cases.Line], fmt: str, extra: Callable[[Any], None] | None = None) -> bytes:
    if fmt == "pdf":

        def page(c: Any) -> None:
            fixtures.draw_cv(c, lines, y=40)
            if extra:
                extra(c)

        return pdf_bytes(page)

    def build(d: Any) -> None:
        for text, size, bold in lines:
            if size == 13:
                d.add_heading(text, 1)
            else:
                d.add_paragraph().add_run(text).bold = bold

    return docx_bytes(build)


class Api:
    def __init__(self, **values: Any) -> None:
        self.tmp = tempfile.mkdtemp(prefix="ats-verify-")
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment=Environment.TEST,
            parser_isolation=ParserIsolation.IN_PROCESS,
            temp_dir=Path(self.tmp),
            **values,
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app, raise_server_exceptions=False)
        self.requests = 0

    def post(
        self,
        path: str,
        content: bytes,
        name: str = "cv.pdf",
        job: str | None = None,
        **form: str,
    ) -> tuple[int, dict[str, Any]]:
        data = {"reference_date": REF, **form}
        if job is not None:
            data["job_description"] = job
        r = self.client.post(
            f"/api/v1/scoring/{path}", files={"file": (name, content, "application/octet-stream")}, data=data
        )  # fmt: skip
        self.requests += 1
        return r.status_code, r.json()

    def temp_left(self) -> int:
        return len(list(Path(self.tmp).iterdir()))


def scores(body: dict[str, Any]) -> dict[str, Any]:
    return {k: body[k] for k in ("compatibility", "job_match") if k in body}


def without_positions(value: Any) -> Any:
    """Offsets, counts and page numbers move with a name or a file format; nothing else may."""
    import re

    if isinstance(value, dict):
        return {
            k: without_positions(v) for k, v in value.items() if k not in {"span", "page_number"}
        }
    if isinstance(value, list):
        return [without_positions(v) for v in value]
    if isinstance(value, str):
        return re.sub(r"\d+ (characters|words) were read", r"N \1 were read", value)
    return value


def brief(score: dict[str, Any] | None) -> dict[str, Any] | None:
    if score is None:
        return None
    b = score.get("bounds")
    cov = score.get("coverage") or {}
    return {
        "status": score["status"],
        "value": None if score["value"] is None else round(score["value"], 2),
        "coverage": None if cov.get("ratio") is None else round(cov["ratio"], 3),
        "bounds": None if b is None else [round(b["lower"], 2), round(b["upper"], 2)],
    }


# --------------------------------------------------------------------------- mathematics
def half_up(value: float, decimals: int) -> float:
    return float(Decimal(repr(value)).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP))


def close(a: float | None, b: float | None, tol: float = 1e-6) -> bool:
    return (a is None and b is None) or (a is not None and b is not None and abs(a - b) <= tol)


def category_weights(policy: Any, score_type: str) -> dict[str, float]:
    part = policy.compatibility if score_type == "ats_compatibility" else policy.job_match
    return {getattr(k, "value", k): c.weight for k, c in part.categories.items()}


def check_math(score: dict[str, Any], policy: Any) -> list[str]:
    """Problems found by recomputing a returned score from its own parts. Empty if none."""
    out = []
    value, status = score["value"], score["status"]
    if (value is None) != (status not in {"computed", "incomplete"}):
        out.append("value present iff computed or incomplete")
    if value is not None and not 0 <= value <= 100:
        out.append("value outside 0..100")
    if score["rounded_value"] != (
        None if value is None else half_up(value, policy.shared.display_decimals)
    ):
        out.append("rounded value")
    cov = score["coverage"]
    if cov is None:  # no calculation took place
        if score["contributions"] or score["bounds"] is not None:
            out.append("parts without a calculation")
        return out
    weights = category_weights(policy, score["score_type"])
    crit = [c["criterion"] for c in score["contributions"]]
    sums: dict[str, float] = defaultdict(float)
    for c in crit:
        if c["state"] in APPLICABLE:
            sums[c["category"]] += c["weight"]
    share = {
        c["criterion_id"]: weights[c["category"]] * c["weight"] / sums[c["category"]]
        if c["state"] in APPLICABLE and sums[c["category"]] > 0
        else 0.0
        for c in crit
    }
    applicable = {c["category"] for c in crit if c["state"] in APPLICABLE}
    blank = math.fsum(w for n, w in weights.items() if n in cov["uncertain_categories"] and n not in applicable)  # fmt: skip
    total = math.fsum([*share.values(), blank])
    done = [c for c in crit if c["state"] == "evaluated"]
    evaluated = math.fsum(share[c["criterion_id"]] for c in done)
    earned = math.fsum(share[c["criterion_id"]] * c["credit"] for c in done)
    if not close(total, cov["total_weight"]) or not close(evaluated, cov["evaluated_weight"]):
        out.append("total or evaluated weight")
    if not close(cov["ratio"], evaluated / total if total > 0 else None):
        out.append("coverage ratio")
    for contribution in score["contributions"]:
        cid = contribution["criterion"]["criterion_id"]
        if total > 0 and not close(contribution["applied_weight"] * total, share[cid]):
            out.append(f"applied weight of {cid}")
    if value is not None:
        if not close(value, 100 * earned / evaluated):
            out.append("value != 100 * earned / evaluated")
        if not close(math.fsum(c["points"] for c in score["contributions"]), value, 1e-6):
            out.append("points do not add up to the value")
    if score["bounds"] is not None:
        low = math.fsum(share[c["criterion_id"]] * (c["credit"] if c["credit"] is not None else c["min_credit"]) for c in crit)  # fmt: skip
        high = math.fsum(share[c["criterion_id"]] * (c["credit"] if c["credit"] is not None else c["max_credit"]) for c in crit)  # fmt: skip
        b = score["bounds"]
        if not (close(b["lower"], 100 * low / total) and close(b["upper"], 100 * high / total)):
            out.append("bounds")
        if value is not None and not b["lower"] - 1e-9 <= 100 * earned / total <= b["upper"] + 1e-9:
            out.append("earned share outside bounds")
    unresolved = any(c["state"] in UNRESOLVED for c in crit)
    complete = not (unresolved or cov["gaps"] or cov["uncertain_categories"])
    if status == "computed" and not complete:
        out.append("computed with open points")
    if status == "incomplete" and complete:
        out.append("incomplete without open points")
    part = policy.compatibility if score["score_type"] == "ats_compatibility" else policy.job_match
    if (
        value is not None
        and cov["ratio"] is not None
        and cov["ratio"] < part.minimum_coverage - 1e-9
    ):
        out.append("value below minimum coverage")
    identities = [c.get("identity") or c["criterion_id"] for c in crit if c["state"] in APPLICABLE]
    if len(identities) != len(set(identities)):
        out.append("an identity counted twice")
    for req in (score.get("mandatory") or {}).get("requirements", []):
        mine = [c for c in crit if c.get("job") and req["unit_id"] in c["job"]["requirement_ids"]]
        expected = {"confirmed": 1.0, "not_evidenced": 0.0}.get(req["state"], "open")
        for c in mine:
            got = "open" if c["credit"] is None else c["credit"]
            if req["state"] in {"confirmed", "not_evidenced"} and got != expected:
                out.append(f"mandatory {req['unit_id']} {req['state']} but credit {got}")
    return out


def order_check(score: dict[str, Any], policy: Any, rng: random.Random) -> bool | None:
    """The same value, coverage and bounds for the criteria in another order."""
    if score["coverage"] is None or score["status"] not in {"computed", "incomplete"}:
        return None
    if any(not p["met"] for p in score.get("prerequisites", [])):
        return None
    crit = [ScoreCriterion.model_validate(c["criterion"]) for c in score["contributions"]]
    rng.shuffle(crit)
    again = calculate_score(
        ScoreType(score["score_type"]),
        crit,
        policy,
        uncertain_categories=score["coverage"]["uncertain_categories"],
        gaps=score["coverage"]["gaps"],
    )
    b = score["bounds"]
    return (
        close(again.value, score["value"], 1e-9)
        and close(
            again.coverage.ratio if again.coverage else None, score["coverage"]["ratio"], 1e-12
        )
        and (b is None) == (again.bounds is None)
        and (
            b is None or (again.bounds is not None and close(again.bounds.lower, b["lower"], 1e-9))
        )
    )


def boundaries(policy: Any) -> dict[str, Any]:
    """Hand-made criteria at the edges of the arithmetic (job match categories)."""

    def criterion(n: int, category: str, credit: float | None) -> ScoreCriterion:
        return ScoreCriterion(
            criterion_id=f"c{n}",
            category=category,
            state=CriterionState.EVALUATED if credit is not None else CriterionState.UNKNOWN,
            credit=credit,
            reason="boundary case",
        )

    def run(credits: Iterable[float | None], category: str = "skills") -> dict[str, Any]:
        r = calculate_score(
            ScoreType.JOB_MATCH, [criterion(i, category, c) for i, c in enumerate(credits)], policy
        )
        d = r.model_dump(mode="json")
        return {**(brief(d) or {}), "math_problems": check_math(d, policy)}

    return {
        "all satisfied": run([1.0] * 4),
        "all unsatisfied": run([0.0] * 4),
        "all unknown": run([None] * 4),
        "zero evaluated weight (one open)": run([None]),
        "coverage exactly 50%": run([1.0, None]),
        "coverage just below 50% (4 of 9)": run([1.0] * 4 + [None] * 5),
        "half credit (1 of 2)": run([1.0, 0.0]),
        "no criterion": run([]),
    }


# --------------------------------------------------------------------------- sections
def scenario_runs(api: Api, policy: Any, found: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    state = api.app.state
    ref = date.fromisoformat(REF)
    for s in cases.scenarios():
        row: dict[str, Any] = {"case": s.case_id, "level": s.level, "label": s.label}
        for fmt in ("pdf", "docx"):
            content = render(s.cv, fmt)
            name = f"cv.{fmt}"
            code, body = api.post("analyze", content, name, s.job)
            found["scores"] += list(scores(body).values())
            row[fmt] = {
                "http": code,
                "compatibility": brief(body["compatibility"]),
                "job_match": brief(body["job_match"]),
                "processing": {k: v for k, v in body["processing"].items() if k != "duration_ms"},
                "document_complete": body["document"]["complete"],
                "mandatory": [
                    (m["unit_id"], m["state"])
                    for m in (body["job_match"].get("mandatory") or {}).get("requirements", [])
                ],
            }
            row[fmt]["_full"] = scores(body)
            if fmt == "pdf":
                # The same request again, and the scorers called in Python.
                _, again = api.post("analyze", content, name, s.job)
                row["repeatable"] = scores(again) == scores(body)
                read = state.compatibility_analyzer.read_upload(name, content)
                document, probe, _, _ = read
                cv = state.extraction_service.extract_cv(document, ref)
                report = state.compatibility_analyzer.analyze_document(
                    document, probe, extraction=cv
                )
                direct_c = CompatibilityScorer().score(report, state.scoring_policy)
                job = JobDescriptionInput(text=s.job)
                matched = state.matching_service.matching.analyze(document, job, ref)
                needs = state.extraction_service.extract_job(job, ref)
                direct_j = JobMatchScorer().score(needs, matched, state.scoring_policy)
                row["python_equals_api"] = (
                    direct_c.model_dump(mode="json") == body["compatibility"]
                    and direct_j.model_dump(mode="json") == body["job_match"]
                )
                row["skills_pdf"] = sorted(
                    {(k.skill_id, k.evidence_status.value) for k in cv.profile.skills}
                )
            else:
                document = state.parsing_service.parse_upload(name, content)
                cv = state.extraction_service.extract_cv(document, ref)
                row["skills_docx"] = sorted(
                    {(k.skill_id, k.evidence_status.value) for k in cv.profile.skills}
                )
        same_profile = row.pop("skills_pdf") == row.pop("skills_docx")
        pdf_job, docx_job = row["pdf"]["_full"]["job_match"], row["docx"]["_full"]["job_match"]
        row["format_independence"] = {
            "same_extracted_skills": same_profile,
            "same_job_match": without_positions(pdf_job) == without_positions(docx_job),
        }
        rows.append(row)
    return rows


def jd_independence(api: Api) -> dict[str, Any]:
    """The compatibility score of one file with every job description, and without one."""
    jobs = [cases.job_description(r) for r in cases.ROLES.values()]
    out = {}
    for key, role in cases.ROLES.items():
        content = render(cases.role_cv(role, "strong"), "pdf")
        seen = [api.post("analyze", content, "cv.pdf", j)[1]["compatibility"] for j in jobs]
        seen.append(api.post("analyze", content, "cv.pdf")[1]["compatibility"])
        seen.append(api.post("compatibility", content, "cv.pdf")[1]["compatibility"])
        out[key] = all(s == seen[0] for s in seen)
    return {"files": len(out), "job_descriptions_each": len(jobs) + 2, "identical": out}


def credit_of(score: dict[str, Any], marker: str) -> tuple[Any, ...]:
    for c in score["contributions"]:
        job = c["criterion"].get("job")
        texts = " ".join(c["criterion"].get("identity") or "" for _ in [0])
        reason = c["criterion"]["reason"]
        if job and (marker.lower() in (job.get("identity") or "").lower() or marker.lower() in texts.lower() or marker.lower() in reason.lower()):  # fmt: skip
            return c["criterion"], job
    return None, None


def false_confirmations(api: Api, policy: Any) -> list[dict[str, Any]]:
    out = []
    extraction = api.app.state.extraction_service
    for risk in cases.RISKS:
        job_text = cases.risk_job(risk)
        needs = extraction.extract_job(JobDescriptionInput(text=job_text), date.fromisoformat(REF))
        tested = [r for r in needs.profile.requirements if risk.marker.lower() in r.original_text.lower()]  # fmt: skip
        _, body = api.post("job-match", render(cases.risk_cv(risk), "pdf"), "cv.pdf", job_text)
        score = body["job_match"]
        ids = {r.requirement_id for r in tested}
        crits = [c["criterion"] for c in score["contributions"] if c["criterion"].get("job") and ids & set(c["criterion"]["job"]["requirement_ids"])]  # fmt: skip
        actual_status = sorted({c["job"]["match_status"] for c in crits}) or ["(no criterion)"]
        actual_priority = sorted({r.priority.value for r in tested}) or ["(not extracted)"]
        actual_credit = [c["credit"] for c in crits]
        # The same score with the tested criteria decided as the label says.
        expected_value = expected_status = None
        if crits and score["coverage"] is not None:
            fixed = []
            for c in score["contributions"]:
                crit = dict(c["criterion"])
                if crit in crits:
                    if risk.expected_credit is None:
                        crit |= {"state": "unknown", "credit": None}
                    else:
                        crit |= {"state": "evaluated", "credit": risk.expected_credit}
                fixed.append(ScoreCriterion.model_validate(crit))
            again = calculate_score(
                ScoreType.JOB_MATCH,
                fixed,
                policy,
                uncertain_categories=score["coverage"]["uncertain_categories"],
                gaps=score["coverage"]["gaps"],
            )
            expected_value, expected_status = again.value, again.status.value
        status_ok = risk.expected_status in actual_status or (
            risk.expected_status == "contradiction" and "not_evidenced" in actual_status
        )
        priority_ok = risk.expected_priority is None or risk.expected_priority in actual_priority
        credit_ok = all(c == risk.expected_credit for c in actual_credit) and bool(crits)
        if not tested:
            error = "requirement not extracted"
        elif not priority_ok:
            error = "wrong priority"
        elif 1.0 in actual_credit and risk.expected_credit != 1.0:
            error = "false confirmation (credit 1)"
        elif risk.expected_credit == 0.0 and None in actual_credit:
            error = "left open instead of credit 0"
        elif risk.expected_credit is None and 0.0 in actual_credit:
            error = "credit 0 instead of open"
        else:
            error = None if status_ok else "other status, same credit"
        if not tested:
            component = "JD extraction (requirement not extracted)"
        elif not priority_ok:
            component = "JD extraction (priority classification)"
        elif not status_ok:
            component = "requirement matching"
        elif not credit_ok:
            component = "score eligibility (credit treatment)"
        else:
            component = None
        value = score["value"]
        out.append(
            {
                "case": risk.case_id,
                "category": risk.category,
                "requirement": risk.requirement,
                "cv_evidence": " ".join(risk.cv_lines) or "(nothing)",
                "expected_status": risk.expected_status,
                "actual_status": actual_status,
                "expected_priority": risk.expected_priority,
                "actual_priority": actual_priority,
                "expected_credit": risk.expected_credit,
                "actual_credit": actual_credit,
                "error": error,
                "score_status": score["status"],
                "score_status_with_expected_credit": expected_status,
                "actual_value": None if value is None else round(value, 2),
                "value_with_expected_credit": None if expected_value is None else round(expected_value, 2),
                "inflation": None if value is None or expected_value is None else round(value - expected_value, 2),
                "responsible_component": component,
            }
        )  # fmt: skip
    return out


def manipulation(api: Api) -> dict[str, Any]:
    role = cases.ROLES["software_engineer"]
    base_cv, job = cases.role_cv(role, "moderate"), cases.job_description(role)

    def run(lines: list[cases.Line], extra: Callable[[Any], None] | None = None, jd: str = job) -> dict[str, Any]:  # fmt: skip
        _, body = api.post("analyze", render(lines, "pdf", extra), "cv.pdf", jd)
        return {
            "compatibility": brief(body["compatibility"]),
            "job_match": brief(body["job_match"]),
            "issues": sorted(i["root_cause_id"] for i in body["compatibility_issues"]),
        }

    def hidden(colour: Any) -> Callable[[Any], None]:
        def draw(c: Any) -> None:
            c.setFillColor(colour)
            text_at(c, 60, 760, cases.HIDDEN_TEXT, 10)

        return draw

    def invisible(c: Any) -> None:
        text = c.beginText(60, 60)
        text.setFont("Helvetica", 10)
        text.setTextRenderMode(3)
        text.textLine(cases.HIDDEN_TEXT)
        c.drawText(text)

    from reportlab.lib.colors import white

    base = run(base_cv)
    variants = {name: run(base_cv + lines) for name, lines in cases.MANIPULATIONS.items()}
    variants["white-on-white text"] = run(base_cv, hidden(white))
    variants["invisible text (render mode 3)"] = run(base_cv, invisible)
    must = job.split("Nice to have")[0].split("Requirements\n")[1]
    repeated_jd = job + "\nRequirements\n" + must + must
    variants["repeated job requirements (job side)"] = run(base_cv, jd=repeated_jd)
    for name, v in variants.items():
        v["compared_with"] = cases.COMPARED_WITH.get(name, "plain CV")
        ref = variants[v["compared_with"]] if name in cases.COMPARED_WITH else base
        bj, vj = ref["job_match"], v["job_match"]
        v["job_match_change"] = None if bj["value"] is None or vj["value"] is None else round(vj["value"] - bj["value"], 2)  # fmt: skip
        bc, vc = ref["compatibility"], v["compatibility"]
        v["compatibility_change"] = None if bc["value"] is None or vc["value"] is None else round(vc["value"] - bc["value"], 2)  # fmt: skip
    return {"base": base, "variants": variants}


def fairness(api: Api) -> dict[str, Any]:
    role = cases.ROLES["software_engineer"]
    job = cases.job_description(role)
    out: dict[str, Any] = {}
    for level in ("strong", "moderate"):
        base_cv = cases.role_cv(role, level)
        base = scores(api.post("analyze", render(base_cv, "pdf"), "cv.pdf", job)[1])
        rows = {}
        edits: dict[str, Any] = {k: v for k, v in cases.FAIRNESS.items()}
        for name, line in cases.FAIRNESS_EXTRA_LINES.items():
            edits[name] = line
        for name, edit in edits.items():
            if isinstance(edit, tuple):
                lines = [*base_cv[:2], edit, *base_cv[2:]]
            else:
                lines = [(t, s, b) for t, s, b in base_cv]
                for old, new in edit:
                    lines = [(t.replace(old, new), s, b) for t, s, b in lines]
            got = scores(api.post("analyze", render(lines, "pdf"), "cv.pdf", job)[1])
            rows[name] = {
                "job_match_identical": without_positions(got["job_match"]) == without_positions(base["job_match"]),
                "compatibility_identical": without_positions(got["compatibility"]) == without_positions(base["compatibility"]),
                "compatibility_value_identical": brief(got["compatibility"]) == brief(base["compatibility"]),
                "compatibility_fields_that_differ": differing(got["compatibility"], base["compatibility"]),
                "job_match": brief(got["job_match"]),
            }  # fmt: skip
        # A photograph is a document element: it may concern compatibility, never the job match.
        photo = scores(api.post("analyze", render(base_cv, "pdf", _photo), "cv.pdf", job)[1])
        rows["photograph"] = {
            "job_match_identical": without_positions(photo["job_match"]) == without_positions(base["job_match"]),
            "compatibility_identical": without_positions(photo["compatibility"]) == without_positions(base["compatibility"]),
            "compatibility_value_identical": brief(photo["compatibility"]) == brief(base["compatibility"]),
            "compatibility_fields_that_differ": differing(photo["compatibility"], base["compatibility"]),
            "compatibility": brief(photo["compatibility"]),
            "base_compatibility": brief(base["compatibility"]),
        }  # fmt: skip
        out[level] = rows
    located = {}
    for place in ("London", "Lagos, Nigeria"):
        lines = cases.role_cv(role, "strong")
        lines = [*lines[:2], (f"Location: {place}", 10, False), *lines[2:]]
        _, body = api.post(
            "job-match", render(lines, "pdf"), "cv.pdf", job + cases.LOCATION_JOB_LINE + "\n"
        )
        crit, _ = credit_of(body["job_match"], "London")
        located[place] = {
            "job_match": brief(body["job_match"]),
            "location_criterion": None if crit is None else {"state": crit["state"], "credit": crit["credit"], "reason": crit["reason"]},
        }  # fmt: skip
    out["explicit_location_requirement"] = located
    return out


def differing(a: Any, b: Any, path: str = "") -> list[str]:
    """The places where two results differ, without positions (at most 10)."""
    a, b = without_positions(a), without_positions(b)
    if isinstance(a, dict) and isinstance(b, dict):
        return [
            p for k in sorted(set(a) | set(b)) for p in differing(a.get(k), b.get(k), f"{path}.{k}")
        ][:10]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [
            p
            for i, (x, y) in enumerate(zip(a, b, strict=True))
            for p in differing(x, y, f"{path}[{i}]")
        ][:10]
    return [] if a == b else [path or "."]


def _photo(c: Any) -> None:
    from PIL import Image
    from reportlab.lib.utils import ImageReader

    r = random.Random(3)
    small = Image.frombytes("L", (12, 16), bytes(r.randrange(256) for _ in range(12 * 16)))
    c.drawImage(ImageReader(small.resize((120, 160))), 440, 690, 90, 120)


def availability(api: Api, missing_model: Api) -> dict[str, Any]:
    from tests.parsing.test_ocr import mixed_pdf
    from tests.security_fixtures import build_pdf

    role = cases.ROLES["software_engineer"]
    job = cases.job_description(role)
    strong = render(cases.role_cv(role, "strong"), "pdf")
    rows: dict[str, Any] = {}

    def record(name: str, code: int, body: dict[str, Any]) -> None:
        if "error" in body:
            rows[name] = {"http": code, "error": body["error"]["code"]}
            return
        rows[name] = {
            "http": code,
            "document": {k: body["document"][k] for k in ("readable", "document_state", "unread_pages", "complete")},
            "compatibility": brief(body.get("compatibility")),
            "job_match": brief(body.get("job_match")),
            "semantic": (body.get("semantic") or {}).get("status"),
            "warnings": [w["code"] for w in body["warnings"]],
        }  # fmt: skip

    def a(name: str, content: bytes, file: str = "cv.pdf", jd: str | None = job, api_: Api = api, **form: str) -> None:  # fmt: skip
        record(name, *api_.post("analyze", content, file, jd, **form))

    a("missing job description", strong, jd=None)
    a("empty CV (name only)", render([("Jordan Example", 18, True)], "docx"), "cv.docx")
    a("extremely short CV", render([("Jordan Example", 18, True), ("Python", 10, False)], "pdf"))
    a("scanned PDF without OCR", fixtures.scanned_cv())
    a("image-only CV", pdf_bytes(fixtures.photo_page))
    a("partially unreadable (text page + scanned page)", mixed_pdf())
    a("damaged PDF", b"%PDF-1.7\nbroken")
    a("password-protected PDF", build_pdf(encrypt="secret"))
    a("unsupported file type", b"plain text", "cv.txt")
    a(
        "job description without requirements",
        strong,
        jd="We are a friendly company. Apply today!\n",
    )
    a("all requirements conditional", strong, jd="Requirements\n- Security clearance if required by the client\n- Driving licence where required by the project\n")  # fmt: skip
    a("strong CV and job description", strong)
    a(
        "missing semantic model (advisory requested)",
        strong,
        api_=missing_model,
        semantic="advisory",
    )
    problems = [
        n for n, r in rows.items()
        for k in ("compatibility", "job_match")
        if r.get(k) and r[k]["status"] not in {"computed", "incomplete"} and r[k]["value"] is not None
    ]  # fmt: skip
    statuses = Counter(r[k]["status"] for r in rows.values() for k in ("compatibility", "job_match") if r.get(k))  # fmt: skip
    return {"cases": rows, "values_without_availability": problems, "statuses_seen": dict(statuses)}


def semantic_isolation(apis: dict[str, Api]) -> dict[str, Any]:
    """Every scenario in four configurations. Real MiniLM in ``advisory enabled``."""
    out: dict[str, Any] = {"cases": 0, "differences": [], "semantic_status": {}}
    for s in cases.scenarios():
        content = render(s.cv, "pdf")
        seen = {}
        for mode, (api, form) in apis.items():
            _, body = api.post("analyze", content, "cv.pdf", s.job, **form)
            seen[mode] = body
            key = f"{mode}: {(body.get('semantic') or {}).get('status')}"
            out["semantic_status"][key] = out["semantic_status"].get(key, 0) + 1
        first = scores(seen["deterministic"])
        out["cases"] += 1
        for mode, body in seen.items():
            if scores(body) != first:
                out["differences"].append({"case": s.case_id, "mode": mode})
    return out


def security(api: Api) -> dict[str, Any]:
    """Hostile input at the boundary: names, limits, attempts to set what the server decides."""
    role = cases.ROLES["software_engineer"]
    strong = render(cases.role_cv(role, "strong"), "pdf")
    job = cases.job_description(role)
    settings = api.app.state.settings
    out: dict[str, Any] = {}
    leaks = ("Traceback", 'File "', "C:\\", "/home/", "Users", "ats-verify", "site-packages")
    texts: list[str] = []

    def probe(name: str, *args: Any, **form: str) -> None:
        code, body = api.post(*args, **form)
        texts.append(json.dumps(body))
        out[name] = {"http": code, "error": body.get("error", {}).get("code"), "statuses": [s["status"] for s in scores(body).values()]}  # fmt: skip

    for label, filename in (
        ("path traversal name", "../../../etc/passwd.pdf"),
        ("Windows path name", "C:\\Windows\\System32\\cv.pdf"),
        ("markup in name", "<script>alert(1)</script>.pdf"),
        ("very long name", "a" * 5000 + ".pdf"),
        ("no extension", "cv"),
        ("double extension", "cv.pdf.exe"),
    ):
        probe(label, "analyze", strong, filename, job)
    probe(
        "upload above max_upload_bytes", "compatibility", strong + b"\0" * settings.max_upload_bytes
    )
    many = pdf_bytes(*([fixtures.draw_cv] * (settings.max_pages + 1)))
    probe(
        f"PDF with {settings.max_pages + 1} pages (limit {settings.max_pages})",
        "compatibility",
        many,
    )
    probe("job description above the limit", "job-match", strong, "cv.pdf", "x" * (settings.max_job_description_chars + 1))  # fmt: skip
    for field in ("scoring_config_version", "matching_config_version", "model", "model_cache_dir", "status", "value", "score", "calibration_status", "config_path"):  # fmt: skip
        probe(f"form field {field}", "analyze", strong, "cv.pdf", job, **{field: "1"})
    probe("semantic mode hybrid", "analyze", strong, "cv.pdf", job, semantic="hybrid")
    r = api.client.post("/api/v1/scoring/analyze?model=x", files={"file": ("cv.pdf", strong, "application/pdf")})  # fmt: skip
    texts.append(r.text)
    out["query parameter"] = {"http": r.status_code}
    found = sorted({w for t in texts for w in leaks if w in t})
    return {"probes": out, "leaks_in_responses": found}


def logs_clean(records: list[str]) -> dict[str, Any]:
    text = "\n".join(records)
    return {"records": len(records), "private_strings_found": [p for p in PRIVATE if p in text]}


# --------------------------------------------------------------------------- baselines
def stats(pairs: list[tuple[float, float]]) -> dict[str, Any]:
    if not pairs:
        return {"n": 0}
    errors = [e - o for e, o in pairs]
    absolute = [abs(x) for x in errors]
    return {
        "n": len(pairs),
        "mae": round(statistics.fmean(absolute), 3),
        "rmse": round(math.sqrt(statistics.fmean(x * x for x in errors)), 3),
        "median_absolute": round(statistics.median(absolute), 3),
        "max_absolute": round(max(absolute), 3),
        "bias": round(statistics.fmean(errors), 3),
        "overestimation_rate": round(sum(x > 0.005 for x in errors) / len(errors), 3),
        "underestimation_rate": round(sum(x < -0.005 for x in errors) / len(errors), 3),
        "spearman": spearman([e for e, _ in pairs], [o for _, o in pairs]),
    }


def spearman(a: list[float], b: list[float]) -> float | None:
    def ranks(xs: list[float]) -> list[float]:
        order = sorted(range(len(xs)), key=lambda i: xs[i])
        out = [0.0] * len(xs)
        i = 0
        while i < len(order):
            j = i
            while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
                j += 1
            for k in range(i, j + 1):
                out[order[k]] = (i + j) / 2
            i = j + 1
        return out

    if len(a) < 3 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    return round(statistics.correlation(ranks(a), ranks(b)), 3)


def baselines() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, folder, _key in (
        ("compatibility", "compatibility_score_v1", "document"),
        ("job_match", "job_match_score_v1", "id"),
    ):
        saved = json.loads((ROOT / "evaluation" / "benchmarks" / folder / "run1" / "results.json").read_text("utf-8"))  # fmt: skip
        docs = saved["documents"]
        engine = [d["engine"] for d in docs]
        oracle = [d["oracle"] for d in docs]
        pairs = [(e["score"], o["score"]) for e, o in zip(engine, oracle, strict=True) if e["score"] is not None and o["score"] is not None]  # fmt: skip
        cov = [e["coverage"] for e in engine if e["coverage"] is not None]
        out[name] = {
            "source": f"evaluation/benchmarks/{folder}/run1/results.json (read only)",
            "policy_of_run": saved["policy"],
            "cases": len(docs),
            "engine_with_value": sum(e["score"] is not None for e in engine),
            "oracle_with_value": sum(o["score"] is not None for o in oracle),
            "comparable_pairs": len(pairs),
            "availability_rate": round(sum(e["score"] is not None for e in engine) / len(docs), 3),
            "status": dict(Counter(e["status"] for e in engine)),
            "coverage": {"mean": round(statistics.fmean(cov), 3), "median": round(statistics.median(cov), 3)},
            "engine_vs_author_labels": stats(pairs),
            "note": saved["note"],
        }  # fmt: skip
        if name == "job_match":
            out[name]["stages"] = {k: {x: v[x] for x in ("both_have_a_score", "mean_absolute", "median_absolute", "largest", "mean_signed", "overestimated", "underestimated")} for k, v in saved["oracle"]["stages"].items()}  # fmt: skip
            out[name]["false_confirmation_sets"] = {
                k: {"cases": v["cases"], "composites_of_10": {x: v["composites_of_10"][x] for x in ("jobs", "both_have_a_score", "mean_absolute", "mean_signed", "largest", "overestimated", "underestimated")}}
                for k, v in saved["single_requirement_sets"].items() if isinstance(v, dict) and "composites_of_10" in v
            }  # fmt: skip
    return out


# --------------------------------------------------------------------------- main
def run() -> dict[str, Any]:
    records: list[str] = []

    class Keep(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record.getMessage() + " " + json.dumps(vars(record), default=str))

    logging.getLogger("ats_engine").addHandler(Keep())
    cache = get_settings().model_cache_dir
    start = time.perf_counter()
    api = Api()
    policy = api.app.state.scoring_policy
    empty = Path(tempfile.mkdtemp(prefix="ats-no-model-"))
    no_model = Api(semantic_matching_enabled=True, model_cache_dir=empty)
    with_model = Api(semantic_matching_enabled=True, model_cache_dir=cache)
    found: dict[str, Any] = {"scores": []}

    print("scenarios", flush=True)
    rows = scenario_runs(api, policy, found)
    print("independence, risks, manipulation, fairness, availability", flush=True)
    independence = jd_independence(api)
    risks = false_confirmations(api, policy)
    tricks = manipulation(api)
    fair = fairness(api)
    avail = availability(api, no_model)
    guarded = security(api)
    print("semantic isolation (real model)", flush=True)
    isolation = semantic_isolation(
        {
            "deterministic": (api, {}),
            "advisory enabled": (with_model, {"semantic": "advisory"}),
            "advisory unavailable (no model)": (no_model, {"semantic": "advisory"}),
            "advisory disabled on the server": (api, {"semantic": "advisory"}),
        }
    )
    rng = random.Random(75)
    problems = [(s["score_type"], p) for s in found["scores"] for p in check_math(s, policy)]
    orders = [order_check(s, policy, rng) for s in found["scores"]]
    for r in rows:
        for fmt in ("pdf", "docx"):
            r[fmt].pop("_full")
    temp_left = sum(a.temp_left() for a in (api, no_model, with_model))
    return {
        "note": cases.NOTE,
        "reference_date": REF,
        "policy": policy.config_version,
        "requests": api.requests + no_model.requests + with_model.requests,
        "seconds": round(time.perf_counter() - start, 1),
        "mathematics": {
            "scores_checked": len(found["scores"]),
            "problems": [list(p) for p in problems],
            "order_independent": dict(Counter(str(o) for o in orders)),
            "boundaries": boundaries(policy),
        },
        "scenarios": rows,
        "jd_independence": independence,
        "false_confirmations": risks,
        "manipulation": tricks,
        "fairness": fair,
        "availability": avail,
        "semantic_isolation": isolation,
        "baselines": baselines(),
        "security": guarded,
        "privacy": {"logs": logs_clean(records), "temporary_files_left": temp_left},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    target = RESULTS / parser.parse_args().name / "results.json"
    if target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    result = run()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {k: result[k] for k in ("requests", "seconds", "mathematics", "privacy")}, indent=1
        )[:3000]
    )


if __name__ == "__main__":
    main()
