# ADR-0016: Compatibility findings are separate from matching and have no score

**Status:** accepted (Phase 6).

## Context

Common CV checkers mix three things: whether software can read a file, whether the content fits a job, and taste in design.
Their numbers look exact but cannot be explained. No commercial applicant tracking system was available for tests.

## Decision

1. Compatibility is its own component with its own endpoint. It never sees a job description, and it never judges
   qualifications.
2. A rule reports what was observed: one of six outcomes with evidence. No rule has points.
3. `fail` is for text that is lost, changed, mixed or unreadable. A risk that this engine handled itself is a `warning`.
   Columns, tables, pictures and colours are no problem by themselves.
4. What cannot be decided is `unknown`, and what was not run is `not_evaluated`. Both are visible in the report.
5. Findings that share a cause form one issue, so that a later score cannot deduct twice.
6. Rules are Python functions; severity, thresholds and advice are in a versioned YAML file. A strict loader compares both.
7. The parser stays as it is. A second, small reader (the probe) gets missing facts from the same file in the same isolated
   process.
8. No model is used. An unreadable document is a normal answer with status `unavailable`, not a server error.

## Consequences

The results are repeatable and can be traced to a place in the file. Severities are uncalibrated until people have reviewed
cases. The probe opens the file a second time, which costs about 0.2 s for a PDF. Some problems stay invisible without
rendering or OCR; the report lists them.
