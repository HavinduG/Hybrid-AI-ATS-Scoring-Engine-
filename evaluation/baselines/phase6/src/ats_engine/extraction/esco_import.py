"""Reproducible import of the ESCO skills classification into the taxonomy format.

ESCO (European Skills, Competences, Qualifications and Occupations) is published by the
European Commission. It is NOT bundled with this project and nothing is downloaded
automatically: download the CSV export yourself from the official ESCO portal
(https://esco.ec.europa.eu/en/use-esco/download; the portal asks you to accept its
privacy statement and sends the link by e-mail), then run::

    python -m ats_engine.extraction.esco_import --skills-csv path/to/skills_en.csv \\
        --esco-version 1.2.0 --out data/taxonomy/esco/1.2.0

and enable it with ``ATS_TAXONOMY_EXTRA_SOURCES='["esco/1.2.0"]'``. The import is
deterministic (sorted output, a checksum of the input in the manifest); run facts that
vary (date, duration, memory) go to ``import_report.json`` instead.

Optional inputs: ``--relations-csv`` (skillSkillRelations) becomes ``related_ids`` and
``--occupations-csv`` is counted only. Label collisions inside ESCO are written to
``collisions.json``; at load time the first record by id keeps a colliding label.

Safety rules applied to imported labels (ESCO labels are broad and include ordinary
words): every record is ``fuzzy_allowed=False``; single-word labels are marked
ambiguous (they need technical context to match); labels longer than eight words are
dropped; curated aliases always win over imported ones at load time.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
import tracemalloc
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import yaml

from ats_engine.domain.cv import SkillCategory
from ats_engine.extraction.taxonomy import AliasKind, SkillAlias, SkillRecord

REQUIRED_COLUMNS: Final = {"conceptUri", "preferredLabel"}
USED_COLUMNS: Final = {"conceptUri", "preferredLabel", "altLabels", "skillType", "status"}
SOURCE_URL: Final = "https://esco.ec.europa.eu/en/use-esco/download"
MAX_LABEL_WORDS: Final = 8
_CATEGORY_BY_TYPE: Final = {"knowledge": SkillCategory.DOMAIN}


def _labels(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in raw.replace("\r", "\n").split("\n") if part.strip()]


def _alias(text: str, kind: AliasKind) -> SkillAlias:
    return SkillAlias(text=text, kind=kind, ambiguous=len(text.split()) == 1)


def convert(rows: list[dict[str, str]], esco_version: str) -> list[SkillRecord]:
    records: dict[str, SkillRecord] = {}
    for row in rows:
        uri = (row.get("conceptUri") or "").strip()
        name = (row.get("preferredLabel") or "").strip()
        if not uri or not name or len(name.split()) > MAX_LABEL_WORDS:
            continue
        if (row.get("status") or "released").strip().lower() not in {"released", ""}:
            continue
        skill_id = _skill_id(uri)
        aliases = [_alias(name, AliasKind.CANONICAL)]
        seen = {name.casefold()}
        for label in _labels(row.get("altLabels")):
            if label.casefold() in seen or len(label.split()) > MAX_LABEL_WORDS:
                continue
            seen.add(label.casefold())
            aliases.append(_alias(label, AliasKind.ALIAS))
        records[skill_id] = SkillRecord(
            skill_id=skill_id,
            canonical_name=name,
            aliases=aliases,
            category=_CATEGORY_BY_TYPE.get(
                (row.get("skillType") or "").strip().lower(), SkillCategory.UNKNOWN
            ),
            subcategory=(row.get("skillType") or "").strip() or None,
            description=None,  # descriptions are not needed for matching
            source="esco",
            source_version=esco_version,
            fuzzy_allowed=False,
        )
    return [records[k] for k in sorted(records)]


def _read(path: Path, required: set[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"ESCO CSV is missing columns: {sorted(missing)}")
        return list(reader)


def _skill_id(uri: str) -> str:
    return "esco:" + uri.strip().rstrip("/").rsplit("/", 1)[-1]


def relate(records: list[SkillRecord], rows: list[dict[str, str]]) -> list[SkillRecord]:
    """Add skill-to-skill links between imported records (related, never equivalent)."""
    known = {r.skill_id for r in records}
    links: dict[str, set[str]] = {}
    for row in rows:
        a, b = _skill_id(row["originalSkillUri"]), _skill_id(row["relatedSkillUri"])
        if a in known and b in known and a != b:
            links.setdefault(a, set()).add(b)
    return [
        r.model_copy(update={"related_ids": sorted(links.get(r.skill_id, ()))}) for r in records
    ]


def collisions(records: list[SkillRecord]) -> dict[str, list[str]]:
    """Labels owned by more than one record."""
    owners: dict[str, set[str]] = {}
    for r in records:
        for a in r.aliases:
            owners.setdefault(a.text.casefold(), set()).add(r.skill_id)
    return {label: sorted(ids) for label, ids in sorted(owners.items()) if len(ids) > 1}


def run(
    skills_csv: Path,
    esco_version: str,
    out_dir: Path,
    relations_csv: Path | None = None,
    occupations_csv: Path | None = None,
) -> Path:
    started = time.perf_counter()
    tracemalloc.start()
    rows = _read(skills_csv, REQUIRED_COLUMNS)
    records = convert(rows, esco_version)
    if relations_csv is not None:
        needed = {"originalSkillUri", "relatedSkillUri"}
        records = relate(records, _read(relations_csv, needed))
    occupations = len(_read(occupations_csv, REQUIRED_COLUMNS)) if occupations_csv else None
    clashes = collisions(records)
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {"skills": [r.model_dump(mode="json") for r in records]}
    (out_dir / "skills.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8"
    )
    (out_dir / "collisions.json").write_text(
        json.dumps(clashes, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8"
    )
    inputs = [p for p in (skills_csv, relations_csv, occupations_csv) if p is not None]
    manifest = {
        "taxonomy_id": "esco",
        "taxonomy_version": esco_version,
        "source": "esco",
        "source_version": esco_version,
        "source_url": SOURCE_URL,
        "licence": "Reuse under Commission Decision 2011/833/EU: free of charge, with "
        "acknowledgement, and modified versions must be marked as modified.",
        "attribution": "This service uses the ESCO classification of the European Commission.",
        "modified": True,  # labels filtered, descriptions and other fields excluded
        "imported_from": skills_csv.name,
        "input_sha256": hashlib.sha256(skills_csv.read_bytes()).hexdigest(),
        "inputs": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
        "record_count": len(records),
        "alias_count": sum(len(r.aliases) - 1 for r in records),
        "relationship_count": sum(len(r.related_ids) for r in records),
        "occupation_count": occupations,  # counted, not imported
        "collision_count": len(clashes),
        "excluded_row_count": len(rows) - len(records),
        "excluded_fields": sorted(set(rows[0]) - USED_COLUMNS) if rows else [],
        "files": ["skills.json"],
    }
    (out_dir / "manifest.yaml").write_text(
        yaml.safe_dump(manifest, sort_keys=False, allow_unicode=True), encoding="utf-8"
    )
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    report = {
        "imported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "duration_seconds": round(time.perf_counter() - started, 3),
        "peak_python_memory_mb": round(peak / 1_048_576, 1),
    }
    (out_dir / "import_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return out_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--skills-csv", type=Path, required=True)
    parser.add_argument("--relations-csv", type=Path)
    parser.add_argument("--occupations-csv", type=Path)
    parser.add_argument("--esco-version", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    out = run(
        args.skills_csv, args.esco_version, args.out, args.relations_csv, args.occupations_csv
    )
    count = yaml.safe_load((out / "manifest.yaml").read_text(encoding="utf-8"))["record_count"]
    sys.stdout.write(f"Imported {count} ESCO skills into {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
