"""Run untrusted-document work in a separate, killable worker process.

* ``spawn`` start method on every OS (no inherited state, same behaviour everywhere).
* The parent waits at most ``timeout`` seconds for a result. On timeout the worker
  **and its descendants** (e.g. a Tesseract subprocess) are killed:
  - Windows: ``taskkill /T /F /PID <pid>`` (kills the process tree);
  - POSIX: the worker calls ``setsid()`` so the parent can ``killpg`` its whole group.
* POSIX only: an address-space limit (``RLIMIT_AS``) and a CPU-time limit
  (``RLIMIT_CPU``) are applied inside the worker. Windows has no equivalent without Job
  Objects, so there memory is **not** limited (documented limitation); the wall-clock
  timeout still applies.
* Only picklable data crosses the boundary. Errors come back as (code, safe message)
  and never as tracebacks.
"""

from __future__ import annotations

import contextlib
import math
import multiprocessing
import os
import signal
import subprocess
import sys
from collections.abc import Callable
from typing import Any, Final

from ats_engine.core import errors as err
from ats_engine.core.logging import get_logger, silence_document_libraries

logger = get_logger(__name__)

_JOIN_GRACE_SECONDS: Final = 5.0

_ERROR_TYPES: Final[dict[str, type[err.ATSEngineError]]] = {
    cls.code.value: cls
    for cls in (
        err.InvalidInputError,
        err.EmptyDocumentError,
        err.UnsupportedFileTypeError,
        err.FileTooLargeError,
        err.FileContentMismatchError,
        err.MalformedDocumentError,
        err.ResourceLimitExceededError,
        err.ParsingFailedError,
        err.PasswordProtectedError,
        err.PageLimitExceededError,
        err.ParsingTimeoutError,
        err.OCRRequiredError,
        err.OCRUnavailableError,
        err.InsufficientExtractionError,
        err.ConfigurationError,
        err.DependencyUnavailableError,
    )
}


def _apply_posix_limits(memory_limit_mb: int, cpu_seconds: int) -> None:  # pragma: no cover
    """New process group (so the whole tree can be killed) plus address-space/CPU caps."""
    if sys.platform == "win32":
        return
    import resource

    os.setsid()
    if memory_limit_mb > 0:
        limit = memory_limit_mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
    if cpu_seconds > 0:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))


def _child_main(
    conn: Any,
    func: Callable[..., Any],
    args: tuple[Any, ...],
    memory_limit_mb: int,
    cpu_seconds: int,
) -> None:
    try:
        silence_document_libraries()
        if sys.platform != "win32":  # pragma: no cover - exercised on Linux/macOS only
            _apply_posix_limits(memory_limit_mb, cpu_seconds)
        result = func(*args)
        conn.send(("ok", result))
    except err.ATSEngineError as exc:
        conn.send(("error", (exc.code.value, exc.message)))
    except MemoryError:
        conn.send(
            (
                "error",
                (
                    err.ErrorCode.RESOURCE_LIMIT_EXCEEDED.value,
                    "The document exceeded the memory limit.",
                ),
            )
        )
    except BaseException:
        conn.send(
            ("error", (err.ErrorCode.PARSING_FAILED.value, err.ParsingFailedError.default_message))
        )
    finally:
        conn.close()


def kill_process_tree(pid: int) -> None:
    """Forcefully terminate ``pid`` and all of its descendants."""
    if sys.platform == "win32":
        subprocess.run(  # noqa: S603 - fixed argv, integer pid
            ["taskkill", "/T", "/F", "/PID", str(pid)],  # noqa: S607
            capture_output=True,
            check=False,
            timeout=15,
        )
    else:  # pragma: no cover - POSIX
        try:
            os.killpg(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


def run_isolated(
    func: Callable[..., Any],
    args: tuple[Any, ...],
    *,
    timeout: float,
    memory_limit_mb: int = 0,
) -> Any:
    """Run ``func(*args)`` in a spawned worker and return its (picklable) result."""
    ctx = multiprocessing.get_context("spawn")
    receiver, sender = ctx.Pipe(duplex=False)
    proc = ctx.Process(
        target=_child_main,
        args=(sender, func, args, memory_limit_mb, math.ceil(timeout) + 1),
        daemon=True,
    )
    proc.start()
    sender.close()
    try:
        if not receiver.poll(timeout):
            if proc.pid is not None:
                kill_process_tree(proc.pid)
            logger.warning(
                "parser worker timed out and was killed", extra={"event": "parse_timeout"}
            )
            raise err.ParsingTimeoutError()
        try:
            status, payload = receiver.recv()
        except (EOFError, OSError) as exc:
            raise err.ParsingFailedError("The parser worker stopped unexpectedly.") from exc
    finally:
        receiver.close()
        proc.join(_JOIN_GRACE_SECONDS)
        if proc.is_alive() and proc.pid is not None:
            kill_process_tree(proc.pid)
            proc.join(_JOIN_GRACE_SECONDS)
    if status == "ok":
        return payload
    code, message = payload
    raise _ERROR_TYPES.get(code, err.ParsingFailedError)(message)
