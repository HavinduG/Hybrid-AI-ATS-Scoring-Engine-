# Architecture

## 1. Goals that shape the design

1. **Accuracy you can measure.** Every stage can be benchmarked on its own against
   human-labelled data, and every result records the versions of the components that
   produced it.
2. **Explainability.** A score is a deterministic weighted sum of named components.
   Each match carries CV evidence, and each deduction carries a rule id, a reason and evidence.
3. **Honesty.** The engine reports a missing input as `insufficient_information` and
   never fills the gap with a guessed number. Cosine similarity is a raw signal, not a
   percentage. No LLM decides a score.
4. **Safety.** Documents are untrusted input. Processing runs locally, and logs carry no PII.

## 2. Layered structure (clean architecture)

```
             ┌───────────────────────────────────────────────┐
             │ api/  FastAPI app, routes, middleware, errors │  ← outermost (I/O)
             └───────────────────────┬───────────────────────┘
                                     │ calls
             ┌───────────────────────▼───────────────────────┐
             │ services/  pipeline orchestration (Phase 2+)  │
             └──┬──────────────┬──────────────┬──────────────┘
                │ implements   │ uses         │ uses
 ┌──────────────▼───┐ ┌────────▼───────┐ ┌────▼──────────────┐
 │ parsing/         │ │ interfaces/    │ │ scoring/config    │
 │ extraction/      │ │ abstract ports │ │ versioned YAML    │
 │ matching/        │ └────────┬───────┘ └────┬──────────────┘
 │ scoring/ (impls) │          │              │
 └──────────────────┘ ┌────────▼──────────────▼──────────────┐
                      │ domain/  Pydantic schemas + invariants│  ← innermost (pure)
                      └───────────────────────────────────────┘
  core/ (config, errors, logging, privacy) and security/ (upload validation, temp files)
  are cross-cutting. evaluation/ depends only on domain/.
```

**Dependency rule:** inner layers never import outer ones. `tests/unit/test_architecture.py`
enforces this. `domain` imports nothing from the rest of the engine. `domain`,
`interfaces`, `scoring`, `evaluation` and `security` never import FastAPI/Starlette.
Importing the API never loads the ML stack (torch, spaCy, sentence-transformers,
pdfplumber).

### Package map (`src/ats_engine/`)

| Package | Responsibility | Phase 1 state |
|---|---|---|
| `core/config.py` | `Settings` (pydantic-settings, `ATS_` env prefix, frozen) | done |
| `core/errors.py` | `ATSEngineError` hierarchy with stable `ErrorCode` + HTTP status | done |
| `core/logging.py` | JSON/console formatters, request-id context var, extras whitelist | done |
| `core/privacy.py` | PII redaction, fingerprints, excluded personal characteristics | done |
| `domain/` | Document, CV, job, evidence, matching, scoring, report schemas | done |
| `interfaces/` | ABCs for every pipeline stage | done |
| `scoring/config.py` | Versioned scoring-config schema, validation, loader | done |
| `scoring/{policy,aggregation,eligibility,requirements}.py` | Shared policy and arithmetic of both scores ([docs/SCORING_ARCHITECTURE.md](docs/SCORING_ARCHITECTURE.md)) | done (Phase 7.1) |
| `scoring/compatibility.py` | `CompatibilityScorer`: report to score, uncalibrated, no endpoint ([docs/ATS_COMPATIBILITY_SCORING.md](docs/ATS_COMPATIBILITY_SCORING.md)) | done (Phase 7.2) |
| `scoring/{job_match,normalization}.py` | `JobMatchScorer`: match report to score, uncalibrated, no endpoint ([docs/JOB_MATCH_SCORING.md](docs/JOB_MATCH_SCORING.md)) | done (Phase 7.3) |
| `security/` | Upload validation (size, extension, magic bytes, DOCX zip-bomb), temp files | done |
| `evaluation/` | PRF / MAE / RMSE / Spearman / consistency; labelled-example schema | done |
| `api/` | App factory, `/health`, `/health/ready`, error envelope, request-id middleware | done |
| `parsing/` | PDF/DOCX parsers, page classifier, OCR, layout analyser, normaliser, isolation, `DocumentParsingService` | done (Phase 2) |
| `api/routes/documents.py` | `POST /api/v1/documents/parse` | done (Phase 2) |
| `evaluation/parsing_metrics.py` | CER/WER, completeness, duplicates, reading order, label PRF | done (Phase 2) |
| `parsing/layout.py`, `parsing/config.py` (1.1.0) | Row pairing, gutter evidence, unruled grids, reading-order strategies | done (Phase 2.1) |
| `extraction/` | Rule-based CV and JD extraction: text lines, sections, headless inference, employment, dates, durations, education, certifications, projects, achievements, languages, contact, skills, taxonomy loader, ESCO importer, JD requirements, `ExtractionService` | done (Phase 3) |
| `api/routes/documents.py` (`/extract`), `api/routes/jobs.py` | `POST /api/v1/documents/extract`, `POST /api/v1/jobs/extract` | done (Phase 3) |
| `evaluation/extraction_metrics.py` | Extraction P/R/F1, status, association, requirement and group metrics | done (Phase 3) |
| `matching/` | Rule-based requirement matching: skills, experience, education, certifications, languages, duties, groups, contradictions, evidence checks, `MatchingService` | done (Phase 4) |
| `api/routes/matching.py` | `POST /api/v1/matching/analyze` | done (Phase 4) |
| `semantic/`, `domain/semantic.py` | Optional MiniLM evidence retrieval next to the matching report, `HybridMatchingService` ([docs/SEMANTIC_MATCHING.md](docs/SEMANTIC_MATCHING.md)) | experimental, off by default (Phase 5.0 step 9) |
| `compatibility/`, `domain/compatibility.py` | Document compatibility: probe, rules, issues, coverage, unsupported checks, scoring eligibility, `CompatibilityAnalyzer` ([docs/ATS_COMPATIBILITY.md](docs/ATS_COMPATIBILITY.md)) | done (Phase 6, 6.1) |
| `api/routes/compatibility.py` | `POST /api/v1/compatibility/analyze` | done (Phase 6) |
| `extraction/jd_statements.py`, `extraction/cv_corrections.py` | Extraction configuration 1.1.0: job description statements (sections, priority, conditions, nested groups, qualifiers, completeness; [docs/JD_EXTRACTION_ACCURACY.md](docs/JD_EXTRACTION_ACCURACY.md)) and corrected skill levels, degrees and certificates ([docs/CV_EXTRACTION_CORRECTIONS.md](docs/CV_EXTRACTION_CORRECTIONS.md)); 1.0.0 keeps the older reader | done (Phase 8, step 8.5) |
| `matching/experience_analysis.py`, `matching/experience.py` | Experience: dated periods with bounds, overlaps counted once, types, title relations, dated skill use, stated lengths ([docs/EXPERIENCE_CALCULATION.md](docs/EXPERIENCE_CALCULATION.md), [policy](docs/EXPERIENCE_MATCHING_POLICY.md)); matching 1.4.0 | done (Step 8.6) |
| `matching/interpretation.py`, `matching/safeguards.py` | Evidence interpretation: each evidence sentence is read as own practice, listed, assisted, learning, training, planned, passive, environment, other people's work or denied, and one gate (rules MAT-IN-001..010) adjusts the status ([docs/EVIDENCE_INTERPRETATION.md](docs/EVIDENCE_INTERPRETATION.md)); matching policy 1.3.0 | done (Phase 8, step 8.4) |
| `eligibility/`, `domain/eligibility.py` | Evidence eligibility: hidden, copied and keyword text found once per request and kept out of every matcher, the guard and the semantic advisory ([docs/EVIDENCE_ELIGIBILITY.md](docs/EVIDENCE_ELIGIBILITY.md)); matching policy 1.2.0 | done (Phase 8, step 8.3) |
| `scoring/service.py`, `domain/scoring_response.py`, `api/routes/scoring.py` | `ScoringService`: one parse, one CV extraction, both scores; `POST /api/v1/scoring/{compatibility,job-match,analyze}` ([docs/SCORING_API.md](docs/SCORING_API.md)) | done (Phase 7.4) |

## 3. Pipeline (target design)

```
upload ─► security.validate_upload ─► secure_temp_file
      ─► [isolated worker process, hard timeout]
         DocumentParser (pdfplumber | python-docx) ─► PageContentDetector
         ─► [OCREngine (Tesseract, opt-in)] ─► LayoutAnalyzer (XY-cut reading order)
         ─► Normalizer (non-destructive) ─► ParsedDocument          ◄ implemented (Phase 2)
      ─► CVExtractor: sections ─► [headless inference] ─► employment / education /
         certifications / projects / achievements / languages / contact ─► skills with
         context (curated taxonomy [+ ESCO import]) ─► linking ─► evidence check
         ─► CVExtractionResult                                  ◄ implemented (Phase 3)
                                                           │
job description ─► JobRequirementExtractor (sections, requirements, priority with
                   basis, groups, experience)                  ◄ implemented (Phase 3)
                                                           │
      ─► MatchingEngine: requirement matchers ─► uncertainty ─► contradictions
         ─► evidence check ─► logical groups ─► CandidateJobMatchReport   ◄ implemented (Phase 4)
      ─► [HybridMatchingService: CV units ─► MiniLM (+ character TF-IDF) retrieval ─► merge
         with the rule evidence ─► HybridMatchReport; no status changes]   ◄ opt-in (Phase 5.0 step 9)
      ─► CompatibilityAnalyzer: ParsedDocument + probe + CV profile ─► rules ─► issues
         ─► ATSCompatibilityReport; no job description, no score      ◄ implemented (Phase 6)
      ─► ATSCompatibilityScorer   (compatibility report + policy 2.1.0)   ◄ implemented (Phase 7.2)
      ─► JobMatchScorer           (scoring_report(matches) + job profile + policy 2.2.0; nothing semantic)   ◄ implemented (Phase 7.3)
      ─► ScoringService / POST /api/v1/scoring/*: both scores, side by side, never combined   ◄ implemented (Phase 7.4)
      ─► RecommendationGenerator  (from deductions & missing requirements)
      ─► AnalysisReport
```

Each stage is an `EngineComponent` that exposes `info` (name + semantic version). The
report lists every component that ran, so any score can be reproduced.

The parsing stage is described in detail in [docs/PARSING.md](docs/PARSING.md). Its
thresholds live in `config/parsing/vX.Y.Z.yaml`, versioned like the scoring config, and its
output records parser, analyser, normaliser and config versions. Layout findings are
diagnostics only: they never deduct points. Some are evidence for compatibility rules (Phase 6).
Scoring (Phase 7) decides how those affect the ATS Compatibility Score.

## 4. Scoring model

* **Two independent scores**, each a `ScoreResult` with `status ∈ {computed, incomplete,
  insufficient_information, unavailable, not_applicable}`. Only the first two have a value. See
  [docs/SCORING_ARCHITECTURE.md](docs/SCORING_ARCHITECTURE.md).
* `value = Σ component.weighted_points`, where `weighted_points = raw_value × weight × 100`
  and the weights of the evaluated categories sum to 1.0. The schema validators enforce this.
* **Coverage and bounds** show what was not evaluated. An unknown criterion is neither a success nor a
  failure ([docs/SCORING_MATHEMATICS.md](docs/SCORING_MATHEMATICS.md)).
* **Credit** per match status, priorities and thresholds come from the policy
  ([docs/SCORING_CONFIGURATION.md](docs/SCORING_CONFIGURATION.md)). Only `confirmed` can earn full credit.
* **Raw model outputs** (similarities, logits, experimental statuses) never enter a score.
* **Repetition:** one thing counts once, however often a CV or a job description names it.
* **Excluded characteristics** (age, gender, nationality, photo, name, address…): the
  config must list all of them, or it fails validation. The CV profile stores only
  contact *presence* flags and never the values.
* **LLM (optional, later):** a local LLM may assist *requirement extraction* only. Its
  output has to validate into `JobRequirement` objects with evidence spans. It never
  produces or changes a score.

### Versioning

* `config/scoring/vX.Y.Z.yaml` is immutable once released. The loader checks that the
  file name matches `config_version`, and the strict schema rejects unknown keys.
* `algorithm_version` changes when scorer code changes. `config_version` changes when
  the numbers change. Both are stored on every `ScoreResult` and on the report.
* Matching and scoring policies are paired: scoring 2.5.0 accepts matching 1.1.0 to 1.4.0 (step 8.6,
  `.env` activates 1.4.0 + 2.5.0); 2.4.0 accepts 1.1.0 to 1.3.0; 2.3.0 accepts 1.1.0 and 1.2.0; 2.2.0 accepts 1.1.0
  only. Weights and formulas of 2.3.0 to 2.5.0 are those of 2.2.0. Roll back by setting both
  versions back.
* The extraction version is independent of that pair: 1.2.0 (step 8.6, active in `.env`), 1.1.0 and
  1.0.0 (code default) work with every pair. Roll back with `ATS_EXTRACTION_CONFIG_VERSION=1.1.0`.
* A third score, Resume Strength, is proposed for Phase 9.1 and not implemented
  ([docs/RESUME_STRENGTH_ARCHITECTURE.md](docs/RESUME_STRENGTH_ARCHITECTURE.md)).
* `calibration.status` is `uncalibrated` until the config has been fitted on the
  validation split. A `calibrated` config must record the dataset id, method and date.

## 5. Error handling

* Expected failures raise subclasses of `ATSEngineError`. Each has a stable `code` and
  HTTP status: `unsupported_file_type` 415, `file_too_large` 413,
  `malformed_document` 422, `insufficient_information` 422, `dependency_unavailable`
  503, and so on.
* All errors are returned in one envelope:
  `{"error": {"code", "message", "request_id", "details?"}}`.
* Validation errors return the field location and message only, never the submitted
  input. Unexpected exceptions return a generic 500, and only the exception *type* is logged.
* The app **fails fast**: if the scoring config is invalid or missing, the server does
  not start.

## 6. Security and privacy model

| Threat | Control |
|---|---|
| Disguised executables or wrong types | Extension allow-list **and** magic-byte check must agree. Legacy OLE `.doc` is rejected |
| Oversized uploads | `ATS_MAX_UPLOAD_BYTES` (default 10 MiB) |
| DOCX zip bombs | Limits on entry count, total uncompressed size and per-entry compression ratio, read from ZIP metadata without extracting |
| Zip path traversal / encrypted parts | Rejected |
| Path injection through filenames | Only the sanitised basename is kept, and temp files use a fixed name in a random directory |
| Leftover temp files | `secure_temp_file` always deletes its directory, even on exceptions |
| Embedded content execution | Parsers only read text and layout. Macros, scripts and embedded objects are never run (a contract of the parser interface) |
| PDF parser DoS | `ATS_MAX_PAGES` checked before page processing, per-page character limit, `ATS_PARSE_TIMEOUT_SECONDS` enforced by killing the worker's process tree; `RLIMIT_AS`/`RLIMIT_CPU` on POSIX (no memory cap on Windows) |
| DOCX XML attacks | DTD/entity declarations rejected before parsing (billion laughs, XXE), XML part size limit, block and table-nesting limits, macro-enabled parts rejected |
| Active or external content | Macros, embedded OLE/ActiveX and external relationships are never executed or fetched; they are reported as unsupported (LAY-099). Parsing opens no network connections (tested) |
| Document text in logs | Only fingerprints, sizes and timings are logged. Document libraries' loggers are capped at WARNING/ERROR (pdfminer DEBUG echoes content) |
| PII in logs | Extras whitelist, regex redaction, exception messages never logged, no query strings in access logs, uvicorn access log disabled |
| Exposed API docs | Disabled in production |
| Data leaving the machine | No external APIs. Models are loaded from a local cache, and only when explicitly enabled |

## 7. Key architectural decisions

| # | Decision | Rationale |
|---|---|---|
| ADR-1 | `src/` layout, single installable package with optional extras | Clean imports. The core install stays small, and heavy ML dependencies are opt-in |
| ADR-2 | ABCs, not Protocols, for ports | An incomplete implementation fails when it is constructed. Component `info` is mandatory |
| ADR-3 | Invariants in Pydantic validators on frozen models | "No fake scores" and "evidence required" are enforced at the type level, not by convention |
| ADR-4 | Weighted-sum scoring with YAML weights | Deterministic, explainable, and easy to calibrate and version |
| ADR-5 | Dependency-free metric implementations | Evaluation runs without the ML stack. Values are verified against hand-computed references |
| ADR-6 | Fail-fast config loading at app creation | A misconfigured engine must not serve scores |
| ADR-7 | Pure ASGI middleware for request context | Avoids `BaseHTTPMiddleware` pitfalls with streaming responses and context vars |
| ADR-8 | hatchling + PEP 621 `pyproject.toml`, pip + venv | Standard, no extra tooling. Works with `uv` or `pip-tools` if adopted later |

Phase 2 decisions are recorded as separate files in [docs/adr/](docs/adr/):
[0001 parser process isolation](docs/adr/0001-parser-process-isolation.md),
[0002 PDF library selection (PyMuPDF not adopted, AGPL)](docs/adr/0002-pdf-library-selection.md),
[0003 XY-cut reading order](docs/adr/0003-reading-order-xy-cut.md),
[0004 non-destructive normalisation](docs/adr/0004-non-destructive-normalisation.md),
[0005 optional OCR](docs/adr/0005-ocr-opt-in.md),
[0006 synthetic dataset and splits](docs/adr/0006-synthetic-dataset-and-splits.md),
[0007 reading-order strategy and versioned layout behaviour (Phase 2.1)](docs/adr/0007-reading-order-strategy-and-config-versioning.md).

Phase 3 decisions:
[0008 rule-based, evidence-first extraction](docs/adr/0008-rule-based-evidence-first-extraction.md),
[0009 taxonomy format, restricted fuzzy matching and ESCO import](docs/adr/0009-taxonomy-format-and-esco-import.md),
[0010 extraction evaluation protocol](docs/adr/0010-extraction-evaluation-protocol.md).
Extraction depends on `domain/` and the parser's `ParsedDocument` only. It never imports
the parser's internals. **No parser code changed in Phase 3**: visual lines are recovered
in `extraction/text.py`. Contact data is a separate object, never logged, and never part
of the profile used for later scoring.

Phase 4 decisions:
[0011 rule-based requirement matching](docs/adr/0011-rule-based-requirement-matching.md),
[0012 structural denial detection](docs/adr/0012-structural-denial-detection.md).
`matching/` depends on `domain/`, `interfaces/` and the taxonomy. The API calls
`MatchingService` only, and the engine can be used without HTTP. See [docs/MATCHING.md](docs/MATCHING.md).

Phase 2.1 keeps the same architecture and pipeline. Layout changes are config-gated
(parsing config 1.1.0 is the default; 1.0.0 is immutable and reproduces Phase 2). PDF
`RawBlock`s carry `content_order` (drawing order) as evidence. The frozen Phase 2 code is
kept in `evaluation/baselines/phase2` for comparison only. It is excluded from linting and
never imported by the engine.
