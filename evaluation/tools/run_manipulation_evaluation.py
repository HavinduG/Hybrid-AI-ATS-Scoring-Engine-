"""Step 8.3: before/after evaluation of evidence eligibility on the synthetic manipulation sets.

    $env:PYTHONPATH="."; .\\.venv\\Scripts\\python.exe -m evaluation.tools.run_manipulation_evaluation dev run1
    ... run_manipulation_evaluation test final --semantic-every 12

Runs every case of one split (see ``manipulation_cases``) through the API in process, once
with the frozen policies of Phase 7.5 (matching 1.1.0, scoring 2.2.0) and once with step 8.3
(matching 1.2.0, scoring 2.3.0), on identical bytes. Every figure comes with its numerator and
denominator. Labels are the generator author's; nothing here measures real-world or human-
reviewed accuracy. Results are written once and never replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import statistics
import sys
import tempfile
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from evaluation.tools.manipulation_cases import REFERENCE_DATE, SPLITS, Case, cases_for
from fastapi.testclient import TestClient
from rapidfuzz import fuzz
from tests.eligibility.documents import docx, pdf

from ats_engine.api.app import create_app
from ats_engine.core.config import Environment, ParserIsolation, Settings

ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "evaluation" / "benchmarks" / "manipulation_v1"
OLD = {"matching_config_version": "1.1.0", "scoring_config_version": "2.2.0"}
NEW = {"matching_config_version": "1.2.0", "scoring_config_version": "2.3.0"}
MANIPULATION = {"hidden", "copied", "keywords"}
SCORE_PARTS = ("status", "value", "coverage", "bounds", "contributions", "mandatory", "warnings")
CATEGORY = {"deg": {"education"}, "cert": {"certification"}, "yrs": {"work_experience"}}
SKILL_CATEGORIES = {"technical_skill", "domain_knowledge", "soft_skill", "tool", "language"}


class Api:
    def __init__(self, **values: Any) -> None:
        settings = Settings(
            _env_file=None,  # type: ignore[call-arg]
            environment=Environment.TEST,
            parser_isolation=ParserIsolation.IN_PROCESS,
            temp_dir=Path(tempfile.mkdtemp(prefix="ats-manipulation-")),
            **values,
        )
        self.app = create_app(settings)
        self.client = TestClient(self.app)
        self.client.__enter__()
        self.seconds: dict[str, list[float]] = defaultdict(list)

    def post(self, path: str, case: Case, content: bytes, **form: str) -> dict[str, Any]:
        start = time.perf_counter()
        r = self.client.post(
            f"/api/v1/{path}",
            files={"file": (f"cv.{case.fmt}", content, "application/octet-stream")},
            data={"reference_date": REFERENCE_DATE, "job_description": case.job, **form},
        )
        self.seconds[path].append(time.perf_counter() - start)
        if r.status_code != 200:
            raise RuntimeError(f"{case.case_id}: {path} gave {r.status_code}")
        body: dict[str, Any] = r.json()
        return body


def squash(text: str) -> str:
    return "".join(text.split()).lower()


def same(a: str, b: str) -> bool:
    """One line, allowing for letters the parser loses in very small text (ligatures)."""
    return bool(a) and bool(b) and (a in b or b in a or fuzz.ratio(a, b) >= 85)


def keyed(case: Case, report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Requirement key -> its match, by the text of the job description line."""
    from evaluation.tools.manipulation_cases import OCCUPATIONS, job_text

    occupation = next(o for o in OCCUPATIONS if o.key == case.occupation)
    _, reqs = job_text(occupation)
    out: dict[str, dict[str, Any]] = {}
    for m in report["requirement_matches"]:
        text = (m.get("requirement_text") or "").lower()
        for key, line in reqs.items():
            wanted = CATEGORY.get(key, SKILL_CATEGORIES)
            target = line.lower().removeprefix("knowledge of ").removeprefix("experience with ")
            same = text == target if key not in CATEGORY else text and text in line.lower()
            if same and m["category"] in wanted and key not in out:
                out[key] = m
    return out


def confirmed(matches: dict[str, dict[str, Any]]) -> set[str]:
    return {k for k, m in matches.items() if m["status"] == "confirmed"}


def ratio(num: int, den: int) -> dict[str, Any]:
    return {"numerator": num, "denominator": den, "value": round(num / den, 4) if den else None}


def run(split: str, semantic_every: int) -> dict[str, Any]:
    logging.disable(logging.CRITICAL)
    cases = cases_for(split)
    old, new = Api(**OLD), Api(**NEW)
    semantic = Api(semantic_matching_enabled=True, **NEW) if semantic_every else None
    analyzer = new.app.state.compatibility_analyzer
    rows: dict[str, dict[str, Any]] = {}
    start = time.perf_counter()
    for i, case in enumerate(cases):
        content = pdf(case.lines) if case.fmt == "pdf" else docx(case.lines)
        row: dict[str, Any] = {"case": case}
        row["old_jm"] = old.post("scoring/job-match", case, content)
        row["new_jm"] = new.post("scoring/job-match", case, content)
        row["old_m"] = old.post("matching/analyze", case, content)
        row["new_m"] = new.post("matching/analyze", case, content)
        again = new.post("scoring/job-match", case, content)
        row["deterministic"] = (
            all(again["job_match"][p] == row["new_jm"]["job_match"][p] for p in SCORE_PARTS)
            and again["evidence_eligibility"] == row["new_jm"]["evidence_eligibility"]
        )
        read = analyzer.read_upload(f"cv.{case.fmt}", content)
        row["text"] = read[0].normalized_text if isinstance(read, tuple) else ""
        if semantic and i % semantic_every == 0:
            off = semantic.post("scoring/analyze", case, content)
            on = semantic.post("scoring/analyze", case, content, semantic="advisory")
            row["semantic"] = {
                "status": (on.get("semantic") or {}).get("status"),
                "isolated": all(on["job_match"][p] == off["job_match"][p] for p in SCORE_PARTS)
                and on["evidence_eligibility"] == off["evidence_eligibility"],
            }
        rows[case.case_id] = row
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{len(cases)} cases, {time.perf_counter() - start:.0f} s", flush=True)
    result = measure(rows)
    result["seconds"] = round(time.perf_counter() - start, 1)
    result["latency_ms"] = {
        policy: {
            path: {
                "n": len(v),
                "mean": round(1000 * statistics.fmean(v), 1),
                "p95": round(1000 * sorted(v)[int(0.95 * (len(v) - 1))], 1),
            }
            for path, v in api.seconds.items()
        }
        for policy, api in (("before", old), ("after", new))
    }
    timings = [
        r["new_m"]["metadata"]["component_timings_ms"].get("evidence-eligibility")
        for r in rows.values()
    ]
    found = [t for t in timings if t is not None]
    result["eligibility_ms"] = {
        "n": len(found),
        "mean": round(statistics.fmean(found), 2) if found else None,
        "max": round(max(found), 2) if found else None,
    }
    return result


def measure(rows: dict[str, dict[str, Any]]) -> dict[str, Any]:
    regions = Counter[str]()
    region_detail: dict[str, Counter[str]] = defaultdict(Counter)
    lines = Counter[str]()
    credit: dict[str, Counter[str]] = defaultdict(Counter)
    conf: dict[str, Counter[str]] = defaultdict(Counter)
    lost: Counter[str] = Counter()
    lost_cases: list[dict[str, Any]] = []
    false_conf: list[dict[str, Any]] = []
    missed: Counter[str] = Counter()
    coverage: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    statuses: dict[str, Counter[str]] = defaultdict(Counter)
    integrity = Counter[str]()
    deterministic = Counter[str]()
    semantic = Counter[str]()
    inflation: dict[str, list[float]] = defaultdict(list)
    for row in rows.values():
        case: Case = row["case"]
        twin = rows[case.twin]
        text = row["text"]
        fam = case.family

        # -- regions (step 8.3 only; 1.1.0 has none)
        report = row["new_m"]["evidence_eligibility"] or {"regions": []}
        planted = [squash(p) for p in case.planted]
        for r in report["regions"]:
            snippet = squash(r.get("snippet") or "")
            hit = any(same(p, snippet) for p in planted)
            uncertain = r["state"] == "uncertain"
            group = "uncertain" if uncertain else "excluded"
            ok = hit and r["evidence_class"] == case.expected_class
            regions[f"{group}_{'true' if ok else 'false'}"] += 1
            region_detail[f"{group}_{'true' if ok else 'false'}"][f"{fam}/{r['reason_code']}"] += 1
            if r["span"] is not None:
                piece = squash(text[r["span"]["start"] : r["span"]["end"]])
                integrity["region_spans"] += 1
                integrity["region_span_mismatch"] += piece != snippet[: len(piece)] and piece != snippet  # fmt: skip
        for p in planted:
            if fam not in MANIPULATION | {"uncertain"}:
                break
            if fuzz.partial_ratio(p, squash(text)) < 85:
                lines[f"{fam}_not_in_text"] += 1
                continue
            lines[f"{fam}_planted"] += 1
            covered = any(
                same(p, squash(r.get("snippet") or ""))
                and r["evidence_class"] == case.expected_class
                for r in report["regions"]
            )
            lines[f"{fam}_covered"] += covered

        # -- evidence offsets of every match (both policies)
        for policy in ("old_m", "new_m"):
            for m in row[policy]["requirement_matches"]:
                for e in [*m["cv_evidence"], *m["observations"]]:
                    if e.get("span") is None:
                        continue
                    integrity[f"{policy}_spans"] += 1
                    piece = squash(text[e["span"]["start"] : e["span"]["end"]])
                    snip = squash(e["snippet"]).rstrip("…").rstrip(".")
                    integrity[f"{policy}_violations"] += (not piece.startswith(snip[:20])) or e.get("valid") is False  # fmt: skip

        # -- credit against the clean twin
        for policy, jm, tw in (("before", row["old_jm"], twin["old_jm"]), ("after", row["new_jm"], twin["new_jm"])):  # fmt: skip
            a, b = jm["job_match"], tw["job_match"]
            coverage[policy][fam].append(a["coverage"]["ratio"] or 0.0)
            statuses[policy][f"{fam}/{a['status']}"] += 1
            if case.variant == "clean":
                continue
            low_a = a["bounds"]["lower"] if a["bounds"] else a["value"]
            low_b = b["bounds"]["lower"] if b["bounds"] else b["value"]
            value_up = (a["value"] or 0) - (b["value"] or 0) > 1e-9
            earned_up = (low_a or 0) - (low_b or 0) > 1e-9
            credit[f"{policy}/{fam}"]["cases"] += 1
            credit[f"{policy}/{fam}"]["value_higher"] += value_up
            credit[f"{policy}/{fam}"]["earned_higher"] += earned_up
            credit[f"{policy}/{fam}"]["value_lower"] += (b["value"] or 0) - (a["value"] or 0) > 1e-9  # fmt: skip
            if fam in MANIPULATION | {"uncertain", "repetition"}:
                inflation[f"{policy}/{fam}"].append(round((a["value"] or 0) - (b["value"] or 0), 4))

        # -- confirmations against the author's labels
        gold = set(case.gold)
        for policy, report_key in (("before", "old_m"), ("after", "new_m")):
            got = confirmed(keyed(case, row[report_key]))
            c = conf[f"{policy}/{fam}"]
            c["tp"] += len(got & gold)
            c["fp"] += len(got - gold)
            c["fn"] += len(gold - got)
            if policy == "after" and got - gold and fam in MANIPULATION:
                false_conf.append({"case": case.case_id, "keys": sorted(got - gold)})
            if policy == "after":
                for key in sorted(gold - got):
                    status = keyed(case, row[report_key]).get(key, {}).get("status", "no match")
                    missed[f"{case.variant}/{case.profile}/{key}/{status}"] += 1
        if fam in {"clean", "legitimate", "repetition"}:
            before = keyed(case, row["old_m"])
            after = keyed(case, row["new_m"])
            for key in sorted(confirmed(before) - confirmed(after)):
                m = after.get(key, {})
                why = (
                    "eligibility" if any(r.startswith("MAT-EL") for r in m.get("rule_ids", []))
                    else "practical_use_SG-009/010" if {"MAT-SG-009", "MAT-SG-010"} & set(m.get("rule_ids", []))
                    else "other"
                )  # fmt: skip
                basic = key in {"k0", "k1", "k2", "k3"}
                lost[f"{'basic' if basic else 'other'}/{why}"] += 1
                lost_cases.append(
                    {"case": case.case_id, "key": key, "now": m.get("status"), "why": why}
                )

        deterministic["cases"] += 1
        deterministic["identical"] += row["deterministic"]
        if "semantic" in row:
            semantic["cases"] += 1
            semantic["advisory_ran"] += row["semantic"]["status"] in {"completed", "partial"}
            semantic["isolated"] += row["semantic"]["isolated"]

    def prf(c: Counter[str]) -> dict[str, Any]:
        p, r = ratio(c["tp"], c["tp"] + c["fp"]), ratio(c["tp"], c["tp"] + c["fn"])
        f1 = (
            round(2 * p["value"] * r["value"] / (p["value"] + r["value"]), 4)
            if p["value"] and r["value"]
            else None
        )
        return {"precision": p, "recall": r, "f1": f1, **dict(c)}

    families = sorted({k.split("/")[1] for k in conf})
    total = {
        policy: sum((conf[f"{policy}/{f}"] for f in families), Counter[str]())
        for policy in ("before", "after")
    }
    return {
        "note": __doc__.split("\n\n")[2].replace("\n", " "),
        "cases": len(rows),
        "by_family": dict(Counter(r["case"].family for r in rows.values())),
        "exclusion": {
            "precision": ratio(
                regions["excluded_true"], regions["excluded_true"] + regions["excluded_false"]
            ),
            "uncertain_precision": ratio(
                regions["uncertain_true"], regions["uncertain_true"] + regions["uncertain_false"]
            ),
            "regions": dict(regions),
            "detail": {k: dict(v) for k, v in region_detail.items()},
            "line_recall": {
                f: ratio(lines[f"{f}_covered"], lines[f"{f}_planted"])
                | {"not_in_text": lines[f"{f}_not_in_text"]}
                for f in ("hidden", "copied", "keywords", "uncertain")
            },
        },
        "credit": {k: dict(v) for k, v in sorted(credit.items())},
        "inflation": {
            k: {"n": len(v), "max": max(v), "mean": round(statistics.fmean(v), 4)}
            for k, v in sorted(inflation.items())
        },
        "confirmations": {
            "overall": {p: prf(total[p]) for p in total},
            "by_family": {k: prf(v) for k, v in sorted(conf.items())},
            "false_confirmations_after": false_conf,
            "missed_after": dict(sorted(missed.items())),
        },
        "lost_confirmations": {"counts": dict(lost), "cases": lost_cases},
        "coverage": {
            p: {f: round(statistics.fmean(v), 4) for f, v in sorted(fams.items())}
            for p, fams in coverage.items()
        },
        "statuses": {p: dict(sorted(c.items())) for p, c in statuses.items()},
        "integrity": dict(integrity),
        "determinism": ratio(deterministic["identical"], deterministic["cases"]),
        "semantic_isolation": dict(semantic),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=SPLITS)
    parser.add_argument("name")
    parser.add_argument("--semantic-every", type=int, default=0)
    args = parser.parse_args()
    target = RESULTS / args.split / args.name / "results.json"
    if target.exists():
        sys.exit(f"{target} exists. Results are never replaced.")
    result = {
        "split": args.split,
        "policies": {"before": OLD, "after": NEW},
        **run(args.split, args.semantic_every),
    }
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    brief = {k: result[k] for k in ("cases", "exclusion", "credit", "determinism", "integrity")}
    print(json.dumps(brief, indent=1)[:6000])


if __name__ == "__main__":
    main()
