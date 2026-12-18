# ADR-0001: Parse every document in a killable worker process

**Status:** accepted (Phase 2)

## Context
PDF and DOCX parsers run third-party code on untrusted input. A crafted file can make
pdfminer or lxml loop or allocate for a long time. A thread cannot be stopped, and a
timeout that only stops *waiting* leaves the work running.

## Decision
Each parse runs in a fresh `multiprocessing` worker started with `spawn` (identical on
Windows and POSIX). The parent waits on a pipe for `ATS_PARSE_TIMEOUT_SECONDS`; on timeout
it kills the worker **and its descendants** (`taskkill /T /F` on Windows, `killpg` after
`setsid` on POSIX). On POSIX the worker also sets `RLIMIT_AS` and `RLIMIT_CPU`. Results
cross the boundary as JSON; errors as `(code, safe message)` only.

## Consequences
* A real hard timeout, tested with a worker that starts a grandchild process.
* About 1.2–1.3 s of spawn overhead per parse on the development machine (measured).
* Windows has no per-process memory cap here (would need a Job Object); documented.
* `in_process` mode exists for evaluation/debugging only.
