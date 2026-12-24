# Step 8.6 report: experience analysis and calculation

24 December 2026. Synthetic data, labels written by the AI assistant, no human review. The figures
show agreement with written conventions, **not** commercial or human-validated accuracy.

## 1. Executive summary

- The engine now works out years of experience itself: overlaps count once, year-only dates give a
  range, and every month has a source in the CV.
- Ten years under the exact job title are now confirmed, also for titles in no list.
- A technology is no longer credited with the length of the whole job, and "started using React in
  2023" is used as a date.
- On the frozen test, correct durations rose from 40.4% to 93.9%, and recall of `confirmed` from 36%
  to 94%, with **no false confirmation**.
- **Four targets were missed** on that test: dates (96.7 of 98), all durations (93.9 of 99), exact
  roles (92.1 of 98) and skills (94.3 of 95). Six faults behind them were fixed afterwards; those
  later figures are regressions, not a new test.
- Weights, formulas, thresholds and binary credit are unchanged.

## 2. Source control status

Branch `phase8-steps-8.3-8.6`. The final state of step 8.5 (205 files) is staged as a checkpoint; the
work of step 8.6 is in the working tree, not staged. **No commit was made and nothing was pushed**: a
commit needs approval.

## 3. Active-policy test issue

The statement of step 8.5 that the suite passed "under the active configuration" was incomplete: only
the extraction version had been changed. With all four active versions many tests failed, because they
describe historical behaviour. Those tests now select their version (`tests/versions.py`), and have
counterparts for the active policy. No historical expectation was removed or weakened.

The work also uncovered a slowness of step 8.4: hostile text took 18 s in the interpretation code. It
takes 1.5 s now, with the same results.

## 4. Architecture

`extraction/dates.py` reads dates. `matching/experience_analysis.py` builds periods with bounds, unites
them, and finds dated use of skills. `matching/experience.py` compares titles, types and limits. The
result is `ExperienceMatch.analysis` and `experience_totals`. Details:
[calculation](EXPERIENCE_CALCULATION.md), [policy](EXPERIENCE_MATCHING_POLICY.md).

## 5. Date extraction

Frozen test 29 of 30 (96.7%); step 8.5 versions 20 of 30. **Target 98 missed** by one text, "1st June
2023 to date". Unclear texts such as `5/12 - 7/12` stay unread.

## 6. Interval calculation

Frozen test 93 of 99 durations (93.9%, **target 99 missed**); mean absolute error 3.1 months, before
28.7. After the fixes 98 of 99.

## 7. Overlapping experience

January 2020 – December 2022 and January 2022 – December 2023 give 48 months, with 12 reported as
overlap. All five reference cases are exact (contained, consecutive, gap, three jobs at once). Part-time
work counts in calendar months; no full-time equivalent is invented.

## 8. Role-specific experience

Frozen test 35 of 38 durations (92.1%, **target 98 missed**), all three misses from one CV in which three
jobs stood without duties. All 20 confirmations were right (21 expected). All ten occupations of the
request, plus one in no list, are tested with ten years under the exact title.

## 9. Skill-specific experience

Frozen test 33 of 35 (94.3%, **target 95 missed**). All 10 confirmations were right (12 expected). A
mention inside a job gives 0 documented months and the job only as an upper bound.

## 10. Experience types

44 of 45 records (97.8%, target met). The wording of the requirement decides which types count. The test
exposed that "2 years of volunteering experience" also counted paid work; fixed.

## 11. Duration limits

99 of 99 read correctly. 35, 36 and 37 months, "more than", "between", "up to" and "no more than" are
covered by tests. Required, documented and missing months are reported separately.

## 12. New frozen test

`experience_v1/test`: 30 date texts, 30 CVs, 99 requirements; frozen as `phase8.6-before-test-split`,
run once. Full tables and every error: [EXPERIENCE_EVALUATION.md](EXPERIENCE_EVALUATION.md).

## 13. Baseline comparison

| Setup (frozen test) | Durations | MAE months | Precision / recall of `confirmed` | False confirmations | False downgrades |
|---|---|---|---|---|---|
| A: step 8.5 versions | 40.4 | 28.7 | 90.0 / 36.0 | 2 | 32 |
| B: new matching, same extracted records | 83.8 | 6.7 | 100 / 82.0 | 0 | 9 |
| New: both | 93.9 | 3.1 | 100 / 94.0 | 0 | 3 |
| C: new matching, reference records | 93.9 | 3.1 | 100 / 94.0 | 0 | 3 |

C uses labelled periods, types and limits, but the labels hold no titles, so it could not repair the lost
job. It is therefore not a full upper limit.

## 14. Remaining problems

| Problem | Effect | Planned |
|---|---|---|
| "Docker (since May 2021), Java (…)": a month name leaves the following skills of the line unclassified | stays open | 8.7A |
| "Received weekly reports from Tableau" | `partial`, no credit | 8.7A |
| "AutoCAD draughtsman until 2016" in a summary (C044) | stays open | 8.7A |
| Jobs with the dates **above** the title and no duties, or employer, title, dates and place on four lines | the date of the next job is lost, so its months are missing | 8.7 |
| A skill the taxonomy does not know ("Revit") is read as a field of work | stays open, although a certain shortfall may be known | taxonomy |
| A CV judged "not fully read" reports a certain shortfall as open | on purpose | – |
| Conditions, headings, paragraphs, compound lists, grouping, education, certificates, position-based ids | as in step 8.5 | 8.7A, [list](PHASE8_7_HANDOVER.md) |

## 15. Impact on the Job Match Score

Frozen test, 30 CVs, step 8.5 versions against new: 11 CVs get a value that had none, 4 rise, none falls,
5 stay the same, 1 loses its value because the CV contradicts itself, and 9 have none either way. The mean
of the values shown moves from 52.1 to 63.2, over different sets of CVs. The known inflated case FC-08
falls from 100 to 57.1.

The denominator problem is unchanged and belongs to step 8.8: an open requirement leaves the calculation,
so a value can still look better than the evidence. This step reduces how often that happens, not the
mechanism.

## 16. Coverage and abstention

| | Step 8.5 | New (frozen test) |
|---|---|---|
| CVs with a value | 10 of 30 | 20 of 30 |
| Mean coverage | 0.32 | 0.58 |
| Mean width of the bounds | 70 points | 43 points |
| Mandatory requirements confirmed / unsatisfied / open | 15 / 13 / 55 | 32 / 20 / 31 |

## 17. Evidence integrity

278 of 278 evidence spans match the CV; 96 of 96 periods have a source; two runs give the same result.
Hidden and copied text gives no months.

## 18. Fairness

Synthetic pairs, a handful of texts; they can show a difference, not prove fairness.

- 48 months as employee, freelancer, part-timer, contractor or in two jobs at once: the same result.
- A two-year gap, an earlier career in teaching, an unknown, famous or family employer: the same result.
- Interns and personal projects now get credit for dated use of a skill (76.9 → 81.3). Academic projects
  and undated work stay at 76.9: open, not failed.

## 19. Performance

i5-1135G7, 16 GB, CPU only. Medians, old and new alternating.

| | Step 8.5 | New |
|---|---|---|
| Matching, 1 job in the CV | 3.6 ms | 7.8 ms |
| Matching, 5 jobs | 7.3 ms | 13.4 ms |
| Matching, 15 jobs | 15.4 ms | 26.1 ms |
| Whole request, 2 jobs | 1,985 ms | 2,128 ms |
| Whole request, 8 jobs | 2,118 ms | 2,042 ms |

60 runs per matching row, 8 per request row. Matching takes about twice as long, which is lost in the
noise of a request; most of a request is the parser process. One very long line cannot slow the new code
beyond linear growth (tested).

## 20. API verification

A real server on 127.0.0.1, three setups (active with MiniLM, active without any model, step 8.5
versions):

- the separate endpoints return the same scores as the combined one; a repeated request is identical;
- experience months reach the score (126 of 120 months for ten years as a Civil Engineer; `ambiguous`
  with the old versions);
- the compatibility result is the same with old and new versions;
- the advisory changes no score; without a model it reports `unavailable` and the scores are the same;
- `/health/ready` shows the versions; matching 1.4.0 with scoring 2.4.0 refuses to start.

One parse and one CV extraction per request are checked by the automated API tests. All servers were
stopped.

## 21. Configuration versions

Active in `.env`: extraction 1.2.0, matching 1.4.0, compatibility 1.1.0, scoring 2.5.0. Code defaults
unchanged. Rollback: 1.1.0, 1.3.0, 2.4.0. Tests compare the files: scoring 2.5.0 differs from 2.4.0 only
in the accepted matching version.

## 22. Automated tests

Complete suite on the final code, once per configuration:

| Part | Historical | Active |
|---|---|---|
| API | 106 | 106 |
| Compatibility, parsing | 674 | 674 |
| Eligibility, interpretation, reliability | 370 | 370 |
| Extraction, regression, unit | 1,525 | 1,525 |
| Matching, experience (119 new) | 394 | 394 |
| Semantic, with the real MiniLM model | 199 | 199 |
| Security | 52 | 51, then 52 |
| **Passed** | **3,320** | **3,320** |

Four tests are skipped and one is an expected failure, as before (two of the skips are new: an unlisted
title is read as a title only after "as a"). In the active run one security test with a time limit
(`test_cv_extraction_is_bounded[slashes]`) took 3.9 s of 3 s while benchmarks used the processor. The
input takes the same time with extraction 1.0.0 and 1.2.0; run alone, the security tests pass.

Also run: `ruff check`, `ruff format --check`, strict `mypy` (131 files), `pip check`, the integrity check of
the model files, and the benchmarks of steps 4 to 8.5 on the final code.

## 23. Modified files

- New: `matching/experience_analysis.py`; three configuration files; `experience_v1`; tools
  `run_experience_evaluation.py`, `run_experience_checks.py`, `run_step86_benchmarks.py`; tests
  `tests/experience/`, `tests/versions.py`; six documents.
- Changed source: `extraction/` (`dates`, `durations`, `employment`, `segments`, `jd_statements`,
  `cv_extractor`, `config`, `service`), `matching/` (`experience`, `engine`, `config`, `interpretation`),
  `domain/matching.py`, `interfaces/matching.py`. New behaviour is switched on by the new versions only.
- Changed tests: only the selection of versions, and counterparts for the active policy.

## 24. Resume Strength proposal

[RESUME_STRENGTH_ARCHITECTURE.md](RESUME_STRENGTH_ARCHITECTURE.md): a third, separate score with
provisional weights of 30, 25, 20, 15 and 10%. Three public pages were read for functionality only;
nothing was copied. **Not implemented.**

## 25. Roadmap

8.7 layout and parser; 8.7A extraction problems left from 8.5; 8.8 denominator; 9.1A–9.1E Resume Strength;
then human validation and calibration of all three scores ([PROJECT_PLAN.md](../PROJECT_PLAN.md)).

## 26. Human review

Postponed. The 512 rows, workbooks, packages, rubrics and labels are unchanged. No reviewer was simulated.

## 27. Production readiness

**Not ready for production.** No human-validated accuracy, uncalibrated scores, small synthetic tests, known
extraction gaps. Suitable for local, explained use with a person deciding.

## 28. Readiness for step 8.7

Ready to start; not started. [Handover](PHASE8_7_HANDOVER.md).
