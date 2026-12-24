"""Record (or verify) the frozen state used for a held-out evaluation.

``record`` writes evaluation/benchmarks/freeze/<name>.json with the SHA-256 of every
source file of the engine (src/ats_engine), the parsing configuration file, the
dataset generator and benchmark tools, and the versions of the parsing libraries.
``verify`` recomputes the hashes and exits non-zero when anything changed.

``--profile phase3`` (Phase 3 extraction) also covers the extraction configuration,
the curated skills taxonomy, the extraction dataset generator, its specs, the
baselines, the benchmark runner and this tool, plus the NLP package versions.
``--profile phase4`` (requirement matching) adds the matching configuration, dataset
generator, specs and runner, and uses taxonomy 1.1.0.
``--profile phase6`` (document compatibility) adds its configuration, dataset and tools.
``--profile phase7_2`` (compatibility score) adds all scoring policies and the scoring tool.
``--profile phase7_3`` (job match score) adds matching policies, matching data sets and its tool.
``--profile phase7_4`` (scoring API) adds the semantic configuration, the API examples and the measuring tool.
``--profile phase7_5`` (final verification) adds the verification cases and tools.
``--profile phase8_3`` (evidence eligibility) adds the manipulation cases, their document
builder and the evaluation tool.
``--profile phase8_4`` (evidence interpretation) adds the interpretation cases, their evaluation
tool and the interpretation tests.
``--profile phase8_5`` (extraction accuracy) adds all extraction configurations, extraction_v2,
its two evaluation tools and the tests of the corrected reading.
``--profile phase8_6`` (experience calculation) adds experience_v1, its tools and its tests.

Usage::

    .\\.venv\\Scripts\\python.exe evaluation\\tools\\freeze.py record phase2.1 --config 1.1.0
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\freeze.py verify phase2.1
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\freeze.py record phase3 --profile phase3
    .\\.venv\\Scripts\\python.exe evaluation\\tools\\freeze.py verify phase3
"""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FREEZE_DIR = ROOT / "evaluation" / "benchmarks" / "freeze"
TOOLS = (
    "evaluation/tools/generate_parsing_dataset.py",
    "evaluation/tools/generate_parsing_dataset_v2.py",
    "evaluation/tools/personas_v2.py",
    "evaluation/tools/run_parsing_benchmark.py",
    "evaluation/tools/run_parsing_benchmark_v2.py",
    "evaluation/tools/phase2_worker.py",
)
PACKAGES = (
    "pdfplumber",
    "pdfminer.six",
    "pypdfium2",
    "python-docx",
    "lxml",
    "pytesseract",
    "Pillow",
    "rapidfuzz",
    "pypdf",
    "reportlab",
    "pydantic",
)

PHASE3_TOOLS = (
    "evaluation/tools/generate_extraction_dataset.py",
    "evaluation/tools/extraction_specs.py",
    "evaluation/tools/run_extraction_benchmark.py",
    "evaluation/tools/freeze.py",
    "evaluation/baselines/extraction_baselines.py",
)
PHASE4_TOOLS = (
    "evaluation/tools/generate_matching_dataset.py",
    "evaluation/tools/matching_specs.py",
    "evaluation/tools/run_matching_benchmark.py",
)
PHASE6_TOOLS = (
    "evaluation/tools/generate_compatibility_dataset.py",
    "evaluation/tools/run_compatibility_benchmark.py",
)
PHASE6_DATASET = "evaluation/datasets/compatibility_v1"
PHASE6_1_TOOLS = (
    *PHASE6_TOOLS,
    "evaluation/tools/generate_compatibility_diagnostic.py",
    "evaluation/tools/run_compatibility_diagnostic.py",
)
PHASE6_1_DATASET = "evaluation/datasets/compatibility_v2"
PHASE7_2_TOOLS = (
    *PHASE6_1_TOOLS,
    "evaluation/tools/measure_compatibility_performance.py",
    "evaluation/tools/run_compatibility_scoring.py",
)
PHASE7_3_TOOLS = (
    *PHASE7_2_TOOLS,
    "evaluation/semantic/compare_nli.py",
    "evaluation/semantic/integration.py",
    "evaluation/tools/run_confirmation_challenge.py",
    "evaluation/tools/run_job_match_scoring.py",
    "evaluation/tools/run_reliability_benchmark.py",
)
PHASE7_3_DATASETS = (
    PHASE6_DATASET,
    PHASE6_1_DATASET,
    "evaluation/datasets/confirmation_challenge_v1",
    "evaluation/datasets/matching_v1",
    "evaluation/datasets/nli_v1",
    "evaluation/datasets/reliability_v1",
)
PHASE7_4_TOOLS = (*PHASE7_3_TOOLS, "evaluation/tools/measure_scoring_api.py")
PHASE7_5_TOOLS = (
    *PHASE7_4_TOOLS,
    "evaluation/tools/measure_scoring_performance.py",
    "evaluation/tools/run_scoring_verification.py",
    "evaluation/tools/scoring_verification_cases.py",
)
PHASE8_3_TOOLS = (
    *PHASE7_5_TOOLS,
    "evaluation/tools/manipulation_cases.py",
    "evaluation/tools/run_manipulation_evaluation.py",
    "tests/eligibility/documents.py",
)
PHASE8_4_TOOLS = (
    *PHASE8_3_TOOLS,
    "evaluation/tools/interpretation_cases.py",
    "evaluation/tools/run_interpretation_evaluation.py",
    "tests/interpretation/conftest.py",
    "tests/interpretation/test_interpretation.py",
    "tests/interpretation/test_api.py",
)
PHASE8_5_TOOLS = (
    *PHASE8_4_TOOLS,
    "evaluation/tools/run_extraction_v2.py",
    "evaluation/tools/run_extraction_end_to_end.py",
    "tests/extraction/test_statements.py",
    "tests/extraction/test_cv_corrections.py",
)
PHASE8_5_DATASETS = ("evaluation/datasets/extraction_v1", "evaluation/datasets/extraction_v2")
PHASE8_6_TOOLS = (
    *PHASE8_5_TOOLS,
    "evaluation/tools/run_experience_evaluation.py",
    "evaluation/tools/run_extraction_fairness.py",
    "evaluation/tools/run_step86_benchmarks.py",
    "tests/experience/test_experience.py",
    "tests/versions.py",
)
PHASE8_6_DATASETS = (*PHASE8_5_DATASETS, "evaluation/datasets/experience_v1")
PHASE3_PACKAGES = ("spacy", "en_core_web_sm")
EXTRACTION_CONFIG = "1.0.0"
MATCHING_CONFIG = "1.0.0"
TAXONOMY_VERSIONS = {
    "phase3": "1.0.0",
    "phase4": "1.1.0",
    "phase6": "1.1.0",
    "phase6_1": "1.1.0",
    "phase7_2": "1.1.0",
    "phase7_3": "1.1.0",
    "phase7_4": "1.1.0",
    "phase7_5": "1.1.0",
    "phase8_3": "1.1.0",
    "phase8_4": "1.1.0",
    "phase8_5": "1.1.0",
    "phase8_6": "1.1.0",
}


def _packages(profile: str) -> tuple[str, ...]:
    return PACKAGES + (PHASE3_PACKAGES if profile in TAXONOMY_VERSIONS else ())


def _version(package: str) -> str | None:
    try:
        return metadata.version(package)
    except metadata.PackageNotFoundError:
        return None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot(config_version: str, profile: str = "parsing") -> dict[str, str]:
    files = sorted((ROOT / "src" / "ats_engine").rglob("*.py"))
    files.append(ROOT / "config" / "parsing" / f"v{config_version}.yaml")
    files += [ROOT / t for t in TOOLS]
    if profile in TAXONOMY_VERSIONS:
        files.append(ROOT / "config" / "extraction" / f"v{EXTRACTION_CONFIG}.yaml")
        files += sorted(
            p
            for p in (ROOT / "data" / "taxonomy" / "curated" / TAXONOMY_VERSIONS[profile]).rglob(
                "*"
            )
            if p.is_file()
        )
        files += [ROOT / t for t in PHASE3_TOOLS]
    if profile == "phase4":
        files.append(ROOT / "config" / "matching" / f"v{MATCHING_CONFIG}.yaml")
        files += [ROOT / t for t in PHASE4_TOOLS]
    if profile == "phase6":
        files += [ROOT / "config" / "compatibility" / "v1.0.0.yaml"]
        files += [ROOT / t for t in PHASE6_TOOLS]
        files += (p for p in (ROOT / PHASE6_DATASET).rglob("*") if p.is_file())
    if profile == "phase6_1":
        files += [ROOT / "config" / "compatibility" / f"v{v}.yaml" for v in ("1.0.0", "1.1.0")]
        files += [ROOT / t for t in PHASE6_1_TOOLS]
        files += (p for p in (ROOT / PHASE6_1_DATASET).rglob("*") if p.is_file())
    if profile == "phase7_2":
        for folder in ("compatibility", "scoring"):
            files += sorted((ROOT / "config" / folder).glob("v*.yaml"))
        files += [ROOT / t for t in PHASE7_2_TOOLS]
        for dataset in (PHASE6_DATASET, PHASE6_1_DATASET):
            files += sorted(p for p in (ROOT / dataset).rglob("*") if p.is_file())
    if profile in {
        "phase7_3",
        "phase7_4",
        "phase7_5",
        "phase8_3",
        "phase8_4",
        "phase8_5",
        "phase8_6",
    }:
        folders = ("compatibility", "matching", "scoring")
        if profile in {"phase7_4", "phase7_5", "phase8_3", "phase8_4", "phase8_5", "phase8_6"}:
            folders += ("semantic",)
            tools = {
                "phase7_5": PHASE7_5_TOOLS,
                "phase8_3": PHASE8_3_TOOLS,
                "phase8_4": PHASE8_4_TOOLS,
                "phase8_5": PHASE8_5_TOOLS,
                "phase8_6": PHASE8_6_TOOLS,
            }
            files += [ROOT / t for t in tools.get(profile, PHASE7_4_TOOLS)]
            files += sorted(p for p in (ROOT / "examples" / "scoring").rglob("*") if p.is_file())
        else:
            files += [ROOT / t for t in PHASE7_3_TOOLS]
        datasets = PHASE7_3_DATASETS
        if profile in {"phase8_5", "phase8_6"}:
            folders += ("extraction",)
            datasets += PHASE8_5_DATASETS if profile == "phase8_5" else PHASE8_6_DATASETS
        for folder in folders:
            files += sorted((ROOT / "config" / folder).glob("v*.yaml"))
        for dataset in datasets:
            files += sorted(p for p in (ROOT / dataset).rglob("*") if p.is_file())
    return {p.relative_to(ROOT).as_posix(): _sha(p) for p in files}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("record", "verify"))
    ap.add_argument("name")
    ap.add_argument("--config", default="1.1.0")
    ap.add_argument(
        "--profile",
        choices=(
            "parsing",
            "phase3",
            "phase4",
            "phase6",
            "phase6_1",
            "phase7_2",
            "phase7_3",
            "phase7_4",
            "phase7_5",
            "phase8_3",
            "phase8_4",
            "phase8_5",
            "phase8_6",
        ),
        default="parsing",
    )
    args = ap.parse_args()
    path = FREEZE_DIR / f"{args.name}.json"
    if args.action == "record":
        if path.exists():
            sys.exit(f"{path} exists; a freeze record is never overwritten")
        FREEZE_DIR.mkdir(parents=True, exist_ok=True)
        record = {
            "name": args.name,
            "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "parsing_config_version": args.config,
            "profile": args.profile,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "packages": {p: _version(p) for p in _packages(args.profile)},
            "files": snapshot(args.config, args.profile),
        }
        path.write_text(json.dumps(record, indent=1), encoding="utf-8")
        print(f"recorded {len(record['files'])} files -> {path}")
        return
    record = json.loads(path.read_text(encoding="utf-8"))
    profile = record.get("profile", "parsing")
    now = snapshot(record["parsing_config_version"], profile)
    changed = sorted(
        k for k in set(now) | set(record["files"]) if now.get(k) != record["files"].get(k)
    )
    names = _packages(profile)
    packages = {p: _version(p) for p in names}
    pkg_changed = sorted(p for p in names if packages[p] != record["packages"].get(p))
    if changed or pkg_changed:
        print(json.dumps({"changed_files": changed, "changed_packages": pkg_changed}, indent=1))
        sys.exit(1)
    print(f"frozen state verified: {len(now)} files and {len(names)} packages unchanged")


if __name__ == "__main__":
    main()
