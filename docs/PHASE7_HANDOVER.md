# Handover to Phase 7 (scores)

**Step 7.1 is done**: policy, arithmetic, result models, eligibility, units ([architecture](SCORING_ARCHITECTURE.md),
[mathematics](SCORING_MATHEMATICS.md), [configuration](SCORING_CONFIGURATION.md)). **Step 7.2 is done**: the compatibility score
([description](ATS_COMPATIBILITY_SCORING.md), [report](PHASE7_2_REPORT.md)). **Step 7.3 is done**: the job match score
([description](JOB_MATCH_SCORING.md), [report](PHASE7_3_REPORT.md)). **Step 7.4 is done**: the scoring endpoints
([API](SCORING_API.md), [report](PHASE7_4_REPORT.md), [ADR-0020](adr/0020-scoring-api.md)). **Step 7.5 is done**: final verification ([report](PHASE7_FINAL_REPORT.md),
[validation](SCORING_VALIDATION.md)); Phase 8 starts from [PHASE8_HANDOVER.md](PHASE8_HANDOVER.md).
The two scores stay apart.

| | ATS compatibility score | Job match score |
|---|---|---|
| Input | `ATSCompatibilityReport` | `scoring_report()` of the matching report (unchanged) |
| Job description | never | required |
| Interface | `ATSCompatibilityScorer.score(report, policy)` in [interfaces/scoring.py](../src/ats_engine/interfaces/scoring.py) | `JobMatchScorer.score(job, report, policy)` |

Eligibility comes from `scoring_input(report)`, a plain function: no web request, no file access, no model.

## Rules for using the findings

0. **Use `eligible`, `needs_policy` and `excluded`.** Only root causes in `eligible` may cost anything without a further
   decision. `needs_policy` (warnings, portability risks, possible consequences of another issue) needs its own configured and
   validated policy. `excluded` never costs anything.
1. **Deduct per `issues` entry, never per rule.** The rules of one issue share one cause. A scan touches many rules and is
   still one problem.
2. **`unknown` and `not_evaluated` are neither credit nor deduction.** Show them as coverage next to the score.
3. **Leave `not_applicable` out of every total.** A CV without tables is not better or worse for it.
4. **No score when `analysis_status` is `unavailable`.** Return `empty_score(…, ScoreStatus.UNAVAILABLE, …)`.
5. With `incomplete`, show which part was not checked. Say "incomplete assessment" instead of a final number if pages were not
   read. A page with a photo or a chart makes a report incomplete and costs nothing.
   `complete` means that every rule could work, not that everything was checked. Show `coverage.unsupported` and
   `passed_with_open_checks` as well: a pass is never proof.
6. `warning` is a risk and `fail` is an observed problem. They should not cost the same.
7. Every deduction cites the rule, its version and the evidence.
8. No match status, skill or experience may enter this score, and no finding here may enter the job match score.

## Step 7.2: compatibility (done)

`CompatibilityScorer().score(report, load_scoring_policy(dir, POLICY_VERSION))`, policy 2.1.0. What was decided is in
[ADR-0018](adr/0018-compatibility-score-by-root-cause.md): one fixed criterion per root cause, credit 1 or 0, warnings stay open, no
number for a scan without OCR.

## Step 7.3: job match (done)

`JobMatchScorer().score(job_extraction_result, report, load_scoring_policy(dir, JOB_POLICY_VERSION))`, policy 2.2.0. The first argument is
the complete `JobExtractionResult`, because its status and warnings decide whether bounds are possible. What was decided is in
[ADR-0019](adr/0019-job-match-credit-and-merging.md).

## Step 7.4: the API (done)

`ScoringService` in [scoring/service.py](../src/ats_engine/scoring/service.py) behind `POST /api/v1/scoring/compatibility`, `/job-match`
and `/analyze`. What the list of step 7.3 asked for, and where it is:

1. Policy 2.2.0 is loaded at start by `load_api_policy`; start-up fails on 1.0.0, 2.0.0, 2.1.0 or uncovered matching or compatibility
   versions. `/health/ready` shows 2.2.0 instead of the placeholder.
2. Every score is a whole `ScoreResult`, next to `calibration`, `document` and `limitations`.
3. Two separate results; `contains_combined_score: false`.
4. Responses carry all contributions (15 to 26 KB on the examples). Logs carry neither CV nor job description text.
5. `applicability` is a form field (JSON object, known ids only).
6. Wrong versions stop start-up instead of reaching a request.
7. Known false confirmations still get full credit. Every response says the numbers are uncalibrated; nothing stronger was done.

Work of its own, not part of 7.4: "Minimum 4 years …" under *Nice to have* is extracted as required (174 of 3,528 known requirements).

## Decisions that Phase 7 has to make

* Whether the price of a compatibility failure may go on depending on the number of neighbours in its category. Needs human review.
* Whether warnings should ever count. Today they leave their criterion open. On the 29 Phase 6.1 files, 2 of 6 warnings were false.

## Known weaknesses that would reach the score

| Weakness | Effect |
|---|---|
| Mixed columns stored line by line, lost ligatures | no deduction although there is a problem; listed in `open_checks` |
| Large slanted background text (a stamp) | a false warning for mixed columns; not eligible |
| A picture just below a quarter of the page | GRA-001 passes; the picture is only named in `coverage.unsupported` |
| A picture page with rows of words, such as a certificate or a word list | counts as a scan, also if it does not matter for the CV |
| Severities and thresholds are the author's choice | differences between two scores have no proven meaning |
| No human-reviewed label and no real CV | the score cannot be called accurate |

## Before any release

Human review of `compatibility_review_v1` (280 rows) and of the 232 Phase 5 rows, consented real CVs, a new held-out
split made by someone else, OCR measurements, a memory limit on Windows, authentication and rate limits.
