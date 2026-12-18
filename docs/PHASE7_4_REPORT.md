# Phase 7.4 report: the scoring API

Step 7.4 puts the two finished scorers behind three endpoints. The numbers are **experimental and uncalibrated**. Nothing here is
a production validation. Step 7.5 is not started.

API description: [SCORING_API.md](SCORING_API.md). Decision: [ADR-0020](adr/0020-scoring-api.md).

## 1. What was built

* `ScoringService` ([scoring/service.py](../src/ats_engine/scoring/service.py)): job extraction first, then one parse and probe in the
  worker process, one CV extraction, the compatibility report and/or matching, then the two existing scorers. Request-scoped; it
  keeps no request data.
* Response models ([domain/scoring_response.py](../src/ats_engine/domain/scoring_response.py)) that wrap the existing `ScoreResult`.
* Routes ([api/routes/scoring.py](../src/ats_engine/api/routes/scoring.py)): form validation, unknown fields refused, size limits.
* Two small entry points in existing code, no new logic: `CompatibilityAnalyzer.read_upload` (the old first half of
  `analyze_upload`) and `analyze_document(…, extraction=…)`; `HybridMatchingService.advise` (the old semantic step of `analyze`).
* No scoring formula, weight, policy file, matching or compatibility configuration was changed.

| Endpoint | Method | Required Input | Output | Verification Status |
|---|---|---|---|---|
| `/api/v1/scoring/compatibility` | POST | `file` | `CompatibilityScoringResponse` | tests + running server |
| `/api/v1/scoring/job-match` | POST | `file`, `job_description` | `JobMatchScoringResponse` | tests + running server |
| `/api/v1/scoring/analyze` | POST | `file` (job description optional) | `CombinedScoringResponse` | tests + running server |
| `/health/ready` | GET | none | versions, calibration, components | tests + running server (changed) |
| `/api/v1/compatibility/analyze`, `/matching/analyze`, `/documents/*`, `/jobs/extract`, `/health` | POST/GET | unchanged | unchanged | existing tests pass |

## 2. Configuration migration

* `Settings.scoring_config_version` default `1.0.0` → `2.2.0`. `load_api_policy` refuses at start-up a policy without rules for
  both scores, or one that does not list the configured matching or compatibility version. There is no fallback.
* The active `.env` held only `ATS_MATCHING_CONFIG_VERSION`. Two lines were appended: `ATS_COMPATIBILITY_CONFIG_VERSION=1.1.0`,
  `ATS_SCORING_CONFIG_VERSION=2.2.0`. Nothing else was touched; the model cache comes from the environment, not from `.env`.
* `.env.example` now shows 2.2.0 with a comment on the refusal.
* `/health/ready` shows the policy in use (2.2.0) instead of the 1.0.0 placeholder, plus matching and compatibility versions and
  `human_reviewed`. The field names stayed; only the value of `scoring_config_version` changed. `config/scoring/v1.0.0.yaml` and
  its loader are unchanged and still tested.

| Configuration | Expected Version | Runtime Version | Status |
|---|---|---|---|
| Scoring policy (`ATS_SCORING_CONFIG_VERSION`) | 2.2.0 | 2.2.0 (`/health/ready` and every response, real `.env`, running server) | verified |
| Scoring algorithm | 2.2.0 | 2.2.0 | verified |
| Matching (`ATS_MATCHING_CONFIG_VERSION`) | 1.1.0 | 1.1.0 | verified |
| Compatibility (`ATS_COMPATIBILITY_CONFIG_VERSION`) | 1.1.0 | 1.1.0 | verified |
| Calibration | uncalibrated | uncalibrated, `human_reviewed: false` | verified |

Refused at start-up (tested): scoring 1.0.0, 2.1.0, 9.9.9, `../2.2.0`, empty; matching 1.0.0; compatibility 9.9.9; the
environment variable set to 2.0.0.

## 3. Behaviour

Observed on the running server (`127.0.0.1:8765`, real `.env`, synthetic files from [examples/scoring](../examples/scoring)):

| Scenario | HTTP Status | Compatibility Score | Job Match Score | Availability |
|---|---|---|---|---|
| PDF, compatibility only | 200 | 100.0, computed, bounds 100–100 | (not requested) | complete document |
| DOCX, compatibility only | 200 | 100.0, incomplete, bounds 75–100, coverage 0.75 | (not requested) | complete document |
| PDF + job description, job match | 200 | (not requested) | 73.33, incomplete, bounds 45.83–83.33, coverage 0.625 | complete document |
| PDF + job description, combined | 200 | 100.0, computed | 73.33, incomplete | both independent |
| PDF without job description, combined | 200 | 100.0, computed | null, `not_applicable` | job match not applicable |
| Combined with `semantic=advisory`, server switch off | 200 | 100.0 | 73.33 (unchanged) | advisory `unavailable`, warning API-001 |
| Damaged PDF, combined | 200 | null, `unavailable` | null, `unavailable` | `readable: false` |
| `.txt` file | 415 | none | none | request error |
| Blank job description | 422 | none | none | request error, no parse |
| Unknown field `score=99` | 422 | none | none | request error |
| `semantic=validated_hybrid` | 422 | none | none | request error |

The job match value is incomplete because "3+ years of Python" stays open: the CV names Python but states no duration for it.
The mandatory summary says so (`state: unresolved`, `required_months: 36`).

**Coverage and document completeness** are separate fields. `document` says whether the file was read (`unread_pages`,
`complete`); `coverage` inside each score says which criteria were decided. A scanned page without OCR gives `unread_pages: [1]`,
warning API-002 and a compatibility score without value (tested).

**Bounds** are copied from the scorer. When the scorer withholds them they are `null`; the API never computes its own.

**Semantic advisory.** With the real all-MiniLM-L6-v2, network blocked: 2 documents × 2 job descriptions, advisory off and on. Status,
value, coverage, bounds, contributions, mandatory summary, warnings, findings and document part were identical in all 4 pairs, and
the advisory had encoded texts (`completed`). With a model that raises, or a missing model folder, the scores stay and the advisory is
`unavailable`; the folder name is not shown.

**Single pass.** Counting calls in tests: compatibility 1 parse / 1 CV extraction; job match and combined 1 / 1 / 1 job extraction; a
blank job description 0 / 0 / 0. Every response reports `parser_runs`, `cv_extractions` and `job_extractions`.

**Equivalence.** For a PDF and a DOCX: the scores of `/analyze` equal those of `/compatibility` and `/job-match`, and equal the scorers
called in Python on the components of the earlier endpoints. Three repeated requests gave identical scores. Eight parallel requests gave
identical scores.

**Fairness and privacy.** Changing the name (four names of different origin), contact details with a location, or the university to a
famous one changed no status, value, coverage, bound or contribution; only character offsets and the word count in one reason text move.
No response contained the name, e-mail, phone, employers or university of the test CV, and no log line contained CV or job description
text. Unexpected errors return `internal_error` without message, path or trace. Temporary files are gone after success, a damaged file
and a forced time-out. No connection left the machine during the tests that block the network.

## 4. Performance

`evaluation/tools/measure_scoring_api.py`, results in `evaluation/benchmarks/scoring_api_v1/performance_run1.json`. Real app,
isolated parser process (default), 1 cold and 5 warm requests per cell, medians. Synthetic documents of the Phase 6 measurement.
**Conditions:** laptop on battery (31 %), no power saver, 8 logical processors, 16 GB RAM, Python 3.13.1, Windows. Battery power
can slow the processor; these numbers are for this machine only.

| Document Type | Compatibility Latency | Job Match Latency | Combined Latency | Peak Memory |
|---|---|---|---|---|
| PDF, 1 page | 3,559 ms | 3,447 ms | 3,445 ms (advisory 3,703) | parser process 72 MB |
| PDF, 3 pages | 3,920 ms | 3,752 ms | 3,803 ms (advisory 4,012) | 73 MB |
| PDF, 15 pages | 6,306 ms | 5,854 ms | 5,776 ms (advisory 6,144) | 74 MB |
| DOCX, small | 3,581 ms | 3,169 ms | 3,145 ms (advisory 3,330) | 69 MB |
| DOCX, medium | 3,662 ms | 3,205 ms | 3,218 ms (advisory 3,425) | 69 MB |
| DOCX, large | 3,933 ms | 3,698 ms | 3,912 ms (advisory 4,387) | 72 MB |

The API process went from 78 MB to 592 MB, most of it the model and PyTorch after the advisory runs. Before the first advisory
request no ML module was loaded. The first advisory request took 25.2 s (model load); later ones add 140 to 590 ms.

Where the time goes (warm medians): the parse step 3.1 to 5.5 s, of which most is starting the worker process on Windows; probe
230–520 ms (PDF), 30–120 ms (DOCX); CV extraction 16–395 ms; compatibility rules and score 7–75 ms; job extraction 3–5 ms; matching
2–7 ms; job match score 2–3 ms.

**Two requests or one** (warm medians): PDF 1 page 7,006 vs 3,445 ms; 3 pages 7,671 vs 3,803; 15 pages 12,161 vs 5,776; DOCX
6,749 / 6,867 / 7,631 vs 3,145 / 3,218 / 3,912. Two parses and two CV extractions against one. Parser peak memory is the same per run
(one process at a time per request).

**Concurrency** (combined, 3-page PDF, `ATS_MAX_CONCURRENT_PARSES=2`): 1 request 3.8 s; 2 at once 4.5 s; 4 at once 9.5 s (slowest
9.4 s); 8 at once 18.6 s (slowest 18.5 s, median 11.6 s). Requests above two wait for a parse slot. All scores identical. Diagnostic
only; nothing was changed.

## 5. Tests

| Test Category | Passed | Failed | Skipped |
|---|---|---|---|
| New scoring API tests (`tests/api/test_scoring_endpoints.py`, full pipeline, parser in process) | 60 | 0 | 0 |
| Real MiniLM score isolation (`tests/semantic/test_scoring_isolation.py`) | 1 | 0 | 0 |
| Real running server (manual, 13 requests + `/docs`) | 13 | 0 | 0 |
| Whole suite (includes the two rows above and all real-model tests) | 2,817 | 0 | 2 (Tesseract missing; one covered elsewhere) + 1 expected failure |
| ruff, ruff format (331 files), mypy strict (133 files), pip check | clean | 0 | 0 |

Mocked in the API tests: the bag-of-words model and a crashing model for the advisory paths, a forced parse time-out, a crashing
scorer, and a matching configuration copy with a limit of 2 requirements. Everything else is the real pipeline. The first full run had
one failure: an existing test replaces `extract_cv` with a one-argument function, and the new `CompatibilityAnalyzer.extract` passed
a second argument. The argument was removed; that test and the whole suite then passed. No test was weakened or skipped for this.

## 6. Historical results and freeze

* The 7.2 and 7.3 diagnostic tools were run again into a temporary folder: 0 differences to `compatibility_score_v1/run1` and
  `job_match_score_v1/run1` apart from timings. Nothing under `evaluation/benchmarks` was overwritten.
* New record `evaluation/benchmarks/freeze/phase7.4-scoring-api.json` (profile `phase7_4`, 948 files, 13 packages), verified. Older
  records are untouched; verifying `phase7.3-job-match-score` lists the ten intended source changes.
* Files changed: `.env`, `.env.example`, `src/ats_engine/{api/app.py, api/routes/health.py, compatibility/analyzer.py,
  core/config.py, core/logging.py, semantic/pipeline.py}`, `tests/api/test_health.py`, `evaluation/tools/freeze.py`, `README.md`,
  `ARCHITECTURE.md`, `PROJECT_PLAN.md`, `docs/PHASE7_HANDOVER.md`, `docs/SCORING_CONFIGURATION.md`. New: `src/ats_engine/{api/routes/scoring.py,
  domain/scoring_response.py, scoring/service.py}`, the two test files, `evaluation/tools/measure_scoring_api.py`, the performance
  result, the freeze record, `examples/scoring/*`, `docs/SCORING_API.md`, this report, ADR-0020.

## 7. Limits and readiness

* Uncalibrated; no human review; no commercial ATS comparison. Known false confirmations of matching still get full credit.
* The advisory quotes CV passages: a known privacy gap and release blocker.
* No authentication, rate limit or hardened deployment (Phase 10). Local use only; the server binds to 127.0.0.1.
* About 3 s per request is the parser process start on Windows. Requests above `ATS_MAX_CONCURRENT_PARSES` queue.
* The job match endpoint pays for the compatibility probe (30–520 ms) because the read step is shared.
* Job descriptions with more than 400 requirements are refused (413), not partly scored.
* "Minimum 4 years …" under *Nice to have* is still extracted as required (Phase 7.3 finding, not fixed here).

**Production readiness:** not ready. Engineering work for step 7.4 is complete and tested on synthetic data only.

**Readiness for step 7.5:** the API, configuration and measurements are in place. Step 7.5 was not started.
