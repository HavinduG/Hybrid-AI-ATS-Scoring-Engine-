"""Check completed review sheets and compare them with frozen predictions and author labels.

Usage, from the project folder::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\human_review.py
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\human_review.py matching R1.csv R2.csv --out run1

Without arguments: the state of the three original sheets. With a dataset name and files, one
file per reviewer (the file name is the reviewer's alias). Instructions for reviewers:
docs/HUMAN_REVIEW_GUIDE.md.

Only labels written by a person count. An empty field stays empty: it is never filled from
the author's labels, and it is never scored. Reviewers are never merged into one answer.
Results are never overwritten.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path
from typing import Any

import yaml

from ats_engine.domain.matching import MatchStatus

ROOT = Path(__file__).resolve().parents[2]
DATASETS = ROOT / "evaluation" / "datasets"
BENCHMARKS = ROOT / "evaluation" / "benchmarks"
MANIFEST = DATASETS / "human_review_manifest.json"
OUT = BENCHMARKS / "human_review_v1"
STATUSES = tuple(s.value for s in MatchStatus)
CONFIRMED = MatchStatus.CONFIRMED.value
ABSTAINED = {MatchStatus.INSUFFICIENT_INFORMATION.value, MatchStatus.AMBIGUOUS.value}
# How much support a status shows; every status that is not here shows none.
SUPPORT = {"confirmed": 3, "partial": 2, "related": 1}
RELATIONS = ("entailment", "contradiction", "neutral")
RELEVANCE = ("supporting", "contradictory", "related", "unrelated", "ambiguous")
Row = dict[str, str]
Labels = dict[str, str]


@dataclass(frozen=True)
class Sheet:
    path: str
    key: str
    label: str  # the column that decides
    values: dict[str, tuple[str, ...]]  # reviewer columns with a fixed set of values
    free_text: tuple[str, ...]
    references: tuple[str, ...]  # frozen labels and predictions


SHEETS = {
    "matching": Sheet(
        "evaluation/datasets/confirmation_challenge_v1/human_review.csv",
        "case_id",
        "reviewer_status",
        {"reviewer_status": STATUSES},
        ("reviewer_notes",),
        (
            "evaluation/datasets/confirmation_challenge_v1/author_labels.yaml",
            "evaluation/benchmarks/confirmation_challenge_v1/step42_first_run/results.json",
        ),
    ),
    "retrieval": Sheet(
        "evaluation/benchmarks/hybrid_v1/run2/retrieval_human_review.csv",
        "id",
        "human_relevance",
        {
            "human_relevance": RELEVANCE,
            "human_evidence_sufficiency": ("sufficient", "insufficient"),
        },
        ("human_comments",),
        (
            "evaluation/benchmarks/hybrid_v1/run2/retrieval_rows.json",
            "evaluation/datasets/model_comparison_v1/stress.yaml",
        ),
    ),
    "nli": Sheet(
        "evaluation/datasets/nli_v1/human_review.csv",
        "case_id",
        "reviewer_relationship",
        {"reviewer_relationship": RELATIONS, "reviewer_requirement_status": STATUSES},
        ("reviewer_comments",),
        (
            "evaluation/datasets/nli_v1/pairs.yaml",
            "evaluation/benchmarks/nli_v1/run1/test.json",
            "evaluation/benchmarks/nli_v1/run1/calibration.json",
        ),
    ),
}


# ---------------------------------------------------------------------- reading
def read_csv(path: Path) -> list[Row]:
    """Excel may save with semicolons and other line ends; the text must stay the same."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError:
        sys.exit(f"{path.name}: not UTF-8. In Excel, save as 'CSV UTF-8'.")
    header = text.partition("\n")[0]
    mark = ";" if header.count(";") > header.count(",") else ","
    rows = csv.DictReader(io.StringIO(text, newline=""), delimiter=mark)
    return [
        {k: (v or "").replace("\r\n", "\n").strip() for k, v in r.items() if k is not None}
        for r in rows
    ]


def case_hash(sheet: Sheet, row: Row) -> str:
    """Over everything the reviewer was shown, and nothing the reviewer writes."""
    shown = {k: v for k, v in row.items() if k not in {*sheet.values, *sheet.free_text}}
    return hashlib.sha256(json.dumps(shown, sort_keys=True).encode()).hexdigest()


def file_hash(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def build_manifest() -> dict[str, Any]:
    out = {}
    for name, sheet in SHEETS.items():
        rows = read_csv(ROOT / sheet.path)
        if any(r[c] for r in rows for c in (*sheet.values, *sheet.free_text)):
            sys.exit(f"{sheet.path} has been written in; the manifest describes blank sheets")
        out[name] = {
            "sheet": sheet.path,
            "cases": {r[sheet.key]: case_hash(sheet, r) for r in rows},
            "references": {p: file_hash(p) for p in sheet.references},
        }
    return out


# ---------------------------------------------------------------------- checking
@dataclass
class Review:
    reviewer: str
    status: str = "unreviewed"
    reviewed: int = 0
    total: int = 0
    problems: list[str] = field(default_factory=list)
    missing_labels: list[str] = field(default_factory=list)
    rows: dict[str, Row] = field(default_factory=dict)  # complete rows only

    def summary(self) -> dict[str, Any]:
        return {
            "reviewer": self.reviewer,
            "status": self.status,
            "reviewed": f"{self.reviewed}/{self.total}",
            "coverage": round(self.reviewed / self.total, 4) if self.total else 0.0,
            "problems": self.problems,
            "missing_labels": self.missing_labels,
        }


def complete(name: str, sheet: Sheet, row: Row) -> bool:
    if name == "retrieval":  # sufficiency only means something for supporting evidence
        supporting = row["human_relevance"] == "supporting"
        return bool(row["human_relevance"]) and (
            not supporting or bool(row["human_evidence_sufficiency"])
        )
    return all(row[c] for c in sheet.values)


def check(name: str, path: Path, manifest: dict[str, Any]) -> Review:
    sheet, cases = SHEETS[name], manifest[name]["cases"]
    review = Review(path.stem, total=len(cases))
    rows = read_csv(path)
    columns = {sheet.key, *sheet.values}
    if not rows or not columns <= rows[0].keys():
        review.status = "invalid"
        review.problems.append(f"the sheet needs the columns {sorted(columns)}")
        return review
    seen = Counter(r[sheet.key] for r in rows)
    review.problems += [f"{k}: {n} rows with this id" for k, n in seen.items() if n > 1]
    review.problems += [f"{k}: unknown case" for k in seen if k not in cases]
    review.problems += [f"{k}: case is missing" for k in cases if k not in seen]
    for row in rows:
        key = row[sheet.key]
        if key in cases and case_hash(sheet, row) != cases[key]:
            review.problems.append(f"{key}: the case text was changed")
        for column, allowed in sheet.values.items():
            row[column] = row[column].lower()
            if row[column] and row[column] not in allowed:
                review.problems.append(f"{key}: {column} is {row[column]!r}, not one of {allowed}")
        if complete(name, sheet, row):
            review.rows[key] = row
        else:
            review.missing_labels.append(key)
    review.reviewed = len(review.rows)
    if review.problems:
        review.status = "invalid"
    elif review.reviewed == review.total:
        review.status = "fully_reviewed"
    elif any(r[c] for r in rows for c in sheet.values):
        review.status = "partially_reviewed"
    return review


# ---------------------------------------------------------------------- metrics
def rate(a: float, b: float) -> float | None:
    return round(a / b, 4) if b else None


def classes(human: Labels, other: Labels) -> dict[str, Any]:
    """``other`` judged by ``human``. Only cases that both have."""
    pairs = [(h, other[k]) for k, h in human.items() if k in other]
    per_class: dict[str, Any] = {}
    f1 = []
    for c in sorted({x for p in pairs for x in p}):
        right = sum(h == o == c for h, o in pairs)
        said, true = sum(o == c for _, o in pairs), sum(h == c for h, _ in pairs)
        per_class[c] = {
            "precision": rate(right, said),
            "recall": rate(right, true),
            "f1": rate(2 * right, said + true),
            "human": true,
            "predicted": said,
        }
        if true:  # averaged over the classes that the reviewer used
            f1.append(2 * right / (said + true))
    confusion: dict[str, Counter[str]] = defaultdict(Counter)
    for h, o in pairs:
        confusion[h][o] += 1
    return {
        "cases": len(pairs),
        "accuracy": rate(sum(h == o for h, o in pairs), len(pairs)),
        "macro_f1": rate(sum(f1), len(f1)),
        "per_class": per_class,
        "confusion_human_to_predicted": {h: dict(c) for h, c in sorted(confusion.items())},
    }


def decisions(human: Labels, engine: Labels) -> dict[str, Any]:
    """The engine's match statuses judged by a reviewer."""
    pairs = [(h, engine[k]) for k, h in human.items()]
    out = classes(human, engine)
    confirmed = out["per_class"].get(CONFIRMED, {"precision": None, "recall": None, "f1": None})
    return {
        "confirmed_precision": confirmed["precision"],
        "confirmed_recall": confirmed["recall"],
        "confirmed_f1": confirmed["f1"],
        "false_confirmations": sum(e == CONFIRMED != h for h, e in pairs),
        "false_downgrades": sum(SUPPORT.get(e, 0) < SUPPORT.get(h, 0) for h, e in pairs),
        "abstention_rate": rate(sum(e in ABSTAINED for _, e in pairs), len(pairs)),
        "confirmation_coverage": rate(sum(e == CONFIRMED for _, e in pairs), len(pairs)),
    } | out


def agreement(a: Labels, b: Labels) -> dict[str, Any]:
    """Raw agreement and Cohen's kappa on the cases that both reviewers labelled."""
    both = [k for k in a if k in b]
    n = len(both)
    same = sum(a[k] == b[k] for k in both)
    left, right = Counter(a[k] for k in both), Counter(b[k] for k in both)
    chance = sum(left[c] * right[c] for c in left) / n**2 if n else 0.0
    return {
        "cases": n,
        "agreement": rate(same, n),
        # Undefined when both used one and the same label throughout.
        "cohen_kappa": rate(same / n - chance, 1 - chance) if n else None,
        "to_adjudicate": [k for k in both if a[k] != b[k]],
    }


# ---------------------------------------------------------------------- frozen references
def load_json(path: str) -> Any:
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def evaluate_matching(rows: dict[str, Row]) -> dict[str, Any]:
    labels, results = SHEETS["matching"].references
    author = yaml.safe_load((ROOT / labels).read_text(encoding="utf-8"))
    engine = {r["id"]: r["got"] for r in load_json(results)["rows"]}
    human = {k: r["reviewer_status"] for k, r in rows.items()}
    return {
        "engine_judged_by_reviewer": decisions(human, engine),
        "author_judged_by_reviewer": {
            # The author accepted several statuses for some cases.
            "in_accepted": rate(
                sum(h in author[k]["accepted"] for k, h in human.items()), len(human)
            ),
            "first_choice": classes(human, {k: v["accepted"][0] for k, v in author.items()}),
        },
        "differs_from_author": [k for k, h in human.items() if h not in author[k]["accepted"]],
    }


def retrieval_reference() -> dict[tuple[str, str], tuple[int, str]]:
    """(requirement, passage) -> frozen MiniLM rank and author label."""
    sys.path.insert(0, str(ROOT))
    from evaluation.semantic.compare import documents

    texts = {
        p["id"]: " ".join(p["text"].split())
        for d in documents()
        if d["set"] == "stress_50"
        for p in d["passages"]
    }
    names = {"supports": "supporting", "denies": "contradictory", "hard": "related"}
    out = {}
    for r in load_json(SHEETS["retrieval"].references[0]):
        if r["set"] != "stress_50":
            continue
        label = {texts[i]: names[k] for k, ids in r["labels"].items() for i in ids}
        for s in r["shown"]:
            text = " ".join(s["text"].split())
            out[r["requirement"], text] = (s["rank"], label.get(text, "unrelated"))
    return out


def evaluate_retrieval(rows: dict[str, Row]) -> dict[str, Any]:
    reference = retrieval_reference()
    found = {k: reference[r["job_requirement"], r["cv_passage"]] for k, r in rows.items()}
    human = {k: r["human_relevance"] for k, r in rows.items()}
    shown = Counter(requirement for requirement, _ in reference)
    ranked: dict[str, dict[int, str]] = defaultdict(dict)
    for k, r in rows.items():
        ranked[r["job_requirement"]][found[k][0]] = human[k]
    # A ranking can only be judged when every passage of it has a label.
    whole = [r for q, r in ranked.items() if len(r) == shown[q]]
    n = len(whole)
    best = [min((k for k, v in r.items() if v == "supporting"), default=None) for r in whole]
    return {
        "minilm_top_3_judged_by_reviewer": {
            "requirements_fully_labelled": n,
            "requirements_in_the_sheet": len(shown),
            "precision@1": rate(sum(r.get(1) == "supporting" for r in whole), n),
            "precision@3": rate(sum(v == "supporting" for r in whole for v in r.values()), 3 * n),
            "supporting_in_top_3": rate(sum(b is not None for b in best), n),
            "contradictory_in_top_3": rate(sum("contradictory" in r.values() for r in whole), n),
            "mrr@3": rate(sum(1 / b for b in best if b), n),
        },
        "sufficient_among_supporting": rate(
            sum(r["human_evidence_sufficiency"] == "sufficient" for r in rows.values()
                if r["human_relevance"] == "supporting"),
            sum(v == "supporting" for v in human.values()),
        ),
        "author_judged_by_reviewer": classes(human, {k: v[1] for k, v in found.items()}),
        "recall": None,
        "recall_note": "Not reported. The sheet holds only the three best passages of MiniLM per "
        "requirement, so relevant passages that it ranked lower were never judged.",
    }  # fmt: skip


def evaluate_nli(rows: dict[str, Row]) -> dict[str, Any]:
    sys.path.insert(0, str(ROOT))
    from evaluation.semantic.compare_nli import pair_rows

    author = {r["premise"]: r for r in pair_rows("dev", "val", "test")}
    _, test, calibration = SHEETS["nli"].references
    frozen = [*load_json(test)["pairs"], *load_json(calibration)["rows"]]
    model = {r["premise"]: r["predicted"] for r in frozen}
    human = {k: r["reviewer_relationship"] for k, r in rows.items()}
    status = {k: r["reviewer_requirement_status"] for k, r in rows.items()}
    source = {k: author[r["premise"]] for k, r in rows.items()}
    return {
        "note": "The NLI model was not adopted. This is historical analysis.",
        "nli_model_judged_by_reviewer": classes(
            human, {k: model[r["premise"]] for k, r in rows.items()}
        ),
        "author_relation_judged_by_reviewer": classes(
            human, {k: r["relation"] for k, r in source.items()}
        ),
        "author_status_in_accepted": rate(
            sum(status[k] in r["accepted"] for k, r in source.items()), len(rows)
        ),
    }


EVALUATE = {"matching": evaluate_matching, "retrieval": evaluate_retrieval, "nli": evaluate_nli}


def evaluate(name: str, files: list[Path], manifest: dict[str, Any]) -> dict[str, Any]:
    for path, expected in manifest[name]["references"].items():
        if file_hash(path) != expected:
            sys.exit(f"{path} is not the frozen file; the comparison would be meaningless")
    names = [f.stem for f in files]
    if len(set(names)) != len(names):
        sys.exit("two files have the same name, which is the reviewer's alias")
    reviews = [check(name, f, manifest) for f in files]
    out: dict[str, Any] = {
        "dataset": name,
        "cases_sha256": hashlib.sha256(
            json.dumps(manifest[name]["cases"], sort_keys=True).encode()
        ).hexdigest(),
        "limits": "Synthetic cases written by an AI assistant. Review shows how well the engine "
        "agrees with a person on these cases, not its accuracy on real CVs.",
        "reviews": [],
    }
    usable = [r for r in reviews if r.rows and r.status != "invalid"]
    for r, path in zip(reviews, files, strict=True):
        entry = r.summary() | {"file_sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        if r in usable:
            entry["scope"] = "all cases" if r.status == "fully_reviewed" else "reviewed cases only"
            entry["metrics"] = EVALUATE[name](r.rows)
        else:
            entry["metrics"] = None
        out["reviews"].append(entry)
    label = SHEETS[name].label
    out["between_reviewers"] = [
        {"reviewers": [a.reviewer, b.reviewer]}
        | agreement(*({k: v[label] for k, v in r.rows.items()} for r in (a, b)))
        for a, b in combinations(usable, 2)
    ]
    out["consensus"] = None  # only an adjudicated sheet, passed as a file of its own, is one
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", nargs="?", choices=list(SHEETS))
    parser.add_argument("files", nargs="*", type=Path, help="one CSV per reviewer")
    parser.add_argument("--out", help="write results under this name")
    parser.add_argument("--write-manifest", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.write_manifest:
        with MANIFEST.open("x", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(build_manifest(), indent=1) + "\n")
        return 0
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not args.dataset:
        for name, sheet in SHEETS.items():
            s = check(name, ROOT / sheet.path, manifest)
            print(f"{name:10} {s.status:20} {s.reviewed}/{s.total}  {sheet.path}")
        return 0
    files = args.files or [ROOT / SHEETS[args.dataset].path]
    target = OUT / args.dataset / args.out / "results.json" if args.out else None
    if target and target.exists():
        sys.exit(f"{target} exists; results are never overwritten")
    result = evaluate(args.dataset, files, manifest)
    text = json.dumps(result, indent=1, ensure_ascii=False)
    print(text)
    if target:
        target.parent.mkdir(parents=True)
        target.write_text(text + "\n", encoding="utf-8")
    return 1 if any(r["status"] == "invalid" for r in result["reviews"]) else 0


if __name__ == "__main__":
    raise SystemExit(main())
