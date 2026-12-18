# Phase 7.3: job match score

The score works from text to number. Description: [JOB_MATCH_SCORING.md](JOB_MATCH_SCORING.md).

**Two things must not be confused.** The arithmetic is checked against numbers calculated by hand. Whether the matching decisions that go
into it are right is another question, and the answer is: not reliably enough. All cases, labels and the engine have the same author, all
cases were known before, and nobody has judged a score. Nothing here is an accuracy.

The policy was fixed before the first run and not changed after it. Raw results:
[job_match_score_v1/run1](../evaluation/benchmarks/job_match_score_v1/run1/results.json), made with
`python -m evaluation.tools.run_job_match_scoring`.

## Reference cases

The expected numbers were written from the weights before the first run ([tests](../tests/matching/test_job_match_score.py)). All cases but P start
from text and go through extraction and matching.

| Reference test | Expected result | Actual result | Status |
|---|---|---|---|
| A all satisfied | 100 | 100 | passed |
| B all unsatisfied | 0 | 0 | passed |
| C mixed: 0.5 / 0.8 | 62.5 | 62.5 | passed |
| D no education: 0.5 / 0.7 | 71.43 | 71.43 | passed |
| E no certification: 0.5 / 0.9 | 55.56 | 55.56 | passed |
| F Python twice, Java once | 50 | 50 | passed |
| G Python with years, Java: 0.3 / 0.7 | 42.86 | 42.86 | passed |
| H independent skill and experience: 0.4 / 0.7 | 57.14 | 57.14 | passed |
| I 24 of 48 months, binary: 0.4 / 0.7 | 57.14, mandatory gap | same | passed |
| J length of use unknown | 100, coverage 57.1 %, bounds 57.14 to 100 | same | passed |
| K required met, preferred not; the reverse | 66.67; 33.33 | same | passed |
| L optional, not required | 100, no gap | same | passed |
| M "and" with one missing; N "or" with one present | 50; 50 | same | passed |
| O two of three reached; missed | 50; 50 | same | passed |
| P nested, outer "or"; outer "and" | 50; 0 | same | passed |
| Q unknown condition | 100, coverage 50 %, bounds 50 to 100 | same | passed |
| R stated and denied; only denied | 50, marked as contradicted | same | passed |
| S part of the CV unread | 100, coverage 50 %, bounds 50 to 100 | same | passed |
| T no job description | `not_applicable`, no value | same | passed |
| U no usable requirement | `insufficient_information`, no value | same | passed |
| V everything open | no value, bounds 0 to 100 | same | passed |
| W semantic advisory mode on and off | identical results | identical | passed |

W uses a stand-in for the model for which every text is identical to every other one. The real model was not loaded.

## The 225 known job and CV pairs (`matching_v1`)

| | Result |
|---|---|
| Status | 198 incomplete, 27 without a number (18 of them have an unread part by design) |
| Score | 0 to 86.1, median 37.4, mean 38.7 |
| Coverage | 0 to 99 %, median 71 % |
| Bounds | for all 225; median width 28.7 points |
| Units per job | 10 to 14 |
| Credit | 661 × 1, 997 × 0, 1,011 open |
| Open because | partial 593, insufficient information 348, ambiguous 27, confirmed but more was asked 27, others 16 |
| Merged statements | 474 artifacts of extraction, 2 implied |
| Required units | 477 confirmed, 779 unsatisfied (139 with too few months), 493 open |
| 80 points or more with an unmet requirement | 2 jobs |

The pairs were built to cover every status, so the scores are low. They say nothing about real applicants.

## Comparison with the author's labels

The same policy with the labelled decisions, for the jobs in which both have a score. *Structured* is matching on labelled profiles;
*text* adds extraction; PDF and DOCX add parsing.

| Diagnostic dataset | Score difference (mean absolute / largest / mean signed) | Overestimation | Underestimation | Limitations |
|---|---|---|---|---|
| `matching_v1`, structured | 0.89 / 20.8 / +0.89 | 30 of 200 | 0 | same author; exposed |
| `matching_v1`, text | 1.84 / 13.4 / +0.36 | 109 of 198 | 81 | 7 jobs have a score only with the labels |
| `matching_v1`, PDF and DOCX | the same as text | 109 | 81 | clean synthetic files |
| Step 4.1 reliability (222 statements) | 2.35 / 25.0 / +1.92 | 161 of 493 | 18 | 500 random jobs of 10 statements; used to develop the rules |
| Step 4.2 challenge (82) | 5.50 / 32.1 / +4.23 | 190 of 353 | 43 | same construction; few cases, drawn repeatedly |
| Step 8.1 NLI pairs (216) | 10.17 / 55.2 / −2.33 | 144 of 364 | 149 | same construction; more labels are "open" |

Causes in `matching_v1`:

* **No false confirmation and no missed one.** Correcting them changes nothing here. The rules were built and checked with this data
  set, so it cannot show the main weakness.
* 75 decisions say "not enough information" or "related" where the label says "not evidenced". The first are mostly skills that somebody
  else used: open instead of 0, so the score is higher. They cause the whole difference in the structured case.
* Extraction alone (all decisions corrected): mean absolute 1.31, largest 7.2. 193 priorities differ. 174 of them are
  statements like "Minimum 4 years …" or "At least two of …" under *Nice to have*, which the extraction reads as required. The other 19 are "No
  prior experience required". 47 extra requirements were extracted, such as "customer support" inside a sentence.

## Influence of false confirmations

| | Challenge | NLI pairs |
|---|---|---|
| Confirmed by matching | 41 | 85 |
| Of these not accepted by the label | 8 (19.5 %) | 22 (25.9 %) |
| Left open by the score's own safeguards | 1 | 1 |
| Still with full credit | 7 | 21 |

**The score does not repair matching.** One false confirmation among five equal required skills is worth 20 points inside its category.
Examples that still earn full credit: "Received weekly Tableau reports", "My cloud experience stops short of Azure". A test records both, so a
change will be noticed. No credit, as they should: "Worked alongside Kubernetes developers", a beginner for "advanced", "Currently
learning Docker", a degree in progress, "Managed to avoid React entirely", three months for three years.

On the NLI pairs the mean is too low in spite of that, because other satisfied requirements were missed or left open. Errors
that cancel out do not make a score right.

## Binary or proportional months

React (present) and 3 years of Python, both required:

| Documented months | Binary (default) | Proportional | Required units unmet |
|---|---|---|---|
| 3 of 36 | 57.14 | 60.71 | 1 |
| 12 | 57.14 | 71.43 | 1 |
| 24 | 57.14 | 85.71 | 1 |
| 35 | 57.14 | 98.81 | 1 |
| 36 | 100 | 100 | 0 |

On the 225 pairs, proportional changes 76 scores, by 7.4 points on average over all jobs and by 34.7 at most. Binary is easy to read and harsh just below
the minimum. Proportional is smoother and can look almost perfect although a mandatory minimum is not met. No data says which is better.

## Sensitivity (225 pairs, changed policies)

| Change | Mean absolute change | Largest | Jobs with a score (default 198) |
|---|---|---|---|
| One category weight ± 20 % | 0.5 to 2.8 | 7.9 | 194 to 200 |
| Equal category weights | 9.6 | 26.6 | 204 |
| Preferred counts 0.25 or 0.75 | 1.2 to 1.7 | 8.2 | 196 to 197 |
| Unspecified counts 0.25 or 0.75 | 0.8 to 0.9 | 4.1 | 194 to 200 |
| Group members share credit | 2.8 | 12.3 | 194 |
| Repetitions counted | 5.6 | 20.6 | 202 |
| Open counts as 0 | 10.1 | 34.2 | 225 |
| Open counts as 1 | 15.6 | 38.1 | 225 |
| Minimum coverage 25 %, 75 %, 90 % | 0 | 0 | 210, 95, 25 |
| Without safeguards for conditions or levels | 0 | 0 | 198 |

What is open matters more than any weight. The last row means that this data set has no such statements; it does not show that the safeguards
are useless. The defaults were kept.

## Performance

Scoring alone, 100 runs, one computer. Extraction and matching are not included.

| Benchmark | Requirement count | Scoring units | Median time | Maximum time |
|---|---|---|---|---|
| Skills, years, repetitions | 10 | 7 | 0.96 ms | 1.13 ms |
| | 26 | 16 | 2.23 ms | 2.91 ms |
| | 50 | 31 | 4.51 ms | 11.19 ms |
| | 100 | 61 | 10.95 ms | 32.61 ms |
| 24 "or" groups and repetitions | 51 | 22 | 4.34 ms | 11.50 ms |
| 49 "or" groups and repetitions | 101 | 42 | 10.74 ms | 26.66 ms |

Peak memory is below 0.5 MiB. Requirements are compared pair by pair if they share a subject; much larger inputs were not measured.

## Checks

* Full test suite: 2,755 passed, 2 skipped, 1 expected failure (2,606 before; 149 new). Ruff, strict mypy and `pip check` without findings.
* Compatibility: all 106 known documents give the same result as the saved 7.2 run, and the same under policy 2.2.0.
* Invariants on 40 random jobs: same result for the same input, for another order, for a repeated statement, for repeated evidence, and for another
  name, age, marital status, nationality and hobby. One more satisfied requirement and more documented months never lowered a score.

## Found while building

* The skill inside "4 years of Python preferred" turned a separate "Python is required" into an ambiguous one and removed it from the
  mandatory summary. Statements are now cleaned up one by one first.
* "3+ years of Python or Java", where no length of time was extracted, disappeared in "Python". What the report does not show is now part of
  the identity.
* The skill in "2 years of Go" was credited from the total length of employment. It stays open now.

## Before a release

Better precision of confirmations, human review of the 512 prepared rows (all still empty), consented real CVs, and new cases from another
author. Until then the number is for experiments only.
