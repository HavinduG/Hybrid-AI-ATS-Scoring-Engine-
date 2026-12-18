# ADR-0020: The scoring API parses once and returns two separate scores

**Status:** accepted (Phase 7.4).

## Context

Both scorers were finished in steps 7.2 and 7.3 and had no endpoint. The app still loaded the placeholder scoring configuration
1.0.0 for `/health/ready`. A request for both scores could parse the file twice and extract the CV twice, and the semantic advisory
must not be able to change a score.

## Decision

1. **One service, `scoring/service.py`.** It runs the existing components in order: job extraction, one parse and probe in the
   worker process (`CompatibilityAnalyzer.read_upload`), one CV extraction, then the compatibility report and/or matching, then the
   scorers. `analyze_document` accepts the extraction made already; `HybridMatchingService.advise` runs the advisory step on a
   finished report. No parsing, extraction or scoring code was duplicated, and no formula changed.
2. **Three endpoints under `/api/v1/scoring`**: compatibility, job match, and both. No combined value.
3. **`ATS_SCORING_CONFIG_VERSION` now names the policy of the API, default 2.2.0.** Start-up fails if the policy cannot score both
   sides or does not cover the configured matching and compatibility versions. `/health/ready` reports the policy in use instead of
   the placeholder. The 1.0.0 file and its loader stay unchanged for old reports; no fallback exists.
4. **An unreadable file is a result, not an error.** Status 200 with `document.readable: false` and scores without values, as the
   compatibility endpoint of Phase 6 does. A file type other than PDF or DOCX is a request error (415).
5. **Clients send only the CV, the job description and options.** Unknown fields and query parameters are refused, so nobody can
   send scores, statuses, evidence, paths, models or versions.
6. **The advisory runs after the scores are fixed.** It reads the matching report and returns a separate object.

## Consequences

* A combined request costs one parse and one CV extraction (tested by counting calls).
* The job match endpoint also runs the compatibility probe, because it shares the read step. Measured: 230 to 520 ms on the PDFs
  and 30 to 120 ms on the DOCX files, beside about 3 s for starting the parser process on Windows. A parse without probe can be
  added later if that matters.
* Old clients of `/health/ready` see `scoring_config_version: 2.2.0` instead of `1.0.0`.
