"""The model installer must notice missing or altered files (no model or network needed)."""

from __future__ import annotations

import hashlib
import os
import runpy
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "embedding_model.py"


def test_bad_files_reports_altered_and_missing_files(tmp_path: Path) -> None:
    bad_files = runpy.run_path(str(SCRIPT))["bad_files"]
    files = {
        # `git hash-object` of "hello\n": the Hub's format for small files.
        "small.json": {"hash": "ce013625030ba8dba906f756967f9e9ca394464a"},
        "weights": {"hash": hashlib.sha256(b"weights").hexdigest()},
    }
    (tmp_path / "small.json").write_bytes(b"hello\n")
    assert bad_files(tmp_path, files) == ["weights"]
    (tmp_path / "weights").write_bytes(b"weights")
    assert bad_files(tmp_path, files) == []
    (tmp_path / "small.json").write_bytes(b"hellO\n")
    assert bad_files(tmp_path, files) == ["small.json"]


def run(cache: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "ATS_MODEL_CACHE_DIR": str(cache)},
    )


@pytest.mark.parametrize(
    ("args", "name"),
    [
        ([], "all-MiniLM-L6-v2"),
        (["--model", "all-mpnet-base-v2"], "all-mpnet-base-v2"),
        (["--model", "ms-marco-MiniLM-L6-v2"], "ms-marco-MiniLM-L6-v2"),
        (["--model", "nli-deberta-v3-small"], "nli-deberta-v3-small"),
    ],
)
def test_check_of_a_missing_model_fails_and_names_the_command(
    tmp_path: Path, args: list[str], name: str
) -> None:
    done = run(tmp_path, "check", *args)
    assert done.returncode == 1
    assert f"install --model {name}" in done.stdout
    assert list(tmp_path.iterdir()) == []


def test_unknown_model_is_refused_and_list_shows_all(tmp_path: Path) -> None:
    assert run(tmp_path, "install", "--model", "other").returncode == 2
    listed = run(tmp_path, "list").stdout
    assert listed.count("missing or damaged") == 4
