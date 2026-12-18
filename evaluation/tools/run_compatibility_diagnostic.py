"""Compare compatibility reports with the labels of ``datasets/compatibility_v2`` (Phase 6.1).

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_diagnostic.py development
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_diagnostic.py heldout --save heldout_run1
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\run_compatibility_diagnostic.py exposed_v1 --save exposed_v1_run1

``heldout`` needs ``--save`` and the recorded freeze ``phase6_1``. Results are never replaced.
``exposed_v1`` repeats the three Phase 6 splits with the present engine. Those documents were
known while the engine was corrected: this is a regression check and no new accuracy.

Issues are counted as in ``run_compatibility_benchmark.py``. In addition:
    concrete             every labelled concrete problem, also those that cannot be detected
    concrete_supported   without the problems that the labels name as unsupported
    answers              outcomes, unsupported checks and page kinds that the labels ask for
    eligibility          documents whose eligible root causes are exactly the labelled ones
Synthetic documents and labels by the author of the engine: diagnostic, not independent.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any

import run_compatibility_benchmark as v1

from ats_engine.compatibility.analyzer import CompatibilityAnalyzer
from ats_engine.core.config import ParserIsolation, Settings
from ats_engine.core.errors import ATSEngineError
from ats_engine.domain.compatibility import RuleOutcome, ScoringEligibility, scoring_input
from ats_engine.extraction.service import ExtractionService

DATA = v1.ROOT / "evaluation" / "datasets" / "compatibility_v2"
RESULTS = v1.ROOT / "evaluation" / "benchmarks" / "compatibility_v2"


def evaluate(split: str) -> dict[str, Any]:
    labels = json.loads((DATA / split / "labels.json").read_text(encoding="utf-8"))["documents"]
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    analyzer = CompatibilityAnalyzer(settings, ExtractionService(settings))
    same_process = settings.model_copy(update={"parser_isolation": ParserIsolation.IN_PROCESS})
    second = CompatibilityAnalyzer(same_process, analyzer.extraction)
    rows: list[dict[str, Any]] = []
    outcomes: dict[str, Any] = {}
    for label in labels:
        data = (DATA / label["file"]).read_bytes()
        name = Path(label["file"]).name
        report, again = analyzer.analyze_upload(name, data), second.analyze_upload(name, data)
        try:
            document = second.parser.parse_upload(name, data)
        except ATSEngineError:
            document = None
        found = v1.predicted(report)
        wanted = {p["key"]: p for p in label["problems"]}
        side = {k for c in label["consequences"] for k in v1.FAMILIES.get(c, {c})}
        rules = {r.rule_id: r for r in report.rules}
        result = {k: r.outcome.value for k, r in rules.items()}
        data_for_score = scoring_input(report)
        outcomes[label["doc_id"]] = (result, data_for_score.eligible)

        checks = {c.check_id: c.outcome.value for c in report.coverage.unsupported}
        facts = report.characteristics
        kinds = [k.value for k in facts.page_kinds.values()] if facts else []
        answers = [(f"{k} {result[k]}", result[k] in v) for k, v in label["expect"].items()]
        answers += [(f"{k} {checks[k]}", checks[k] == v) for k, v in label["checks"].items()]
        if label["page_kinds"]:
            answers.append((f"pages {kinds}", kinds == label["page_kinds"]))

        # What must never be eligible, whatever the labels say about this document.
        never = [
            i.root_cause_id
            for i in report.issues
            if i.scoring_eligibility is ScoringEligibility.ELIGIBLE
            and not any(rules[m].outcome is RuleOutcome.FAIL for m in i.rule_ids)
        ]
        eligible = sorted(data_for_score.eligible)
        missing = sorted(set(label["eligible"]) - set(eligible))
        row = {
            "doc_id": label["doc_id"],
            "status": report.analysis_status.value,
            "found": found,
            "correct": sorted(found.keys() & wanted.keys()),
            "false": sorted(found.keys() - wanted.keys() - side),
            "false_warnings": sorted(k for k in found.keys() - wanted.keys() - side if found[k] == "warning"),
            "missed": sorted(wanted.keys() - found.keys()),
            "side_effects": sorted((found.keys() & side) - wanted.keys()),
            "concrete_correct": sorted(k for k, p in wanted.items() if p["concrete"] and found.get(k) == "fail"),
            "concrete_missed": sorted(k for k, p in wanted.items() if p["concrete"] and found.get(k) != "fail"),
            "false_failures": sorted(k for k, v in found.items() if v == "fail" and k not in side and not (k in wanted and wanted[k]["concrete"])),
            "unsupported": label["unsupported"],
            "answers": len(answers),
            "answers_wrong": [a for a, good in answers if not good],
            "page_kinds": kinds,
            "eligible": eligible,
            "eligible_unjustified": sorted(set(eligible) - set(label["eligible"])) + never,
            "eligible_missing": missing,
            "eligible_twice": len(eligible) != len(set(eligible)),
            "needs_policy": data_for_score.needs_policy,
            "excluded": data_for_score.excluded,
            "consequence_links": {i.root_cause_id: i.possible_consequence_of for i in report.issues if i.possible_consequence_of},
            "evidence": sum(len(r.evidence) for r in report.rules),
            "evidence_errors": v1.evidence_errors(report, document),
            "identical_when_repeated": report.deterministic_view() == again.deterministic_view(),
            "same_as": label["same_as"],
        }  # fmt: skip
        if label["same_as"]:
            row["differs_from_same_as"] = outcomes[label["same_as"]] != outcomes[label["doc_id"]]
        rows.append(row)
    return {"split": split, "summary": summarise(rows), "documents": rows}


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def total(key: str, documents: list[dict[str, Any]] = rows) -> int:
        return sum(len(r[key]) for r in documents)

    def named(key: str, supported: bool | None = None) -> list[str]:
        return [f"{r['doc_id']}: {x}" for r in rows for x in r[key]
                if supported is None or (x not in r["unsupported"]) is supported]  # fmt: skip

    hits, wrong = total("concrete_correct"), total("false_failures")
    supported_hits = len(named("concrete_correct", supported=True))
    answers, pairs = sum(r["answers"] for r in rows), [r for r in rows if r["same_as"]]
    return {
        "documents": len(rows),
        "all": v1.rates(total("correct"), total("false"), total("missed")),
        "concrete": v1.rates(hits, wrong, total("concrete_missed")),
        "concrete_supported": v1.rates(supported_hits, wrong, len(named("concrete_missed", supported=True))),
        "false_failures": named("false_failures"),
        "false_warnings": named("false_warnings"),
        "missed_supported": named("missed", supported=True),
        "missed_unsupported": named("missed", supported=False),
        "side_effects": named("side_effects"),
        "answers": f"{answers - total('answers_wrong')}/{answers}",
        "answers_wrong": named("answers_wrong"),
        "eligibility": f"{sum(not (r['eligible_unjustified'] or (set(r['eligible_missing']) and not r['unsupported']) or r['eligible_twice']) for r in rows)}/{len(rows)}",
        "eligible_unjustified": named("eligible_unjustified"),
        "eligible_missing": named("eligible_missing"),
        "evidence": {"pieces": sum(r["evidence"] for r in rows), "errors": total("evidence_errors")},
        "repeatable": f"{sum(r['identical_when_repeated'] for r in rows)}/{len(rows)}",
        "equivalent_pairs": f"{sum(not r['differs_from_same_as'] for r in pairs)}/{len(pairs)}",
    }  # fmt: skip


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("split", choices=["development", "heldout", "corrected", "exposed_v1"])
    parser.add_argument("--save", metavar="NAME")
    args = parser.parse_args()
    target = RESULTS / args.save if args.save else None
    if target and target.exists():
        raise SystemExit(f"{target} exists. Results are never replaced.")
    if args.split == "heldout":
        if target is None:
            raise SystemExit("The held-out split needs --save, so that every run is recorded.")
        tool = str(Path(__file__).with_name("freeze.py"))
        if subprocess.run([sys.executable, tool, "verify", "phase6_1"], check=False).returncode:
            raise SystemExit("The frozen state changed.")
    if args.split == "exposed_v1":
        runs = {s: v1.evaluate(s) for s in ("development", "validation", "test")}
        result: dict[str, Any] = {
            "split": "exposed_v1",
            "note": "Known documents: regression check, not held-out accuracy.",
            "summary": {s: r["summary"] for s, r in runs.items()},
            "documents": [d for r in runs.values() for d in r["documents"]],
        }
    else:
        result = evaluate(args.split)
    result["python"] = platform.python_version()
    if target:
        target.mkdir(parents=True)
        text = json.dumps(result, indent=1, ensure_ascii=False)
        (target / "results.json").write_text(text + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
