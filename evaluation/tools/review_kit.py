"""Reviewer-ready copies of the human-review sheets, and the checks and metrics for them (Step 8.1).

    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit prepare
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit status
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit check matching A.csv
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit compare matching A.csv B.csv --out run1
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit evaluate matching adjudication.csv --out run1
    .\\.venv\\Scripts\\python.exe -m evaluation.tools.review_kit scores A.csv B.csv --out run1

``prepare`` copies the four original sheets (never changed) into one blank file per reviewer,
with a reviewer id, a confidence and an explanation column, and without anything that gives the
answer away. ``compare`` needs two complete, valid submissions of different reviewers, reports
their agreement and writes the cases to adjudicate. ``evaluate`` compares the engine's frozen
answers with an adjudicated sheet, through ``human_review.py``. Incomplete or invalid files are
refused; an empty answer is never filled from the author's labels or from the engine.
Instructions: docs/HUMAN_REVIEW_INSTRUCTIONS.md. Results are never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import shutil
import statistics
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evaluation.tools import human_review as hr

ROOT = hr.ROOT
KIT = ROOT / "evaluation" / "review_kits" / "phase8_1"
RESULTS = ROOT / "evaluation" / "benchmarks" / "human_review_v2"
REVIEWERS = ("A", "B")
CONFIDENCE = ("low", "medium", "high")  # ordinal
FINDING = ("problem", "no_problem", "cannot_tell")
SEVERITY = ("minor", "major", "blocking")  # ordinal, only for a problem
ID, CONF, WHY = "reviewer_id", "reviewer_confidence", "reviewer_explanation"
Row = dict[str, str]


@dataclass(frozen=True)
class KitSheet:
    source: str
    key: str
    shown: tuple[str, ...]  # what the reviewer reads; never edited
    values: dict[str, tuple[str, ...]]  # answer columns with a fixed set of values
    label: str  # the answer that the engine is judged on
    only_if: dict[str, tuple[str, str]] = field(default_factory=dict)  # column -> (column, value)
    ordinal: tuple[str, ...] = ()

    @property
    def columns(self) -> list[str]:
        return [self.key, *self.shown, ID, *self.values, CONF, WHY]


SHEETS = {
    "matching": KitSheet(
        hr.SHEETS["matching"].path, "case_id", ("requirement", "cv_evidence"),
        {"reviewer_status": hr.STATUSES}, "reviewer_status",
    ),
    "nli": KitSheet(
        hr.SHEETS["nli"].path, "case_id", ("premise", "hypothesis", "job_requirement"),
        {"reviewer_relationship": hr.RELATIONS, "reviewer_requirement_status": hr.STATUSES},
        "reviewer_relationship",
    ),
    "retrieval": KitSheet(
        hr.SHEETS["retrieval"].path, "id", ("job_requirement", "cv_passage"),
        {"human_relevance": hr.RELEVANCE,
         "human_evidence_sufficiency": ("sufficient", "insufficient")},
        "human_relevance",
        only_if={"human_evidence_sufficiency": ("human_relevance", "supporting")},
    ),
    "compatibility": KitSheet(
        "evaluation/datasets/compatibility_review_v1/human_review.csv", "row_id",
        ("document_id", "format", "document", "look_at", "question"),
        {"human_finding": FINDING, "human_severity": SEVERITY}, "human_finding",
        only_if={"human_severity": ("human_finding", "problem")}, ordinal=("human_severity",),
    ),
}  # fmt: skip
# Category judgements of docs/HUMAN_SCORING_RUBRIC.md, made before the overall number.
COMPAT_CATEGORIES = {
    f"compat_{c}": ("no_problem", "minor", "major", "blocking", "cannot_tell")
    for c in ("text", "reading_order", "integrity", "sections", "contact_and_dates")
}
JOB_CATEGORIES = {
    f"job_{c}": ("meets", "partly", "does_not_meet", "cannot_tell", "not_asked")
    for c in ("skills", "experience", "education", "certifications", "other")
}
SCORE_COLUMNS = [
    "pair_id", "cv_file", "job_description_file", ID,
    *COMPAT_CATEGORIES, "compatibility_score", "compatibility_abstain_reason",
    "requirements_in_job", "requirements_judged", "unmet_mandatory_requirements",
    *JOB_CATEGORIES, "job_match_score", "job_match_abstain_reason",
    CONF, WHY,
]  # fmt: skip
SCORES = ("compatibility_score", "job_match_score")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def shown_hash(sheet: KitSheet, row: Row) -> str:
    return sha(json.dumps([row.get(c, "") for c in sheet.shown]).encode())


def write_csv(path: Path, columns: list[str], rows: list[Row]) -> None:
    with path.open("x", encoding="utf-8-sig", newline="") as f:  # "x": never overwrite
        out = csv.DictWriter(f, columns)
        out.writeheader()
        out.writerows(rows)


# ---------------------------------------------------------------------- prepare
def originals_blank() -> dict[str, str]:
    """The four original sheets: still blank, and their sha256."""
    out = {}
    for name, sheet in SHEETS.items():
        rows = hr.read_csv(ROOT / sheet.source)
        answers = [c for c in rows[0] if c.startswith(("human_", "reviewer_"))]
        if any(r[c] for r in rows for c in answers):
            sys.exit(f"{sheet.source} has answers in it; the kit is made from blank sheets only")
        out[name] = sha((ROOT / sheet.source).read_bytes())
    manifest = json.loads(hr.MANIFEST.read_text(encoding="utf-8"))
    for name, cases in ((n, manifest[n]["cases"]) for n in ("matching", "retrieval", "nli")):
        rows = hr.read_csv(ROOT / SHEETS[name].source)
        if {r[SHEETS[name].key]: hr.case_hash(hr.SHEETS[name], r) for r in rows} != cases:
            sys.exit(f"{SHEETS[name].source} differs from {hr.MANIFEST.name}")
    return out


def prepare(kit: Path = KIT) -> dict[str, Any]:
    if kit.exists():
        sys.exit(f"{kit} exists. A review kit is never replaced.")
    sources = originals_blank()
    manifest: dict[str, Any] = {"note": "Blank reviewer copies. The originals are unchanged.", "sheets": {}}  # fmt: skip
    for name, sheet in SHEETS.items():
        folder = kit / name
        folder.mkdir(parents=True)
        rows = hr.read_csv(ROOT / sheet.source)
        blank = [{c: r.get(c, "") for c in sheet.columns} for r in rows]
        for b in blank:  # answer columns empty, whatever the original called them
            b.update(dict.fromkeys([ID, *sheet.values, CONF, WHY], ""))
        entry: dict[str, Any] = {
            "source": sheet.source,
            "source_sha256": sources[name],
            "cases": {r[sheet.key]: shown_hash(sheet, r) for r in rows},
            "files": {},
        }
        if name == "compatibility":  # the documents, but not key.json, which names the problems
            docs = ROOT / Path(sheet.source).parent / "documents"
            shutil.copytree(docs, folder / "documents")
            entry["documents"] = {p.name: sha(p.read_bytes()) for p in sorted((folder / "documents").iterdir())}  # fmt: skip
        for reviewer in REVIEWERS:
            path = folder / f"reviewer_{reviewer}.csv"
            write_csv(path, sheet.columns, blank)
            entry["files"][path.name] = sha(path.read_bytes())
        manifest["sheets"][name] = entry
    (kit / "score_review").mkdir()
    for reviewer in REVIEWERS:
        path = kit / "score_review" / f"reviewer_{reviewer}.csv"
        write_csv(path, SCORE_COLUMNS, [])
    (kit / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return manifest


# ---------------------------------------------------------------------- check
@dataclass
class Submission:
    path: Path
    status: str = "complete"  # complete | incomplete | invalid
    reviewer: str = ""
    problems: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    rows: dict[str, Row] = field(default_factory=dict)

    def summary(self) -> dict[str, Any]:
        return {
            "file": self.path.name,
            "sha256": sha(self.path.read_bytes()),
            "reviewer": self.reviewer,
            "status": self.status,
            "answered": len(self.rows) - len(self.missing),
            "cases": len(self.rows),
            "problems": self.problems[:50],
            "missing": self.missing[:50],
        }


def needed(sheet: KitSheet, column: str, row: Row) -> bool:
    if column not in sheet.only_if:
        return True
    other, value = sheet.only_if[column]
    return row.get(other) == value


def check(name: str, path: Path, kit: Path = KIT) -> Submission:
    sheet = SHEETS[name]
    cases = json.loads((kit / "manifest.json").read_text(encoding="utf-8"))["sheets"][name]["cases"]
    sub = Submission(path)
    rows = hr.read_csv(path)
    if not rows or not set(sheet.columns) <= rows[0].keys():
        sub.status = "invalid"
        sub.problems.append(f"the file needs the columns {sheet.columns}")
        return sub
    seen = Counter(r[sheet.key] for r in rows)
    sub.problems += [f"{k}: {n} rows with this id" for k, n in seen.items() if n > 1]
    sub.problems += [f"{k}: unknown case" for k in seen if k not in cases]
    sub.problems += [f"{k}: case is missing" for k in cases if k not in seen]
    ids = {r[ID] for r in rows if r[ID]}
    if len(ids) > 1:
        sub.problems.append(f"more than one reviewer id: {sorted(ids)}")
    sub.reviewer = next(iter(ids), "")
    for row in rows:
        key = row[sheet.key]
        if key in cases and shown_hash(sheet, row) != cases[key]:
            sub.problems.append(f"{key}: the case text was changed")
        for column, allowed in (*sheet.values.items(), (CONF, CONFIDENCE)):
            row[column] = row[column].lower()
            if row[column] and row[column] not in allowed:
                sub.problems.append(f"{key}: {column} is {row[column]!r}, not one of {allowed}")
        for column in sheet.only_if:
            if row[column] and not needed(sheet, column, row):
                other, value = sheet.only_if[column]
                sub.problems.append(f"{key}: {column} is only for {other} = {value}")
        answered = all(row[c] for c in sheet.values if needed(sheet, c, row)) and row[CONF]
        if not answered:
            sub.missing.append(key)
        sub.rows[key] = row
    if sub.rows and not sub.reviewer and not sub.missing:
        sub.problems.append("reviewer_id is empty")
    if sub.problems:
        sub.status = "invalid"
    elif sub.missing or not sub.reviewer:
        sub.status = "incomplete"
    return sub


# ---------------------------------------------------------------------- agreement
def rate(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def weighted_kappa(a: list[str], b: list[str], order: tuple[str, ...]) -> float | None:
    """Linear weights; only for answers whose values have an order."""
    n, k = len(a), len(order)
    if not n or k < 2:
        return None
    pos = {v: i for i, v in enumerate(order)}

    def w(i: int, j: int) -> float:
        return 1 - abs(i - j) / (k - 1)

    observed = sum(w(pos[x], pos[y]) for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(pos[x] for x in a), Counter(pos[y] for y in b)
    chance = sum(w(i, j) * ca[i] * cb[j] for i in range(k) for j in range(k)) / n**2
    return round((observed - chance) / (1 - chance), 4) if chance < 1 else None


def per_class(a: list[str], b: list[str]) -> dict[str, Any]:
    """Specific agreement: of all uses of a class by either reviewer, the share in agreement."""
    out = {}
    for c in sorted({*a, *b}):
        both = sum(x == y == c for x, y in zip(a, b, strict=True))
        uses = sum(x == c for x in a) + sum(y == c for y in b)
        out[c] = {"reviewer_a": a.count(c), "reviewer_b": b.count(c), "specific_agreement": rate(2 * both, uses)}  # fmt: skip
    return out


def column_agreement(
    sheet: KitSheet, column: str, ra: dict[str, Row], rb: dict[str, Row]
) -> dict[str, Any]:
    keys = [k for k in ra if ra[k][column] and rb[k][column]]
    a, b = [ra[k][column] for k in keys], [rb[k][column] for k in keys]
    base = hr.agreement(dict(zip(keys, a, strict=True)), dict(zip(keys, b, strict=True)))
    order = CONFIDENCE if column == CONF else SEVERITY if column in sheet.ordinal else None
    return {
        "cases_both_answered": base["cases"],
        "raw_agreement": base["agreement"],
        "disagreement_rate": None if base["agreement"] is None else round(1 - base["agreement"], 4),
        "cohen_kappa": base["cohen_kappa"],
        "weighted_kappa_linear": weighted_kappa(a, b, order) if order else "not ordinal",
        "per_class": per_class(a, b),
        "disagreements": base["to_adjudicate"],
    }


def target_folder(name: str, out: str) -> Path:
    folder = RESULTS / name / out
    if folder.exists():
        sys.exit(f"{folder} exists; results are never overwritten")
    return folder


def compare(name: str, a: Path, b: Path, out: str, kit: Path = KIT) -> dict[str, Any]:
    sheet = SHEETS[name]
    subs = [check(name, p, kit) for p in (a, b)]
    for s in subs:
        if s.status != "complete":
            sys.exit(f"{s.path.name}: {s.status}. Agreement is computed only for complete, valid "
                     f"submissions. Run 'check' for the list.")  # fmt: skip
    sa, sb = subs
    if sa.reviewer == sb.reviewer:
        sys.exit("both files carry the same reviewer id; two independent reviewers are needed")
    result = {
        "sheet": name,
        "note": "Agreement between two people on synthetic cases written by an AI assistant.",
        "submissions": [s.summary() for s in subs],
        "agreement": {
            c: column_agreement(sheet, c, sa.rows, sb.rows) for c in (*sheet.values, CONF)
        },
        "identical_submissions": all(
            sa.rows[k][c] == sb.rows[k][c] for k in sa.rows for c in (*sheet.values, WHY)
        ),
    }
    split = {k for c in sheet.values for k in result["agreement"][c]["disagreements"]}
    adjudication = []
    for key, ra in sa.rows.items():
        rb = sb.rows[key]
        row = {sheet.key: key, **{c: ra[c] for c in sheet.shown}}
        for c in sheet.values:
            row |= {f"a_{c}": ra[c], f"b_{c}": rb[c], f"final_{c}": "" if key in split else ra[c]}
        row |= {"final_source": "adjudication" if key in split else "agreement",
                "a_explanation": ra[WHY], "b_explanation": rb[WHY],
                "adjudicator_id": "", "adjudication_note": ""}  # fmt: skip
        adjudication.append(row)
    folder = target_folder(name, out)
    folder.mkdir(parents=True)
    write_csv(folder / "adjudication.csv", list(adjudication[0]), adjudication)
    result["cases_to_adjudicate"] = len(split)
    (folder / "agreement.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------------- engine against people
def evaluate(name: str, path: Path, out: str, kit: Path = KIT) -> dict[str, Any]:
    if name not in hr.EVALUATE:
        sys.exit(f"No engine comparison for '{name}' yet: which finding answers which question is "
                 f"decided in Step 8.2. Agreement between reviewers works already.")  # fmt: skip
    sheet = SHEETS[name]
    cases = json.loads((kit / "manifest.json").read_text(encoding="utf-8"))["sheets"][name]["cases"]
    rows = hr.read_csv(path)
    problems = [k for k in cases if k not in {r[sheet.key] for r in rows}]
    final: dict[str, Row] = {}
    for r in rows:
        values = {c: r.get(f"final_{c}", "").lower() for c in sheet.values}
        if not all(values[c] for c in sheet.values if needed(sheet, c, values)):
            problems.append(f"{r[sheet.key]}: final answer missing")
        elif any(v and v not in sheet.values[c] for c, v in values.items()):
            problems.append(f"{r[sheet.key]}: final answer not allowed")
        elif r.get("final_source") == "adjudication" and not r.get("adjudicator_id"):
            problems.append(f"{r[sheet.key]}: adjudicated without an adjudicator_id")
        final[r[sheet.key]] = {**{c: r[c] for c in sheet.shown}, **values}
    if problems:
        sys.exit("Refused, nothing is filled in for you:\n" + "\n".join(problems[:50]))
    manifest = json.loads(hr.MANIFEST.read_text(encoding="utf-8"))
    for ref, expected in manifest[name]["references"].items():
        if hr.file_hash(ref) != expected:
            sys.exit(f"{ref} is not the frozen file")
    result = {
        "sheet": name,
        "adjudicated_file_sha256": sha(path.read_bytes()),
        "note": "Engine and author answers judged by adjudicated human answers on synthetic cases.",
        "metrics": hr.EVALUATE[name](final),
    }
    folder = target_folder(name, out)
    folder.mkdir(parents=True)
    (folder / "evaluation.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------------- numeric scores
def read_scores(path: Path) -> tuple[dict[str, Row], list[str]]:
    rows, problems = hr.read_csv(path), []
    if rows and not set(SCORE_COLUMNS) <= rows[0].keys():
        return {}, [f"the file needs the columns {SCORE_COLUMNS}"]
    out: dict[str, Row] = {}
    for r in rows:
        key = r["pair_id"]
        if key in out:
            problems.append(f"{key}: twice")
        for s in SCORES:
            reason = r[s.replace("_score", "_abstain_reason")]
            if bool(r[s]) == bool(reason):
                problems.append(f"{key}: give either {s} or its abstain reason")
            elif r[s]:
                try:
                    if not 0 <= float(r[s]) <= 100:
                        raise ValueError
                except ValueError:
                    problems.append(f"{key}: {s} must be a number from 0 to 100")
        for column, allowed in (COMPAT_CATEGORIES | JOB_CATEGORIES).items():
            if r[column].lower() not in allowed:
                problems.append(f"{key}: {column} must be one of {allowed}")
        for column in ("requirements_in_job", "requirements_judged"):
            if not r[column].isdigit():
                problems.append(f"{key}: {column} must be a whole number")
        if r[CONF].lower() not in CONFIDENCE or not r[ID]:
            problems.append(f"{key}: reviewer_id and reviewer_confidence are required")
        out[key] = r
    return out, problems


def score_agreement(a: Path, b: Path, out: str) -> dict[str, Any]:
    (ra, pa), (rb, pb) = read_scores(a), read_scores(b)
    if pa or pb or not ra or ra.keys() != rb.keys():
        sys.exit("Refused: " + "; ".join([*pa, *pb][:20] or ["the two files must hold the same pairs"]))  # fmt: skip
    result: dict[str, Any] = {"pairs": len(ra)}
    for s in SCORES:
        both = [(float(ra[k][s]), float(rb[k][s])) for k in ra if ra[k][s] and rb[k][s]]
        diffs = [x - y for x, y in both]
        result[s] = {
            "both_scored": len(both),
            "a_abstained": sum(not r[s] for r in ra.values()),
            "b_abstained": sum(not r[s] for r in rb.values()),
            "mean_absolute_difference": round(statistics.fmean(map(abs, diffs)), 2) if diffs else None,
            "rmse_difference": round(math.sqrt(statistics.fmean(d * d for d in diffs)), 2) if diffs else None,
            "mean_signed_difference_a_minus_b": round(statistics.fmean(diffs), 2) if diffs else None,
            "max_absolute_difference": round(max(map(abs, diffs)), 2) if diffs else None,
            "within_5_points": rate(sum(abs(d) <= 5 for d in diffs), len(diffs)),
            "pearson": round(statistics.correlation(*zip(*both, strict=True)), 4) if len(both) > 2 else None,
        }  # fmt: skip
    folder = target_folder("scores", out)
    folder.mkdir(parents=True)
    (folder / "agreement.json").write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    return result


# ---------------------------------------------------------------------- main
def status(kit: Path = KIT) -> dict[str, Any]:
    out = {}
    for name in SHEETS:
        for reviewer in REVIEWERS:
            s = check(name, kit / name / f"reviewer_{reviewer}.csv", kit)
            out[f"{name}/reviewer_{reviewer}"] = f"{s.status}, {len(s.rows) - len(s.missing)}/{len(s.rows)}"  # fmt: skip
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)  # fmt: skip
    p.add_argument(
        "action", choices=("prepare", "status", "check", "compare", "evaluate", "scores")
    )
    p.add_argument("args", nargs="*")
    p.add_argument("--out")
    p.add_argument(
        "--kit", type=Path, default=KIT, help="another kit, e.g. evaluation/review_kits/pilot_8_2a"
    )
    a = p.parse_args(argv)
    if a.action in {"compare", "evaluate", "scores"} and not a.out:
        p.error("--out NAME is needed")
    if a.action == "prepare":
        m = prepare()
        print({n: len(s["cases"]) for n, s in m["sheets"].items()})
        return 0
    if a.action == "status":
        print(json.dumps(status(), indent=1))
        return 0
    if a.action == "check":
        name, *files = a.args
        subs = [check(name, Path(f), a.kit) for f in files]
        print(json.dumps([s.summary() for s in subs], indent=1))
        return 0 if all(s.status == "complete" for s in subs) else 1
    if a.action == "compare":
        name, fa, fb = a.args
        print(json.dumps(compare(name, Path(fa), Path(fb), a.out, a.kit), indent=1)[:4000])
    elif a.action == "evaluate":
        name, file = a.args
        print(json.dumps(evaluate(name, Path(file), a.out, a.kit), indent=1)[:4000])
    else:
        fa, fb = a.args
        print(json.dumps(score_agreement(Path(fa), Path(fb), a.out), indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
