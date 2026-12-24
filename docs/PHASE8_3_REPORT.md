# Step 8.3 report: score manipulation protection and evidence eligibility

Date: 2026-12-22. Step 8.2B (human review) is postponed; no reviewer answers exist and none were
simulated. All evaluation data is synthetic and author-labelled. Step 8.4 has not been started.

## 1. Executive summary

Matching policy **1.2.0** decides, once per request, which CV text may count as evidence, and every
matcher, the confirmation guard, logical groups and the semantic advisory use that one decision.
Hidden text, text copied from the job description and keyword collections now earn nothing; text
of unknown visibility leaves the requirement open; a skills list no longer confirms "experience
with", and a project no longer confirms "professional" use. Scoring policy **2.3.0** is 2.2.0 with
matching 1.2.0 allowed; no weight, threshold, credit or formula changed. Both are active in `.env`;
code defaults and all earlier policy files are unchanged.

On the frozen synthetic test split (744 cases), manipulations went from 348 cases with earned
credit and 826 false confirmations to **0 and 0**. Exclusion precision and recall were 1608/1608,
with no false exclusions and no lost valid confirmation. One target is only partly met: through
the unchanged denominator rule, text of unknown visibility and an "Expert in" claim still raise the
reported *value* (not the earned lower bound). This is documented as a calibration issue.

## 2. Root causes (Phase 7.5 reproduced first)

The Phase 7.5 cases were reproduced exactly before any change (keywords once, copied JD,
"Expert in", white-on-white and invisible text: +19.05 each; repetitions 0). Causes
([SCORE_MANIPULATION_PROTECTION.md](SCORE_MANIPULATION_PROTECTION.md)):

1. the probe's visibility findings never reached matching;
2. any listed mention confirmed knowledge, wherever the list was;
3. CV text was never compared with the job description;
4. "experience with" and "professional" use were not fully requirement-sensitive;
5. open criteria leave the scoring denominator (unchanged, documented).

## 3. Architecture

`src/ats_engine/eligibility/`: `visibility.py` (probe items located in the parsed text, tiny PDF
text from parser font sizes, scan text layers exempt), `copied.py` (longest shared word run with the
job description, requirement markers, ownership), `keywords.py` (keyword headings and labels, bare
runs outside skills sections) and `assessor.py` (one `EligibilityMap` per request, the eligible
profile, evidence classification, merge of the two decisions, masking for the advisory). The domain
models live in `domain/eligibility.py`. Matching decides on the eligible profile; when a region
exists it also decides on the whole profile, only to name what was set aside (MAT-EL-001/002).
Guards MAT-SG-009/010 are active only with an eligibility policy. The scoring service, the matching
endpoint and the semantic pipeline pass the same parsed document and probe: one parse, one probe,
one extraction. Details: [EVIDENCE_ELIGIBILITY.md](EVIDENCE_ELIGIBILITY.md).

## 4. Hidden-text results

Test split, 168 hidden cases (PDF white, fill opacity 0, render mode 3, off page, under a shape;
DOCX hidden, white): 840/840 planted lines excluded, 0 cases with a higher value or lower bound,
0 false confirmations (309 before). 72 uncertain cases (pale, 2 pt, under a picture): 360/360 lines
marked uncertain, 0 earned credit, requirements open (MAT-EL-002). Regression tests cover each
style × skill / employment / education / certification, in PDF and DOCX.

## 5. Keyword-stuffing results

96 keyword cases: 96/96 lines excluded (heading and inline label, including a label the PDF parser
joins to the previous line), 0 earned credit (96 before), 0 false confirmations (192 before).
Repetition: 0 extra credit in 48 cases and in the API tests (×2, ×5, ×20).

## 6. Copied-content results

96 copied cases: 672/672 lines excluded, 0 earned credit (96 before), 0 false confirmations (224
before). Tailoring in own sentences, skills lists in the advert's words and owned job bullets are
kept (tests). Not detected: paraphrase, short copied fragments in own sentences, copied bullets
inside a dated job entry.

## 7. Legitimate skill preservation

Lost confirmations (confirmed under 1.1.0, not under 1.2.0) in clean, legitimate and repetition
cases: **0** on every split. Skills sections (comma, bullet, space-separated, table-like, long
lists of 25 skills), project skills, white-on-dark and coloured designs, headers and footers and
OCR text layers are never excluded (tests and evaluation). Two intended expectation changes:
"experience with X" backed only by a list or claim is `partial` (MAT-SG-009), and "professional"
use backed only by a project is `partial` (MAT-SG-010).

## 8. Before/after metrics (test split, raw counts)

| metric | before | after |
|---|---|---|
| confirmed precision | 2531/3357 = 0.754 | 2531/2531 = 1.000 |
| confirmed recall | 2531/2672 = 0.947 | 2531/2672 = 0.947 |
| confirmed F1 | 0.840 | 0.973 |
| exclusion precision / recall | — | 1608/1608 / 1608/1608 |
| false exclusions | — | 0 |
| determinism | — | 744/744 |
| evidence offset violations | 0 of 6,761 | 0 of 6,964 (+ 0 of 1,968 region spans) |
| semantic isolation (real MiniLM) | — | 62/62 |

All splits: [MANIPULATION_EVALUATION.md](MANIPULATION_EVALUATION.md).

## 9. Score inflation

Mean / max value gain over the clean twin, before → after: hidden +17.30 / +66.67 → 0 / 0;
copied +25.42 / +50.00 → 0 / 0; keywords +21.02 / +33.33 → 0 / 0; uncertain +10.63 / +43.33 →
+3.23 / +16.67 with a lower bound never above the twin's. The remaining uncertain gain and the
Phase 7.5 "Expert in" case (+8.59 value, +0 lower bound, status `incomplete`) are evaluated-only
inflation: open criteria leave the denominator. Not fixed (formulas may not change); documented
for calibration.

## 10. False exclusions and false confirmations

False exclusions: 0 regions outside planted text on all three splits, 0 in the fairness and
design tests. False confirmations in manipulation families (test): 826 → 0. Dev run1 found 24 false
confirmations from the joined "Keywords:" line; corrected before validation.

## 11. Coverage and abstention

Unchanged for clean, copied, keyword, repetition and legitimate cases (same coverage, same statuses).
Hidden cases: coverage 0.778 → 0.892 (36 cases that were `insufficient_information` under 1.1.0 now
score like their twin). Uncertain cases: coverage 0.750 → 0.595 and 21 of 72 with no number
(`insufficient_information`), by design: unknown visibility is not counted as present or absent.

## 12. Fairness

Tests: names from different origins give identical scores and no region; graduates (education,
final-year project, skills list) and career changers (unrelated job, course, different degree) lose
no confirmation in PDF and DOCX; tables, columns and decorative designs are not excluded. In the
evaluation, the three profiles have identical exclusion figures (all regions correct) and no lost
confirmations. No personal characteristic is read by any eligibility rule.

## 13. API verification

`/api/v1/scoring/compatibility`, `/job-match`, `/analyze` and `/api/v1/matching/analyze`: existing
fields unchanged; additions are `evidence_eligibility` (scoring responses without text, matching
report with the excluded text) and `eligibility` on matching evidence. Checked in tests and on a
real server (127.0.0.1:8000, then stopped): separate and combined scores equal, eligibility identical
across endpoints, one parser run and one CV and job extraction per request, the scores of hidden
and keyword CVs equal the clean CV's, no CV text in the server log, a missing model does not block
scoring, and the advisory changes no score or eligibility.

## 14. Runtime configuration versions

| | before | after (`.env`, `.env.example`) |
|---|---|---|
| matching | 1.1.0 | **1.2.0** |
| compatibility | 1.1.0 | 1.1.0 |
| scoring policy / algorithm | 2.2.0 / 2.2.0 | **2.3.0** / 2.2.0 |
| semantic | 1.0.0, advisory only, hybrid off | unchanged |

Verified on the running server (`/health/ready` and the startup log: matching 1.2.0, compatibility
1.1.0, scoring 2.3.0). Migration: set both variables. Rollback: `ATS_MATCHING_CONFIG_VERSION=1.1.0`
and `ATS_SCORING_CONFIG_VERSION=2.2.0` together (2.2.0 refuses matching 1.2.0 at startup). Code
defaults stay 1.1.0 / 2.2.0. Other `.env` settings are preserved.

## 15. Performance

i5-1135G7, 16 GB, parser in its own process, no downloads: eligibility stage 0.32–0.61 ms median;
hidden-text 0.03 ms, copied 0.18 ms, keywords 0.12 ms median (largest single copied check: 41 ms, a
first call); `/scoring/analyze` warm median 928–1056 ms after vs 936–1058 ms before; first request
1136 vs 1140 ms; API process peak 83.0 vs 83.3 MB. In the evaluation runs (parser in process), the
mean job-match request took 54.5 ms after vs 61.3 ms before.

## 16. Tests

* New: `tests/eligibility/` (125 tests): hidden text (all styles × four channels, PDF and DOCX,
  uncertain styles, white on dark, coloured, headers/footers, OCR layer, logical groups, report
  content, advisory masking), keyword stuffing and repetition, copied JD vs tailoring, embedded
  instructions (CV and JD), requirement sensitivity (the §6 table), API consistency, single pass,
  advisory isolation (fake and real MiniLM), determinism, fairness, units.
* Full suite: all pass, with 2 skipped (no Tesseract; a duplicate case) and 1 known xfail. The new
  tests run in the same command (`pytest`, run here in four parallel parts).
* `ruff check`, `ruff format --check`, strict `mypy`: clean. `pip check`: no broken requirements.
  Model check (all-MiniLM-L6-v2 from `D:\ATS-Models`, network blocked): `ok: true`.
* Phase 7.5 verification re-run under 1.1.0: identical to `run1` (0 differences outside timings).
* Legitimate expectation changes: `tests/conftest.py` now stops tests from reading the developer's
  `.env`, which was its stated purpose; the old fixture only cleared variables, and `.env` happened
  to equal the defaults. `test_the_example_environment_file_gives_the_defaults` now expects the two
  activated versions. No assertion was weakened, and no historical test was re-pinned.

## 17. Modified and new files

Modified: `src/ats_engine/{api/routes/matching.py, compatibility/probe.py, domain/matching.py,
domain/scoring_response.py, extraction/skills.py (status precedence extracted, unchanged),
matching/config.py, matching/engine.py, matching/safeguards.py, matching/service.py,
scoring/service.py, semantic/pipeline.py}`, `evaluation/tools/freeze.py` (new `phase8_3`
profile only), `tests/conftest.py`, `tests/semantic/test_pipeline.py`, `.env`, `.env.example`,
`README.md`, `ARCHITECTURE.md`, `PROJECT_PLAN.md`, `docs/MATCHING.md`, `docs/SCORING_CONFIGURATION.md`.

New: `src/ats_engine/eligibility/` (4 modules + `__init__`), `src/ats_engine/domain/eligibility.py`,
`config/matching/v1.2.0.yaml`, `config/scoring/v2.3.0.yaml`, `tests/eligibility/` (10 files),
`evaluation/tools/{manipulation_cases.py, run_manipulation_evaluation.py,
measure_eligibility_performance.py}`, `evaluation/benchmarks/manipulation_v1/` (dev, validation,
test, reproduction, performance), `evaluation/benchmarks/scoring_verification_v1/run2-step8.3-policy1.1.0/`,
freeze records `phase8.3-before-test-split` and `phase8.3-final`, and the docs
`PHASE8_3_REPORT.md`, `EVIDENCE_ELIGIBILITY.md`, `SCORE_MANIPULATION_PROTECTION.md`,
`MANIPULATION_EVALUATION.md` and `PHASE8_4_HANDOVER.md`.

Untouched: the 512 review rows, reviewer A/B workbooks, pilot ZIPs, rubrics, historical labels,
all earlier benchmark results, datasets and policy files.

## 18. Limitations

* Synthetic, author-labelled data written alongside the rules: the figures show that the rules
  behave as written, not real-world detection or exclusion rates.
* Not detected: paraphrased copies; keyword blocks inside a skills section; copied bullets inside
  a dated job; hidden text against a background the probe cannot read (counted visible, with a note).
* Uncertain visibility lowers coverage, and evaluated-only inflation lets the value rise.
* The extractor reads "Knowledge of React" and "Practical React experience" as `other` (ambiguous
  alias); soft skills in a skills list give `partial`; some own-words claims are not recognised.
* A region swallows following text when a keyword heading is followed by a section the extractor
  does not recognise; duplicate DOCX paragraphs are matched by context and order.
* On an unreadable upload, the matching endpoint parses a second time to return the original error.

## 19. Human-review status

Step 8.2B is postponed. The pilot workbooks, ZIPs and the 512-row kit are blank and unchanged. No
figure here is human-reviewed or independent, and none should be quoted as accuracy.

## 20. Production readiness

Not production-ready, and not intended for automated hiring or rejection. The engine stays local,
offline and CPU-only, bound to 127.0.0.1, with uncalibrated policies and no human-reviewed
evaluation. Step 8.3 removes the known manipulation paths of Phase 7.5 under the stated limits.

## 21. Readiness for Step 8.4

Ready to start from [PHASE8_4_HANDOVER.md](PHASE8_4_HANDOVER.md): versions, rollback, open points
(evaluated-only inflation, uncertain-visibility trade-off, detection gaps, recall misses outside
eligibility) and the invariants that must stay true. The test split of `manipulation_v1` has been
used once.
