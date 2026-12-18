"""Taxonomy loading, validation and the ESCO import (synthetic CSV, no download)."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest
import yaml

from ats_engine.core.errors import ConfigurationError
from ats_engine.extraction import esco_import
from ats_engine.extraction.taxonomy import Taxonomy, load_taxonomy, parse_psv
from tests.extraction.conftest import PROJECT_ROOT


def test_curated_taxonomy_loads(taxonomy: Taxonomy) -> None:
    assert taxonomy.version == "1.0.0"
    assert taxonomy.sources == ["curated@1.0.0"]
    assert len(taxonomy.records) > 200
    py = taxonomy.get("skill:python")
    assert py is not None and "Python3" in {a.text for a in py.aliases}


def test_alias_collision_is_rejected() -> None:
    text = "a | Alpha | technical/x | Shared | | | |\nb | Beta | technical/x | Shared | | | |\n"
    with pytest.raises(ConfigurationError, match="two skills"):
        Taxonomy(parse_psv(text, "t", "1"), "1", ["t@1"])


def test_unknown_flag_is_rejected() -> None:
    with pytest.raises(ConfigurationError):
        parse_psv("a | Alpha | technical/x | | weird | | |\n", "t", "1")


def test_missing_version_fails_fast() -> None:
    with pytest.raises(ConfigurationError):
        load_taxonomy(PROJECT_ROOT / "data" / "taxonomy", "9.9.9")


def _write_csv(path: Path, rows: list[dict[str, str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["conceptUri", "preferredLabel", "altLabels", "skillType", "status"]
        )
        writer.writeheader()
        writer.writerows(rows)


def test_esco_import_and_load(tmp_path: Path) -> None:
    src = tmp_path / "skills_en.csv"
    _write_csv(
        src,
        [
            {"conceptUri": "http://data.europa.eu/esco/skill/aaa-1", "preferredLabel": "manage warehouse inventory",
             "altLabels": "warehouse stock control\nPython", "skillType": "skill/competence", "status": "released"},
            {"conceptUri": "http://data.europa.eu/esco/skill/bbb-2", "preferredLabel": "viticulture",
             "altLabels": "", "skillType": "knowledge", "status": "released"},
        ],
    )  # fmt: skip
    root = tmp_path / "taxonomy"
    (root / "curated").mkdir(parents=True)
    import shutil

    shutil.copytree(
        PROJECT_ROOT / "data" / "taxonomy" / "curated" / "1.0.0", root / "curated" / "1.0.0"
    )
    esco_import.main(
        [
            "--skills-csv",
            str(src),
            "--esco-version",
            "0.0-test",
            "--out",
            str(root / "esco" / "0.0-test"),
        ]
    )
    tax = load_taxonomy(root, "1.0.0", ("esco/0.0-test",))
    assert "esco@0.0-test" in tax.sources
    inv = tax.get("esco:aaa-1")
    assert inv is not None and not inv.fuzzy_allowed
    # A curated alias ("Python") always wins over an imported one.
    assert "Python" not in {a.text for a in inv.aliases}
    pharm = tax.get("esco:bbb-2")
    assert pharm is not None and pharm.aliases[0].ambiguous  # one word: needs context
    # Deterministic output.
    first = (root / "esco" / "0.0-test" / "skills.json").read_bytes()
    esco_import.main(
        [
            "--skills-csv",
            str(src),
            "--esco-version",
            "0.0-test",
            "--out",
            str(root / "esco" / "0.0-test"),
        ]
    )
    assert (root / "esco" / "0.0-test" / "skills.json").read_bytes() == first


def test_esco_import_rejects_wrong_csv(tmp_path: Path) -> None:
    src = tmp_path / "bad.csv"
    src.write_text("a,b\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing columns"):
        esco_import.run(src, "x", tmp_path / "out")


def test_nlp_loader_never_downloads(monkeypatch: pytest.MonkeyPatch) -> None:
    from ats_engine.extraction import nlp

    nlp.load_spacy_model.cache_clear()
    with pytest.raises(ConfigurationError, match="spacy download"):
        nlp.load_spacy_model("xx_model_that_does_not_exist")


def test_esco_import_records_relations_collisions_and_provenance(tmp_path: Path) -> None:
    base = "http://data.europa.eu/esco/skill"
    skills = tmp_path / "skills_en.csv"
    skills.write_text(
        "conceptUri,preferredLabel,altLabels,skillType,status,description\n"
        f"{base}/a,operate zeta lathe,zeta work,skill/competence,released,x\n"
        f"{base}/b,repair zeta lathe,zeta work,skill/competence,released,y\n",
        encoding="utf-8",
    )
    relations = tmp_path / "rel.csv"
    relations.write_text(
        "originalSkillUri,relationType,relatedSkillUri\n"
        f"{base}/a,optional,{base}/b\n{base}/a,optional,{base}/missing\n",
        encoding="utf-8",
    )
    occupations = tmp_path / "occ.csv"
    occupations.write_text("conceptUri,preferredLabel\nu/1,turner\n", encoding="utf-8")
    out = esco_import.run(skills, "9.9.9", tmp_path / "out", relations, occupations)
    manifest = yaml.safe_load((out / "manifest.yaml").read_text(encoding="utf-8"))
    assert manifest["relationship_count"] == 1
    assert manifest["occupation_count"] == 1
    assert manifest["collision_count"] == 1
    assert manifest["excluded_fields"] == ["description"]
    assert "ESCO classification" in manifest["attribution"]
    first = (out / "skills.json").read_bytes()
    assert (
        esco_import.run(skills, "9.9.9", tmp_path / "b", relations) / "skills.json"
    ).read_bytes() == first
