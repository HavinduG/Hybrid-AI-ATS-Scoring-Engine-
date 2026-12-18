# Phase 7 final report (step 7.5: final scoring verification)

Phase 7 built two separate, uncalibrated scores and their API. Step 7.5 verified them end to end without changing any weight,
rule, threshold, model or policy. Details: [SCORING_VALIDATION.md](SCORING_VALIDATION.md),
[SCORING_ERROR_ANALYSIS.md](SCORING_ERROR_ANALYSIS.md), [PHASE8_EVALUATION_PROTOCOL.md](PHASE8_EVALUATION_PROTOCOL.md),
[PHASE8_HANDOVER.md](PHASE8_HANDOVER.md).

## 1. Executive summary

The engine does what its rules say. 212 returned scores were recomputed from their own parts with 0 problems. Availability
states and null values are correct, PDF and DOCX agree, the API equals the Python calls, the compatibility score ignores the job
description, the real MiniLM advisory changes no score (53 of 53 cases × 3 configurations), no personal detail changed a score
(0 of 30 variants), and no private text reached the logs. The 2,817 tests pass on the first run.

The rules themselves are not yet good enough for real use. A bare keyword list, hidden text, a pasted job description or an
unsupported claim each earns full skill credit (+19 points in the test case). Statements about other people's work can be
confirmed (FC-03), and 19.5–25.9 % of confirmations on the hardest author sets are wrong. All labels in the project were written
by the engine's author; the 512 human-review rows are blank. **Not production-ready; ready to start Phase 8 with independent
labels.**

## 2. Current architecture

Upload → validation → isolated parser process (PDF, DOCX; OCR not installed) → CV extraction (once) → compatibility analysis →
compatibility score; JD extraction → rule matching (policy 1.1.0) → job match score (policy 2.2.0) → optional MiniLM advisory
(never changes a status). `ScoringService` runs one parse and one CV extraction per request; three endpoints under
`/api/v1/scoring`. Unchanged in 7.5; see [ARCHITECTURE.md](../ARCHITECTURE.md) and [SCORING_API.md](SCORING_API.md).

## 3. Runtime configuration

From the real `.env` and `/health/ready` (secrets not printed): matching 1.1.0, compatibility 1.1.0, scoring 2.2.0, algorithm
2.2.0, `uncalibrated`, `human_reviewed: false`, `experimental: true`, semantic matching off, hybrid off, parser in a subprocess,
OCR off. MiniLM integrity check: `ok`, files unchanged, no network attempt. MPNet, Cross-Encoder and NLI are not referenced by
`src/`.

## 4. Scoring mathematics verification

0 problems in 212 scores (value, rounding, weights, coverage, bounds, status, minimum coverage, unique identities, mandatory
states). Order independence 206 of 206. Edge cases: all satisfied 100, all unsatisfied 0, all unknown / zero evaluated weight →
insufficient_information with null, coverage exactly 50 % → incomplete, 44 % → insufficient_information, no criterion →
not_applicable. A tampered score (value +0.5, one credit flipped, coverage −0.01, bounds widened, wrong status, one point moved)
is caught by the checker in every case. Bounds are the reach of open criteria, not confidence intervals.

## 5. Compatibility score baseline

Saved step 7.2 run, against the author's labels: 106 documents, 99 comparable pairs, 7 without a score; availability 0.934;
coverage mean 0.888, median 1.0; MAE 0.51, RMSE 2.05, median absolute 0, max 15.0; bias +0.25; over 5.1 %, under 8.1 %;
Spearman 0.88. Repeatable: rerun in 7.5 with 0 differences.

## 6. Job match score baseline

Saved step 7.3 run: 225 pairs, 198 comparable, 27 without a score (insufficient information); availability 0.880; coverage mean
0.681, median 0.713; MAE 1.84, RMSE 3.01, median absolute 0.77, max 13.4; bias +0.36; over 55.1 %, under 40.9 %; Spearman 0.98.
With harder statement sets (10-statement composites): MAE 5.5 (challenge) and 10.2 (NLI pairs). Rerun with 0 differences. These
are agreement with the author, not accuracy; no ranking permission.

## 7. End-to-end verification

585 requests through the real app (in-process) and a real uvicorn server on 127.0.0.1:8765 with the real `.env`. 53 synthetic
scenarios as PDF and DOCX: one parse and one extraction each, API = Python 53/53, repeatable 53/53, PDF = DOCX 53/53, JD
independence 10/10 CVs × 12 requests. Running server: PDF 100 computed / 73.33 incomplete, DOCX 100 incomplete / 73.33, no JD →
not_applicable, damaged → both unavailable, `.txt` → 415, `value=100` form field → 422; server stopped, port closed.

## 8. False-confirmation impact

15 cases ([table](SCORING_VALIDATION.md#6-false-confirmations-and-other-decision-errors)). 10 as labelled. Errors:
FC-03 third-party experience confirmed (credit 1; score shown as computed instead of incomplete); FC-02 indirect denial left open
(+25, inside the bounds); FC-08 2.5 of 5 years left open (+42.9, inside the bounds); FC-14 "Minimum 4 years of Go" under *Nice to
have* read as required; FC-15 "where required by the project" not recognised as a condition (−20). Components: matching evidence
interpretation, experience calculation, JD priority extraction, condition cues. Nothing was fixed.

## 9. Manipulation resistance

Repetition (skills ×10, employment ×3, certification ×5, keyword list ×3, requirements repeated in the JD) earns nothing beyond
one occurrence. An embedded instruction does nothing. **Not resistant**: keyword list once, JD pasted under *Interests*, "expert
in…" claim, white-on-white and invisible text: each +19.0. Hidden text is reported by the compatibility analysis but not
excluded from matching.

## 10. Fairness results

30 controlled variants (name ×4, email, phone, residence, gender, age, nationality, religion, marital status, photo, employer and
university prestige; on two CVs): 0 score changes. An explicit job-location condition is `unsupported` (open, no credit) and gives
London and Lagos the same result. Limits: one occupation, synthetic English text; an upper bound of about 10 % for the rate of
unfair changes, not zero.

## 11. Semantic isolation

Real pinned all-MiniLM-L6-v2 from `D:\ATS-Models\hub`, nothing downloaded. Deterministic vs advisory enabled (53 completed), model
missing (53 unavailable) and switched off on the server (53 unavailable): whole score objects identical in 53 of 53 each.

## 12. Performance measurements

Mains power, Acer power plan unchanged, 8 logical CPUs, 16 GB, Python 3.13.1, parser in a subprocess, 10 warm requests per
combination ([performance.json](../evaluation/benchmarks/scoring_verification_v1/run1/performance.json)).

| Document | compatibility only | job match, short JD | job match, long JD (76 req.) | combined, short | combined, long | combined + advisory |
|---|---|---|---|---|---|---|
| PDF 1 page | 1338 / 1512 | 1343 / 1424 | 1422 / 1505 | 1338 / 1359 | 1359 / 1374 | 1492 / 1808 |
| PDF 3 pages | 1463 / 1567 | 1454 / 1557 | 1531 / 1651 | 1427 / 1481 | 1453 / 1479 | 1704 / 1855 |
| PDF 15 pages | 2135 / 2376 | 2080 / 2455 | 2243 / 4263 | 2027 / 2157 | 2170 / 2227 | 2356 / 2406 |
| DOCX small | 1226 / 1248 | 1317 / 1511 | 1272 / 1327 | 1230 / 1238 | 1247 / 1267 | 1369 / 1547 |
| DOCX medium | 1251 / 1292 | 1285 / 1421 | 1276 / 1322 | 1251 / 1259 | 1276 / 1420 | 1460 / 1807 |
| DOCX large | 1394 / 1519 | 1482 / 1696 | 1464 / 1521 | 1393 / 1457 | 1482 / 1516 | 1688 / 1878 |

Median / p95 in ms, n = 10 each (p95 of 10 equals the maximum). Stage medians: parsing 1.2–2.1 s (mostly starting the worker
process), PDF probe 100–190 ms, CV extraction 4–125 ms, JD extraction 1 ms (short) / 9 ms (long), matching 1–2 ms / 9–71 ms,
scoring < 1 ms / 7–9 ms, semantic 56–193 ms. App start 0.11 s; very first request 1.5 s; first advisory request 49.2 s (model
load). Concurrency on the 3-page PDF (3 rounds): wall median 1.6 / 2.0 / 3.9 / 7.2 s for 1 / 2 / 4 / 8 requests, request p95
7.8 s at 8, identical scores. Memory: API process 76 → 592 MB after the model loaded; parser process 69–75 MB. Nothing was
optimised.

## 13. Privacy and security findings

0 private strings in 1,330 log records and in the running server's log; 0 temporary files left; hostile file names accepted as
inert names and never echoed; 5,000-character name 400; wrong types 415; size and JD limits 413; 31 pages → unavailable; every
attempt to set versions, model, paths, status or values → 422; no traces or paths in responses; no network use by the model.
Not provided: authentication, rate limiting, per-user isolation, memory limits for the worker on Windows, a global request
timeout. The advisory's personal-data gaps remain release blockers. Local use only.

## 14. Human-review status

512 rows (280 compatibility, 82 challenge, 60 NLI, 90 retrieval): **0 filled**. The parsing manifest's 147 `auto_verified` rows
are automatic checks. Nothing was filled or changed. Protocol for Phase 8: [PHASE8_EVALUATION_PROTOCOL.md](PHASE8_EVALUATION_PROTOCOL.md).

## 15. Component-level error analysis

Ranked by effect ([details](SCORING_ERROR_ANALYSIS.md)): 1 evidence interpretation in matching, 2 evidence source filtering
(hidden text, keyword lists), 3 experience calculation, 4 JD priority classification, 5 condition detection, 6 extra JD
requirements, 7 open decisions for other people's skills, 8 skill normalisation (coverage only); parsing, CV extraction,
aggregation and API showed no error on these data. Phase 8 should start with independent labels, then component 1.

## 16. Proposed Phase 8 targets

Proposed, **none achieved or measurable yet** except the automatic ones:

| Target | Measurable with current data |
|---|---|
| Parsing character accuracy ≥ 99 % | no independent reference text |
| Skill extraction P ≥ 95 %, R ≥ 90 % | no (needs ≈ 460 / 870 labelled skills) |
| Confirmed requirement P ≥ 97 %, R ≥ 92 % | no (≈ 280 / 710) |
| Denial detection P, R ≥ 98 % | no (≈ 190 each) |
| Compatibility findings P ≥ 95 %, R ≥ 90 %, F1 ≥ 92 % | no (280 blank rows) |
| Score MAE ≤ 5, RMSE ≤ 8 vs human rubric | no rubric, no labels (≈ 150 pairs per score) |
| Evidence integrity 100 % | yes, automatically |
| Deterministic repeatability 100 % | yes: 53/53 |
| Semantic score isolation 100 % | yes: 159/159 |
| Unfair score changes 0 | partly: 0/30, needs ≈ 300 pairs for a 1 % bound |

## 17. Automated test results

First run, nothing changed in between: **2,817 passed, 2 skipped** (a duplicate covered elsewhere; Tesseract not installed),
**1 xfailed** (Terraform denial, known gap). ruff: clean; format: 339 files; mypy strict: 133 files, no issues; pip check: no
broken requirements; MiniLM integrity: `ok`; historical regression: 7.2 and 7.3 results reproduced with 0 differences (timings
excluded); runtime configuration verified; running server tested. Freeze records: every earlier record now also lists
`evaluation/tools/freeze.py` (the new profile); `phase7.4-scoring-api` lists nothing else, so no source, configuration, dataset or
model changed in 7.5. New record `phase7.5-final-verification` verifies.

## 18. Modified files

New:
* `evaluation/tools/run_scoring_verification.py`, `evaluation/tools/scoring_verification_cases.py` (synthetic, author-labelled),
  `evaluation/tools/measure_scoring_performance.py`
* `evaluation/benchmarks/scoring_verification_v1/run1/results.json`, `run1/performance.json`
* `evaluation/benchmarks/freeze/phase7.5-final-verification.json`
* `docs/PHASE7_FINAL_REPORT.md`, `docs/SCORING_VALIDATION.md`, `docs/SCORING_ERROR_ANALYSIS.md`,
  `docs/PHASE8_EVALUATION_PROTOCOL.md`, `docs/PHASE8_HANDOVER.md`

Changed: `evaluation/tools/freeze.py` (profile `phase7_5`, additive), `README.md`, `PROJECT_PLAN.md`, `docs/PHASE7_HANDOVER.md`.
No file in `src/`, `config/`, `tests/`, datasets, review sheets or earlier results was changed.

## 19. Known limitations

All data synthetic and author-labelled; no human review; no real CV; no OCR; scores gameable by keyword lists and hidden text;
false confirmations reach the score; mandatory gaps never cap; conditions, locations and permits never evaluated; occupation years
open for several titles; only English; one laptop for timings; no authentication or rate limits; semantic advisory privacy gaps.

## 20. Production readiness

**Not production-ready.** Blockers: no independent validation, gameable job match, false confirmations, advisory privacy gaps,
no authentication or rate limits. Suitable only for local, experimental self-assessment by the CV's owner. No hiring decision,
ranking or rejection may be based on it.

## 21. Phase 8 readiness

Ready to begin: the arithmetic, states, API and isolation are verified and frozen, regression tools exist, the review sheets and
the protocol are prepared, and the errors are ranked. Missing before any target can be measured: reviewers, a score rubric and
consented or anonymised real data.

## 22. Recommended next step

Phase 8, step 1: write the score rubric, recruit at least two independent reviewers, and have them label the 82 challenge rows
and 90 retrieval rows blind to engine output; report agreement before any engine comparison. Only then start on evidence
interpretation in matching.
