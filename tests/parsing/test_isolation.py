"""Worker isolation: timeouts must kill the worker *and* its descendants."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from ats_engine.core.errors import ParsingFailedError, ParsingTimeoutError, PasswordProtectedError
from ats_engine.parsing.isolation import run_isolated
from tests.parsing import workers


def _alive(pid: int) -> bool:
    if os.name == "nt":
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        return str(pid) in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_result_is_returned() -> None:
    assert run_isolated(workers.echo, ("ok",), timeout=60) == "OK"


def test_engine_errors_cross_the_boundary_with_their_code() -> None:
    with pytest.raises(PasswordProtectedError):
        run_isolated(workers.raise_engine_error, (), timeout=60)


def test_unexpected_errors_are_sanitised() -> None:
    with pytest.raises(ParsingFailedError) as info:
        run_isolated(workers.raise_unexpected, ("C:/private/cv.pdf",), timeout=60)
    assert "private" not in str(info.value)
    assert "stack" not in str(info.value)


def test_crashed_worker_is_reported() -> None:
    with pytest.raises(ParsingFailedError):
        run_isolated(workers.hard_exit, (), timeout=60)


def test_timeout_kills_worker_and_grandchild(tmp_path: Path) -> None:
    pid_file = tmp_path / "grandchild.pid"
    start = time.monotonic()
    with pytest.raises(ParsingTimeoutError):
        run_isolated(workers.sleep_with_grandchild, (str(pid_file),), timeout=8)
    assert time.monotonic() - start < 40
    assert pid_file.exists(), "worker did not start its grandchild in time"
    grandchild = int(pid_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 10
    while _alive(grandchild) and time.monotonic() < deadline:
        time.sleep(0.2)
    assert not _alive(grandchild), "grandchild process survived the timeout"
