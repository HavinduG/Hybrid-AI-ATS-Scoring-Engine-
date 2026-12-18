from __future__ import annotations

from pathlib import Path

import pytest

from ats_engine.security.temp_files import secure_temp_file


def test_file_written_and_removed(tmp_path: Path) -> None:
    with secure_temp_file(b"data", suffix=".pdf", directory=tmp_path) as path:
        assert path.read_bytes() == b"data"
        assert path.name == "document.pdf"
        workdir = path.parent
    assert not workdir.exists()
    assert list(tmp_path.iterdir()) == []


def test_removed_even_on_error(tmp_path: Path) -> None:
    captured: list[Path] = []
    with pytest.raises(RuntimeError), secure_temp_file(b"x", directory=tmp_path) as path:
        captured.append(path)
        raise RuntimeError("parser crashed")
    assert not captured[0].exists()
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("suffix", ["pdf", "../x.pdf", ".a/b"])
def test_unsafe_suffix_rejected(tmp_path: Path, suffix: str) -> None:
    with (
        pytest.raises(ValueError, match="suffix"),
        secure_temp_file(b"x", suffix=suffix, directory=tmp_path),
    ):
        pass
