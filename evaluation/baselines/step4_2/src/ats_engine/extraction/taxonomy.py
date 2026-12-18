"""Versioned skills taxonomy: records, loading, validation and a token index.

The taxonomy is data (``data/taxonomy/<source>/<version>/``), independent of the
extraction code. Sources:

* ``curated``: the bundled development taxonomy (``skills.psv``, format in
  docs/TAXONOMY.md);
* ``esco``: an optional import of the official ESCO skills CSV produced by
  ``python -m ats_engine.extraction.esco_import`` (not bundled, never downloaded
  automatically).

True aliases resolve to one skill. Related skills (SQL and PostgreSQL, Docker and
Kubernetes) are separate records linked by ``related_ids``: they are never merged.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Final

import yaml
from pydantic import BaseModel, ConfigDict, Field

from ats_engine.core.errors import ConfigurationError
from ats_engine.domain.cv import SkillCategory
from ats_engine.extraction.text import tokenize

_CATEGORIES: Final = {c.value for c in SkillCategory}


class AliasKind(StrEnum):
    CANONICAL = "canonical"
    ALIAS = "alias"
    DEPRECATED_ALIAS = "deprecated_alias"


class SkillAlias(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str
    kind: AliasKind
    case_sensitive: bool = False
    ambiguous: bool = False  # an ordinary word as well: needs technical context


class SkillRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    skill_id: str
    canonical_name: str
    aliases: list[SkillAlias] = Field(default_factory=list)  # includes the canonical name
    category: SkillCategory
    subcategory: str | None = None
    description: str | None = None
    source: str
    source_version: str
    related_ids: list[str] = Field(default_factory=list)
    parent_ids: list[str] = Field(default_factory=list)
    abstract: bool = False  # hierarchy node only: never matched in text
    fuzzy_allowed: bool = True
    activity_cues: list[str] = Field(default_factory=list)  # soft-skill activity phrases

    @property
    def ambiguous(self) -> bool:
        return any(a.ambiguous for a in self.aliases)


@dataclass(frozen=True, slots=True)
class IndexedAlias:
    skill_id: str
    alias: SkillAlias
    tokens: tuple[str, ...]  # casefolded token texts
    raw_tokens: tuple[str, ...]  # original token texts (for case-sensitive aliases)


class Taxonomy:
    def __init__(self, records: list[SkillRecord], version: str, sources: list[str]) -> None:
        self.version = version
        self.sources = sources
        self.records: dict[str, SkillRecord] = {}
        for record in records:
            if record.skill_id in self.records:
                raise ConfigurationError(f"Duplicate skill id in taxonomy: {record.skill_id}")
            self.records[record.skill_id] = record
        self._validate_links()
        self.index: dict[str, list[IndexedAlias]] = {}
        self.cues: dict[str, list[IndexedAlias]] = {}
        self._build_index()

    # ------------------------------------------------------------------ building
    def _validate_links(self) -> None:
        for record in self.records.values():
            for ref in (*record.related_ids, *record.parent_ids):
                if ref not in self.records:
                    raise ConfigurationError(
                        f"Skill {record.skill_id} references unknown skill {ref}."
                    )

    def _build_index(self) -> None:
        owners: dict[tuple[str, ...], str] = {}
        for record in self.records.values():
            if record.abstract:
                continue
            for alias in record.aliases:
                toks = tokenize(alias.text)
                key = tuple(t.lower for t in toks)
                if not key:
                    continue
                owner = owners.get(key)
                if owner is not None and owner != record.skill_id and not alias.case_sensitive:
                    raise ConfigurationError(
                        f"Alias {alias.text!r} maps to two skills: {owner}, {record.skill_id}."
                    )
                owners.setdefault(key, record.skill_id)
                entry = IndexedAlias(record.skill_id, alias, key, tuple(t.text for t in toks))
                self.index.setdefault(key[0], []).append(entry)
            for cue in record.activity_cues:
                toks = tokenize(cue)
                key = tuple(t.lower for t in toks)
                entry = IndexedAlias(
                    record.skill_id,
                    SkillAlias(text=cue, kind=AliasKind.ALIAS),
                    key,
                    tuple(t.text for t in toks),
                )
                self.cues.setdefault(key[0], []).append(entry)
        for bucket in (*self.index.values(), *self.cues.values()):
            bucket.sort(key=lambda e: (-len(e.tokens), e.skill_id, e.alias.text))

    def get(self, skill_id: str) -> SkillRecord | None:
        return self.records.get(skill_id)

    def find_by_name(self, name: str) -> SkillRecord | None:
        key = tuple(t.lower for t in tokenize(name))
        for entry in self.index.get(key[0] if key else "", []):
            if entry.tokens == key:
                return self.records[entry.skill_id]
        return None

    def matchable_aliases(self) -> list[IndexedAlias]:
        return [e for bucket in self.index.values() for e in bucket]


# ----------------------------------------------------------------------------- loading


def _parse_alias(raw: str) -> SkillAlias:
    cs = amb = dep = False
    text = raw.strip()
    while text and text[0] in "^?~":
        cs |= text[0] == "^"
        amb |= text[0] == "?"
        dep |= text[0] == "~"
        text = text[1:]
    kind = AliasKind.DEPRECATED_ALIAS if dep else AliasKind.ALIAS
    return SkillAlias(text=text, kind=kind, case_sensitive=cs, ambiguous=amb)


def parse_psv(text: str, source: str, source_version: str) -> list[SkillRecord]:
    """Parse the curated pipe-separated format (see docs/TAXONOMY.md)."""
    records: list[SkillRecord] = []
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        cues: list[str] = []
        if "=>" in line:
            line, cue_text = line.split("=>", 1)
            cues = [c.strip() for c in cue_text.split(";") if c.strip()]
        cols = [c.strip() for c in line.split("|")]
        if len(cols) < 7:
            raise ConfigurationError(f"Taxonomy line {number}: expected at least 7 columns.")
        slug, name, catsub, aliases_raw, flags_raw, parents, related = cols[:7]
        description = cols[7] if len(cols) > 7 and cols[7] else None
        category, _, sub = catsub.partition("/")
        if category not in _CATEGORIES:
            raise ConfigurationError(f"Taxonomy line {number}: unknown category {category!r}.")
        flags = set(flags_raw.split())
        unknown = flags - {"cs", "amb", "abstract", "nofuzzy"}
        if unknown:
            raise ConfigurationError(f"Taxonomy line {number}: unknown flags {sorted(unknown)}.")
        aliases = [
            SkillAlias(
                text=name,
                kind=AliasKind.CANONICAL,
                case_sensitive="cs" in flags,
                ambiguous="amb" in flags,
            )
        ]
        seen = {name.casefold()}
        for raw_alias in aliases_raw.split(";"):
            if not raw_alias.strip():
                continue
            alias = _parse_alias(raw_alias)
            if alias.text.casefold() in seen and not alias.case_sensitive:
                continue
            seen.add(alias.text.casefold())
            aliases.append(alias)
        records.append(
            SkillRecord(
                skill_id=f"skill:{slug}",
                canonical_name=name,
                aliases=aliases,
                category=SkillCategory(category),
                subcategory=sub or None,
                description=description,
                source=source,
                source_version=source_version,
                related_ids=[f"skill:{s}" for s in related.split(";") if s.strip()],
                parent_ids=[f"skill:{s}" for s in parents.split(";") if s.strip()],
                abstract="abstract" in flags,
                fuzzy_allowed="nofuzzy" not in flags and "amb" not in flags,
                activity_cues=cues,
            )
        )
    return records


def _load_source(directory: Path) -> tuple[list[SkillRecord], str, str]:
    manifest_path = directory / "manifest.yaml"
    if not manifest_path.is_file():
        raise ConfigurationError(f"Taxonomy manifest not found in {directory.name}.")
    manifest = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    source = str(manifest["source"])
    version = str(manifest["source_version"])
    records: list[SkillRecord] = []
    for name in manifest.get("files", []):
        path = directory / str(name)
        if path.suffix == ".psv":
            records += parse_psv(path.read_text(encoding="utf-8"), source, version)
        elif path.suffix == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            records += [SkillRecord.model_validate(r) for r in data["skills"]]
        else:
            raise ConfigurationError(f"Unsupported taxonomy file type: {path.suffix}.")
    return records, source, version


def load_taxonomy(
    taxonomy_dir: Path, version: str, extra_sources: tuple[str, ...] = ()
) -> Taxonomy:
    """Load the curated taxonomy ``version`` plus optional imported sources.

    ``extra_sources`` are directories relative to ``taxonomy_dir`` such as
    ``esco/1.2.0``. Imported records never override curated ones: a curated alias wins
    and a conflicting imported alias is dropped.
    """
    records, source, src_version = _load_source(taxonomy_dir / "curated" / version)
    sources = [f"{source}@{src_version}"]
    curated_keys = {tuple(t.lower for t in tokenize(a.text)) for r in records for a in r.aliases}
    for extra in extra_sources:
        extra_records, extra_source, extra_version = _load_source(taxonomy_dir / extra)
        sources.append(f"{extra_source}@{extra_version}")
        known = {r.skill_id for r in records}
        for rec in extra_records:
            if rec.skill_id in known:
                continue
            kept = [
                a
                for a in rec.aliases
                if tuple(t.lower for t in tokenize(a.text)) not in curated_keys
            ]
            if not kept:
                continue
            curated_keys |= {tuple(t.lower for t in tokenize(a.text)) for a in kept}
            records.append(rec.model_copy(update={"aliases": kept}))
            known.add(rec.skill_id)
        # Links are filtered once every kept record of the source is known.
        records = [
            r.model_copy(
                update={
                    "related_ids": [x for x in r.related_ids if x in known],
                    "parent_ids": [x for x in r.parent_ids if x in known],
                }
            )
            for r in records
        ]
    full_version = "+".join([version, *[s.replace("/", "-") for s in extra_sources]])
    return Taxonomy(records, full_version, sources)


@lru_cache(maxsize=4)
def cached_taxonomy(
    taxonomy_dir: str, version: str, extra_sources: tuple[str, ...] = ()
) -> Taxonomy:
    return load_taxonomy(Path(taxonomy_dir), version, extra_sources)
