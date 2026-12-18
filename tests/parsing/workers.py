"""Top-level functions executed inside spawned workers by the isolation tests."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from ats_engine.core.errors import PasswordProtectedError


def echo(value: str) -> str:
    return value.upper()


def raise_engine_error() -> None:
    raise PasswordProtectedError()


def raise_unexpected(secret_path: str) -> None:
    raise RuntimeError(f"stack detail with {secret_path}")


def sleep_with_grandchild(pid_file: str) -> None:
    """Start a long-lived grandchild, record its pid, then hang."""
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
    )
    Path(pid_file).write_text(str(child.pid), encoding="utf-8")
    time.sleep(120)


def hard_exit() -> None:
    import os

    os._exit(3)  # simulates a native crash: no result is sent
