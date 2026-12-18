"""Guaranteed-cleanup temporary storage for documents being processed."""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
from collections.abc import Iterator
from pathlib import Path

from ats_engine.core.logging import get_logger

logger = get_logger(__name__)


@contextlib.contextmanager
def secure_temp_file(
    content: bytes, *, suffix: str = "", directory: Path | None = None
) -> Iterator[Path]:
    """Write ``content`` to a private temp file and delete it on exit, even on error.

    The file lives in a fresh ``0o700`` directory (on POSIX) with a random name; the
    original filename is never used, so it cannot influence the path.
    """
    if suffix and (not suffix.startswith(".") or os.sep in suffix or "/" in suffix):
        raise ValueError("suffix must be a plain extension such as '.pdf'")
    workdir = Path(tempfile.mkdtemp(prefix="ats-", dir=directory))
    try:
        path = workdir / f"document{suffix}"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
        yield path
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        if workdir.exists():  # pragma: no cover - only on locked files (Windows)
            logger.warning(
                "temporary directory could not be removed", extra={"event": "temp_cleanup_failed"}
            )
