# Phase 6 report: document compatibility

## 1. Summary

The engine can now check whether software can read a CV file, without a job description, a model or a score. 48 rules report
what they observed, with evidence, and group findings by cause.

| Decision | Result |
|---|---|
| Engineering | **Complete** |
| Accuracy targets | **Missed** for concrete problems: precision 88.9%, recall 80.0%, F1 84.2% (targets 95 / 90 / 92) |
| Production | **Not ready** |
| Phase 7 | **Can start**, with the findings as input. The scores must be labelled uncalibrated |

All files are synthetic and were made and labelled by the author of the engine. No person has reviewed them, and no commercial
applicant tracking system was tested.

## 2. Architecture

Parse once → probe the same file in the same isolated process → CV extraction → rules → issues → advice and coverage. Details:
[ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md); reasons: [ADR-0016](adr/0016-compatibility-findings-without-a-score.md).

## 3–4. Structure and files

| New | Purpose |
|---|---|
| `src/ats_engine/domain/compatibility.py` | Report models and the Phase 7 interface `scoring_input` |
| `src/ats_engine/compatibility/` | `analyzer`, `probe`, `registry`, `context`, `config`, `rules/{files,text,layout,content,structure}` |
| `src/ats_engine/api/routes/compatibility.py` | Endpoint |
| `config/compatibility/v1.0.0.yaml` | Limits, thresholds, severities, advice |
| `tests/compatibility/` | Tests |
| `evaluation/tools/` | `generate_compatibility_dataset`, `run_compatibility_benchmark`, `measure_compatibility_performance`, `make_compatibility_review` |
| `evaluation/datasets/compatibility_v1`, `compatibility_review_v1` | Data and blank review sheet |
| `evaluation/benchmarks/compatibility_v1`, `freeze/phase6.json` | Results and frozen state |
| `docs/` | This report, four other documents, ADR-0016 |

| Changed | Why |
|---|---|
| `api/app.py`, `core/config.py`, `.env.example` | New endpoint and two settings |
| `interfaces/scoring.py` | The compatibility scorer takes `scoring_input` instead of the raw document |
| `evaluation/tools/freeze.py` | Profile `phase6` |
| `pyproject.toml` | Linter exceptions for the new folder |
| README, ARCHITECTURE, PROJECT_PLAN, two older documents | Links and status. The plan's phase numbers now match yours |

Parsing, extraction, matching, all earlier results, frozen records and `.env` are unchanged (checked by hash).

## 5–20. Rules by category

Every rule, with its limits: [COMPATIBILITY_RULES.md](COMPATIBILITY_RULES.md). Precision, recall and F1 are from the single
held-out run, counted per cause; "–" means that no labelled problem of this kind was in it.

| Category | Rules | Precision | Recall | F1 | Evidence valid | Main limits |
|---|---|---|---|---|---|---|
| File | 7 | 100 | 100 | 100 | 100 | only PDF and DOCX |
| Text accessibility | 3 | 67 | 100 | 80 | 100 | a chart page looks like a scan |
| OCR | 1 | – | – | – | 100 | OCR never measured |
| Layout | 3 | – | 0 | 0 | 100 | overlap only from half a word |
| Reading order | 3 | 100 | 50 | 67 | 100 | not if columns are stored line by line |
| Tables | 2 | – | – | – | 100 | nested tables: DOCX only |
| Headers and footers | 2 | 100 | 100 | 100 | 100 | content check: DOCX only |
| Graphics | 4 | 100 | 100 | 100 | 100 | text in pictures is not read |
| Typography and encoding | 6 | 100 | 50 | 67 | 100 | lost letters that leave valid text; one of two misses is an error in the data |
| Hidden text | 4 | 100 | 100 | 100 | 100 | solid fills only |
| Integrity | 3 | 100 | 100 | 100 | 100 | – |
| Sections | 4 | 100 | 100 | 100 | 100 | English only |
| Contact | 2 | 100 | 100 | 100 | 100 | phone only near the top or next to a label |
| Dates | 4 | 100 | 100 | 100 | 100 | English only |

Most categories have one held-out case, so 100% means "one of one". Evidence validity was measured for the whole run: 33 of 33.

## 21–25. Outcomes, severity, evidence, causes, advice

Defined in [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md). In short: `fail` needs an observed defect; a risk is a `warning`; an open
question is `unknown`. Findings with one cause form one issue with one piece of advice. Severities have no points.

## 26–28. Configuration, API, example

`ATS_COMPATIBILITY_CONFIG_VERSION` (default 1.0.0) and `ATS_COMPATIBILITY_CONFIG_DIR`. `POST /api/v1/compatibility/analyze`,
with an example answer: [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md#api).

## 29–34. Data and results

70 files: 23 development, 18 validation, 29 held out. Full tables, every error and the protocol:
[COMPATIBILITY_EVALUATION.md](COMPATIBILITY_EVALUATION.md).

| Metric | Target | Held-out | Status |
|---|---|---|---|
| Valid evidence | 100% | 100% (33 of 33) | met |
| Repeatability | 100% | 100% (29 of 29) | met |
| Critical recall | ≥ 95% | 100% (2 of 2) | met, very few cases |
| Concrete precision | ≥ 95% | 88.9% (8 of 9) | **missed** |
| Concrete recall | ≥ 90% | 80.0% (8 of 10) | **missed** |
| Concrete F1 | ≥ 92% | 84.2% | **missed** |
| No failure only because of columns, tables, photos, colours | 0 | 1 | **missed** |
| No deduction for qualifications | 0 | 0 | met |
| No claim about files that cannot be opened | 0 | 0 | met |
| No machine-learning model | none | none | met |

* **False warnings: 0. False failures: 1** (a page with only a chart was called a scan).
* **Missed critical problems: 0.** Missed others: 4. Two were listed as unsupported before the run, one is a real gap
  (partly covered text), one is an error in the data.
* Development and validation reached 100%. The rules were tuned on them, so this is not evidence of accuracy.
* Nothing was changed after the held-out run.

## 35. Tests

| Check | Result |
|---|---|
| Full test suite | 1,125 passed, 2 skipped, 1 expected failure (before Phase 6: 919 passed, 1 skipped, 1 expected failure) |
| Ruff check and format, mypy (strict, 122 files), pip check | clean |
| Skipped | Tesseract is not installed; one time-limit file that another test covers |
| Expected failure | A denial wording that job matching misses, known since Phase 5 |

Every problem outcome of every rule has a test document. Other tests cover hostile files, time limits, privacy of logs, no network,
no PyTorch, repeatability, and equal outcomes when only facts about the candidate change. No existing test was changed.

## 36. Speed and memory

Medians of 10 runs, laptop on battery. All ten documents: [COMPATIBILITY_EVALUATION.md](COMPATIBILITY_EVALUATION.md#speed-and-memory).

| Document | Parsing | Analysis | Total | Parser process |
|---|---|---|---|---|
| PDF, 1 page | 2,574 ms | 218 ms | 2,800 ms | 63 MB |
| PDF, 15 pages | 4,163 ms | 470 ms | 4,615 ms | 65 MB |
| DOCX, small | 2,349 ms | 48 ms | 2,396 ms | 60 MB |
| DOCX, large | 2,354 ms | 504 ms | 2,866 ms | 62 MB |

The main process peaked at 98 MB. Not measured: a cold start, mains power, several requests at once.

## 37. Human review

280 new blank rows for the 70 files under neutral names. 0 reviewed. The 232 older rows are unchanged and also blank.

## 38–39. Limits of security and unsupported checks

No memory limit for the worker on Windows, no authentication, no rate limit. The table of supported, partly supported and
unsupported checks is in [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md#what-can-and-cannot-be-checked).

## 40. Phase 7 interface

`scoring_input(report)`. Rules for using it: [PHASE7_HANDOVER.md](PHASE7_HANDOVER.md).

## 41. Remaining limitations

1. A page with only a picture is reported as a scan.
2. Mixed columns stored line by line, letters lost without a trace and partly covered text are missed.
3. The held-out set is small, and it is now exposed. A correction needs new held-out files.
4. Severities and thresholds are the author's choice.
5. Earlier accuracy limits of parsing, extraction and matching remain; section and date rules depend on them.

## 42–44. Decisions

* **Engineering: complete.** All parts of the specification exist and are tested.
* **Production: not ready.** Missing: the accuracy targets, human review, real CVs, OCR measurements, a memory limit on
  Windows, authentication.
* **Phase 7: ready to start.** Nothing of it has been implemented.

## Addendum: Phase 6.1

Everything above describes the delivered Phase 6 (analyser and configuration 1.0.0) and is unchanged. Limitations 1 and, in
part, 2 were corrected afterwards: pages with only a picture are `unknown`, and partly covered text gives a warning. The
default configuration is now 1.1.0. See [PHASE6_1_RELIABILITY_REPORT.md](PHASE6_1_RELIABILITY_REPORT.md).

The examination also showed that the lines of the held-out file `design-overlap` nearly touch but do not cover each other. Its
label and its miss stay as they were.
