"""Architecture guards: layering and 'no heavy imports at startup'."""

from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

from ats_engine import interfaces

SRC = Path(__file__).resolve().parents[2] / "src" / "ats_engine"
HEAVY_MODULES = (
    "torch",
    "sentence_transformers",
    "spacy",
    "sklearn",
    "pdfplumber",
    "docx",
    "pytesseract",
)


def _imports(package_dir: Path) -> set[str]:
    found: set[str] = set()
    for file in package_dir.rglob("*.py"):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module)
    return found


@pytest.mark.parametrize("layer", ["domain", "interfaces", "scoring", "evaluation", "security"])
def test_inner_layers_do_not_depend_on_api_or_web_framework(layer: str) -> None:
    imports = _imports(SRC / layer)
    forbidden = [
        m for m in imports if m.startswith(("ats_engine.api", "fastapi", "starlette", "uvicorn"))
    ]
    assert forbidden == []


def test_domain_is_pure() -> None:
    imports = _imports(SRC / "domain")
    internal = {m for m in imports if m.startswith("ats_engine.")}
    assert all(m.startswith("ats_engine.domain") for m in internal), internal


def test_app_import_does_not_load_ml_stack() -> None:
    code = (
        "import sys, ats_engine.api.app as a;"
        f"heavy={HEAVY_MODULES!r};"
        "print(','.join(m for m in heavy if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""


@pytest.mark.parametrize("name", interfaces.__all__)
def test_interfaces_are_abstract(name: str) -> None:
    obj = getattr(interfaces, name)
    if name in {"VerificationResult"}:
        return  # data carriers, not ports
    with pytest.raises(TypeError):
        obj()
