# Step 8.5 report: job description extraction and CV extraction corrections

2026-12-24. All data is synthetic and was written and labelled by the author of the rules (an AI
assistant). **Nothing here is human-reviewed, independent or commercial accuracy.**

## 1. Executive summary

* Extraction configuration **1.1.0** is active in `.env`. Matching (1.3.0), compatibility (1.1.0),
  scoring (2.4.0), weights, credits and formulas are unchanged. No model was added.
* On the new frozen test split, requirement F1 rose from 72.9% to **95.6%**. Requirements missing
  from the score fell from 102 to 14 of 296, and the mean score error against the labels from 18.3 to 6.2 points.
* **Six targets were missed:** priority, condition recall (40%), groups, sections, education and
  certificates.
* The largest remaining risk is a condition that is not recognised: the requirement is then treated
  as unconditional.
* One mistake from step 8.4 was found and repaired (section 26).

## 2. Root causes

| Cause in 1.0.0 | Effect |
|---|---|
| Few known headings; Markdown, numbering and wrapped lines not understood | whole job descriptions read as nothing (software engineering: F1 0.0) |
| Requirement found by skill name, not by statement | qualifier, priority and condition of the statement lost |
| No model of conditions | conditional requirements treated as unconditional (0 of 10 found) |
| Flat groups | "Docker and either AWS or Azure" not representable |
| Unread text not reported | coverage looked complete while text was missing |
| CV: level wordings, subject-first degrees and exam wording not read | supported skills and degrees not credited; a passed exam counted as the certificate |

## 3. Job description sections

Headings with Markdown, numbering, colons and inline labels are read; company, benefits, application
and equal-opportunity text asks for nothing. Section F1 75.8% → 82.9%, target 95% **not met**.
Seven headings were unknown ("Extras", "Could-haves", "Advantages" and similar).

## 4. Requirement extraction

Precision 82.2% → 95.9%, recall 65.5% → 95.3%, F1 72.9% → 95.6%: met. Correct in every labelled field:
45.3% → 83.8%. Rules: [JD_EXTRACTION_ACCURACY.md](JD_EXTRACTION_ACCURACY.md).

## 5. Priority

Correct 81.4% → 91.5%; macro-F1 77.2% → 88.3%: **not met**. Six of the 12 errors are preferred items
under an unknown heading, reported as `unspecified`.

## 6. Negation

Requirements labelled "not required" and recognised as such: 5 of 8 → 10 of 11 (of those found). One was read as
required. "Assembly language is of no importance to us" was also read as a requirement.

## 7. Conditions

Found 0 of 10 → 4 of 10, all four correct. Precision is met on only four cases; recall is **not met**.
Conditions stay unresolved until the caller decides them through `applicability`.

## 8. Groups

F1 58.8% → 92.7% (19 right, 1 extra, 2 missed): **not met**. Nested groups and "at least two of" work.

## 9. Lengths of experience

22 of 22 correct among the requirements found (1.0.0: 7 of 7, with most lengths missed): met.

## 10. Skill normalisation

80 of 80: met. The taxonomy is unchanged. Unknown skills are kept as text and never invented.

## 11. CV proficiency

Skill levels 7 of 27 → 26 of 27 (96.3%): met. Levels are kept as written and never become numbers.

## 12. Education and certificates

Education F1 53.3% → 86.7%, certificates 47.6% → 87.0%: both **not met**. Three certificates were
missed; none was invented. A passed exam is no longer the certificate. Rules:
[CV_EXTRACTION_CORRECTIONS.md](CV_EXTRACTION_CORRECTIONS.md).

## 13. Completeness

Every statement is extracted, partly extracted, ambiguous, unsupported or not evaluated. All 7 missed
requirements were reported as open (1.0.0: 0 of 51). While text is unread, the score is `incomplete` and has no bounds.

## 14. Baseline against corrected

| Measure (test split) | 1.0.0 | 1.1.0 | Target | Met |
|---|---|---|---|---|
| Requirement P / R / F1 | 82.2 / 65.5 / 72.9 | 95.9 / 95.3 / 95.6 | 95 | yes |
| Priority macro-F1 | 77.2 | 88.3 | 95 | **no** |
| Conditions P / R | – / 0 | 100 / 40 | 95 | P yes (n = 4), R **no** |
| Groups | 58.8 | 92.7 | 95 | **no** |
| Lengths | 100 (7) | 100 (22) | 98 | yes |
| Normalisation | 100 | 100 | 98 | yes |
| CV skill levels | 25.9 | 96.3 | 95 | yes |
| Education F1 | 53.3 | 86.7 | 95 | **no** |
| Certificate F1 | 47.6 | 87.0 | 95 | **no** |
| Section F1 | 75.8 | 82.9 | 95 | **no** |
| Evidence spans, repeatability | 100 | 100 | 100 | yes |

Every "met" is a point value. Where a target row has an interval, its lower end is below the target.

## 15. New frozen test

20 job descriptions and 10 CVs in ten occupations, run once after `phase8.5-before-test-split`. These
first results are the ones reported. Three rules were changed afterwards because of *older* benchmarks,
none because of this split; two reruns gave the same figures and are not held-out results. Dev and
val stand at 100%, which shows how closely the rules fit known wording. Expect less on real text.
Details: [EXTRACTION_EVALUATION_V2.md](EXTRACTION_EVALUATION_V2.md).

## 16. Remaining errors

Conditions ("whenever …", "should you …", "for front-end projects"); unknown preferred headings;
paragraphs without headings; "Working towards a Diploma"; subject before "Bachelor of Engineering";
certificates in sentences. Not fixed, because the split is now exposed.

## 17. End-to-end matching

40 test pairs, compared with matching on the labels: same status 62.8% → 94.6%; confirmed precision 86.7% → 93.5%,
recall 67.5% → 93.5%; false confirmations 5 → 1; confirmations of something nobody asked for 3 → 4; same
mandatory summary 8 → 22 of 40.

## 18. Score impact

Mean difference from the labels 18.3 → 6.2 points; within one point 9 of 32 → 19 of 35. The
**largest** difference grew from 48.4 to 57.1: one missed "Word" in "Excel, Word and Outlook".
No systematic direction (8 higher, 8 lower).

## 19. Coverage and abstention

Mean coverage 0.82 → 0.78 (labels: 0.72). It falls because open requirements are now listed instead of
missing. The score is available exactly when the labels give one in 36 of 40 pairs (before: 33).

## 20. Manipulation and interpretation regressions

* With extraction 1.0.0, the step 8.4 results reproduce value for value.
* Manipulation: inflation from hidden, copied, keyword and repeated text stays 0. No change.
* Interpretation test split (exposed, and the source of this step's gaps, so not evidence of
  general accuracy): accuracy 64.8% → 79.6%, false confirmations 49 → 42. Eight labelled "passed the
  examination" cases are now `ambiguous` on purpose.
* Three regressions of 1.1.0 were found here and fixed with tests: "cannot consider applicants
  without Python", "Bonus points for", and a degree "left after second year" counted as completed.

## 21. Fairness

Requirement F1 improved in all ten occupations (85.7% to 100%; two texts each). One set of facts written in
15 ways gives one score with 1.1.0; with 1.0.0 one degree format lost 3.3 points. No personal
characteristic, institution rank or employer name is used. Few, easy, synthetic texts: this is no proof of fairness.

## 22. API verification

Running server on 127.0.0.1 with the active `.env`, synthetic PDF and DOCX:

* separate and combined endpoints agree; the job description does not affect compatibility;
* empty applicability changes nothing; a valid id moved the score from none to 73.3; an unknown id or one
  without a condition gives 422 with an explanation;
* real MiniLM (`advisory`): completed, scores identical. Without the model: scores identical;
* `/health/ready` names the extraction version; an unknown version stops the start.

## 23. Configuration versions

Extraction 1.1.0 (new, `.env`), matching 1.3.0, compatibility 1.1.0, scoring 2.4.0. Code defaults are
unchanged. Rollback: `ATS_EXTRACTION_CONFIG_VERSION=1.0.0`; verified.

## 24. Performance

Median of 10 runs, CPU only, milliseconds, 1.0.0 → 1.1.0:

| Case | Parsing | Job extraction | CV extraction | Matching | Full request |
|---|---|---|---|---|---|
| small CV, 3 requirements | 1287 → 1222 | 1.0 → 3.6 | 6.6 → 13.4 | 1.8 → 3.0 | 1415 → 1498 |
| medium CV, 10 | 1312 → 1286 | 1.7 → 2.7 | 12.7 → 12.9 | 4.3 → 4.3 | 1556 → 1551 |
| large CV, 25 | 1680 → 1636 | 5.1 → 6.2 | 40.1 → 27.2 | 10.6 → 10.7 | 1956 → 1930 |
| large CV, 3 | 1535 → 1687 | 0.8 → 2.6 | 24.6 → 39.6 | 2.3 → 2.6 | 1862 → 1965 |
| small CV, 25 | 1232 → 1495 | 4.3 → 9.0 | 5.7 → 7.4 | 4.8 → 5.4 | 1506 → 1684 |

Parsing in its isolated process dominates, and it is the same code in both versions: its differences
(up to 260 ms) are noise of this machine and explain most of the full-request differences. Reading the
job description costs 1 to 5 ms more. CV extraction moved in both directions (-13 to +15 ms). A single 24,000-character line takes about 3 s.

## 25. Automated tests

| Run on the final code | Result |
|---|---|
| Full suite, code defaults | 3,199 passed, 2 skipped, 1 expected failure |
| Full suite with extraction 1.1.0 | 3,193 passed, **6 failed**, 2 skipped, 1 expected failure |
| Security tests (included above) | 52 passed in both |
| ruff check, ruff format, strict mypy, pip check, MiniLM files | clean |

The six failures are tests that state 1.0.0 behaviour. They were left as they are, since they
protect the rollback version: the default version in `/health/ready`; a degree field that 1.1.0 now reads
right; a passed exam that is now `ambiguous`; and three statements that are still not credited, or still
refused, for another reason text.

## 26. Modified files

* New: `config/extraction/v1.1.0.yaml`, `extraction/jd_statements.py`, `extraction/cv_corrections.py`,
  `evaluation/datasets/extraction_v2/`, four tools, two test files, five documents.
* Changed: `extraction/` (config, service, readers), `domain/job.py`, `domain/cv.py`, `scoring/job_match.py`
  and `scoring/service.py` (completeness and applicability checks, no arithmetic), API routes, `.env`, `.env.example`, documents.
* **Repaired:** in step 8.4 two historical files, `matching_v1/dev` and `val/results.json`, had been
  overwritten by a benchmark run without a label. They were restored from git and are unchanged against the commit.

## 27. Human review

Not done, not simulated. The 512 rows, workbooks, pilot packages and rubrics are untouched.

## 28. Production readiness

**Not ready for hiring decisions.** Suitable for local, supervised trials where a person reads the
evidence. Missing: human-reviewed accuracy, calibration, condition recall, real job descriptions.

## 29. Readiness for step 8.6

Ready to start; not started. Requirement extraction is good enough to work on durations. Open items:
[PHASE8_6_HANDOVER.md](PHASE8_6_HANDOVER.md).
