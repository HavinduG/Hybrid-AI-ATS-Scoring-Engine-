# Matching accuracy evaluation (step 8.4)

**All data is synthetic and labelled by the author (Claude) under
[HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md). No figure here is human-reviewed,
independent or commercial accuracy.** Before = matching 1.2.0 / scoring 2.3.0; after = matching
1.3.0 / scoring 2.4.0, on identical bytes through the real API (PDF and DOCX alternate).

* Cases: `evaluation/tools/interpretation_cases.py` (dev 586, validation 586, test 602; 8
  occupations, 3 profiles, 32 skill families, 8 education, 6 certification and 5 responsibility
  kinds). The test split has its own templates; it does not reuse dev wording with renamed skills.
* Runner: `evaluation/tools/run_interpretation_evaluation.py <split> --out <name>`.
* Results: `evaluation/benchmarks/interpretation_v1/<split>/final/results.json` (never replaced).
* Freeze before the test run: `evaluation/benchmarks/freeze/phase8.4-before-test-split.json`
  (970 files: code, configs, case generator, runner, tests). The test split was run **once**, after it.
* Intervals: Wilson 95%.

## 1. Headline (after)

| Metric | Target | Dev | Validation | **Frozen test** |
|---|---|---|---|---|
| Confirmed precision | ≥97% | 249/249 = 100% | 242/242 = 100% | **202/251 = 80.5% [75.1, 84.9]** |
| Confirmed recall | ≥92% | 249/250 = 99.6% | 242/250 = 96.8% | **202/266 = 75.9% [70.5, 80.7]** |
| Confirmed F1 | ≥94% | 99.8% | 98.4% | **78.1%** |
| Status macro-F1 | ≥90% | 99.96% | 98.8% | **50.3%** |
| Accuracy | – | 585/586 | 578/586 | **390/602 = 64.8% [60.9, 68.5]** |
| Denial precision | ≥98% | 48/48 | 48/48 | **32/80 = 40.0%** |
| Denial recall | ≥98% | 48/48 | 48/48 | **32/48 = 66.7%** |
| False confirmations | – | 0 | 0 | **49** (before: 115) |
| False downgrades | – | 1 | 8 | **64** (before: 64) |
| Abstention (insufficient/ambiguous) | – | 14.9% | 16.0% | 23.8% (gold 14.3%) |
| Evidence validity | 100% | 100% | 100% | **100%** (0 invalid spans) |
| Determinism | 100% | 100% | 100% | **602/602** |
| Semantic isolation (real MiniLM) | 100% | 40/40 | 40/40 | **41/41** |

**The frozen test misses every accuracy target.** The result is kept as recorded; nothing was
tuned on it. Dev and validation are not evidence of accuracy: dev was used to build the rules,
and validation was used once to find gaps (run 1: accuracy 0.8396, macro-F1 0.886, confirmed
precision 0.883, 30 false confirmations, 24 false downgrades), after which general fixes were
made (passive "was sent/copied", "X, however, is not something I have used", lapsed
certifications, "helped X prepare", "supervised ... who", field after "in"). The final
validation figure is therefore optimistic too.

## 2. Before → after on the frozen test

| | Before (1.2.0) | After (1.3.0) |
|---|---|---|
| Accuracy | 316/602 = 52.5% | 390/602 = 64.8% |
| Confirmed precision | 202/317 = 63.7% | 202/251 = 80.5% |
| Confirmed recall | 202/266 = 75.9% | 202/266 = 75.9% |
| Macro-F1 | 37.0% | 50.3% |
| False confirmations | 115 | 49 |
| False downgrades | 64 | 64 (no new one) |

## 3. Per status (frozen test, after)

| Status | P | R | F1 |
|---|---|---|---|
| confirmed | 80.5% | 75.9% | 78.1% |
| partial | 81/113 = 71.7% | 81/162 = 50.0% | 58.9% |
| not_evidenced | 39/95 = 41.1% | 39/80 = 48.8% | 44.6% |
| insufficient_information | 68/108 = 63.0% | 68/86 = 79.1% | 70.1% |
| contradiction | – (0 predicted) | 0/8 | – |
| ambiguous | 0/35 | – (gold 0) | – |

## 4. By dimension (frozen test, after; spec target ≥95% for the four starred)

| Dimension | Accuracy |
|---|---|
| ownership * | 112/136 = 82.4% |
| passive contact | 32/40 = 80.0% |
| denial | 56/80 = 70.0% |
| learning vs experience | 8/48 = 16.7% |
| proficiency * | 88/144 = 61.1% |
| education * | 24/64 = 37.5% |
| certification * | 38/48 = 79.2% |
| responsibility | 8/10 |
| multiple evidence | 24/32 = 75.0% |

Occupations: 63.3–65.8% each; profiles: graduate 62.6%, experienced 65.7%, career changer 66.0%;
PDF and DOCX identical (64.8%). The errors come from phrasing, not from occupation or profile.

## 5. Error groups (frozen test, 212 errors)

| n | Template (new wording) | Gold → got | Cause |
|---|---|---|---|
| 48 | "Jira: elementary level", "PostgreSQL: highly proficient" (skills line) | partial/confirmed → not_evidenced | the skill extractor does not read "Skill: level" entries (MAT-SK-020): extraction |
| 40 | "Computer Science BSc (Hons) - Southmere University, 2012 - 2015" | various → ambiguous / not_evidenced | education extraction does not read "Field Degree (Hons) - Institution": extraction |
| 16 | "Most of my week goes on configuring Python" (summary) | confirmed → partial | own practice in a summary sentence without a recognised opener; MAT-SG-009 |
| 16 | "TypeScript is next on my list to learn" | not_evidenced → insufficient | plan wording not recognised |
| 16 | "Holder of a ... course certificate" | partial/confirmed → insufficient | training wording not recognised |
| 8+8 | "Have managed to avoid TypeScript", same plus practice | not_evidenced → partial; contradiction → confirmed | indirect denial not recognised |
| 8 | "Plenty of PostgreSQL work, nothing at all in Python" | not_evidenced → insufficient | contrast denial not recognised |
| 8 | "Hardly a week passes without me opening PostgreSQL" | confirmed → partial | double negative read as hedged |
| 8 | "Spending my weekends getting comfortable with Jira" | partial → confirmed | learning wording not recognised |
| 8 | "Widely regarded as the office TypeScript expert" | partial → confirmed | expertise claim read as practice |
| 8+8 | "Jira was the standard tool across the wider engineering group", "Joined a company whose whole estate runs on TypeScript" | insufficient → confirmed | organisation wording not recognised as environment |
| 8 | "two of three papers passed" | partial → confirmed | in-progress certification wording |
| 2 | "Payroll sits with our parent company's shared service centre" | insufficient → confirmed | same |

## 6. Effect on the score (existing formula, no change)

| Frozen test | |
|---|---|
| Cases whose target decision changed | 90 |
| Removed false confirmations | 74; mean value −6.17, mean lower bound −19.46 |
| New false downgrades | 0 |
| Criteria that became open (insufficient) | 34; mean value +7.35 (value rose in 8), lower bound rose in 0 |
| Score available | 602 → 602 |
| Lower bound above value | 0 |

An open criterion leaves the denominator, so turning a false `confirmed` into
`insufficient_information` can *raise* the value while the lower bound falls: the
evaluated-only inflation recorded in step 8.3. It is documented for step 8.8 and not changed.

## 7. Exposed regression sets (earlier failures; original labels kept)

| Set | 1.2.0 | 1.3.0 |
|---|---|---|
| 8.1/4.2 confirmation challenge (82 cases) | 59/82 accepted, 19/35 positives kept | 75/82, 26/35 |
| reliability_v1 dev status | 52/75, macro-F1 0.782 | 61/75, 0.873 |
| reliability_v1 val status | 40/58, 0.707 | 46/58, 0.789 |
| reliability_v1 test status | 53/89, 0.606 | 68/89, 0.715 |
| reliability_v1 exposed denial checks | 35/43 | 38/43 |
| matching_v1 dev / val / test | identical metrics | identical metrics |
| Confirmed precision (reliability, all splits) | 100% | 100% |

Results: `confirmation_challenge_v1/step84_1.3.0`, `reliability_v1/step84_1.3.0_*`,
`matching_v1/*_step84_1.3.0`; the 1.2.0 reproductions are `*step84_baseline_1.2.0*`.
Remaining challenge failures: C015/C018 (skills list for "experience"; the author label
conflicts with the rubric, which gives `partial`), C073 (duration, step 8.6), C008, C044, C054, C062.

## 8. Step 8.3 manipulation regressions

`run_manipulation_step84.py` re-runs the frozen 8.3 evaluation with 1.3.0 / 2.4.0 as "after"
(`manipulation_v1/{dev,test}/step84_1.3.0`): exclusion precision 1608/1608 and line recall
unchanged, credit identical in every category (hidden, copied, keywords and repetition earn 0),
integrity 0 violations, determinism 744/744. **Zero regressions.**
