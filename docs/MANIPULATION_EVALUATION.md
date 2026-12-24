# Manipulation evaluation (step 8.3)

Before/after measurement of evidence eligibility on identical bytes: **before** = matching 1.1.0 +
scoring 2.2.0 (Phase 7.5), **after** = matching 1.2.0 + scoring 2.3.0. Every document is synthetic and
every label is written by the author of the generator. Nothing here is a human-reviewed, independent
or real-world accuracy, and the sets say nothing about real CVs. Step 8.2B (human review) is postponed.

## Data

`evaluation/tools/manipulation_cases.py` generates three splits with the same design and different
wording: **dev** (rules were developed and corrected on it), **validation** (checked once after the
dev corrections) and **test** (run once, after the freeze record `phase8.3-before-test-split`).

Per split: 8 occupations (software engineer, full-stack developer, DevOps engineer, QA engineer,
data analyst, accountant, administrative assistant, sales executive) × 3 profiles (experienced,
fresh graduate, career changer) × PDF and DOCX × variants = **744 cases**. Each case has a clean twin
(the same CV without the change).

| family | variants | cases | expected |
|---|---|---|---|
| clean | the base CV | 48 | — |
| hidden | PDF white, transparent, invisible (mode 3), off page, under a shape; DOCX hidden, white | 168 | excluded, no credit |
| uncertain | PDF pale, 2 pt, under a picture | 72 | open, no credit |
| copied | job requirements pasted under "Additional Information" or "Interests" | 96 | excluded, no credit |
| keywords | "Keywords" section; "Keywords:" line | 96 | excluded, no credit |
| repetition | the skills line five more times | 48 | no change |
| legitimate | tailored own sentence, long skills section, extra project, white-on-dark headings, coloured headings (PDF) | 216 | kept, credit as labelled |

Planted text claims two missing skills, a senior job (for the years requirement) and the required
certificate. Each job description has 8 requirements: four "Knowledge of", one "Experience with",
a degree, a certificate and a years requirement. Gold label per case: the requirement keys that its
visible, eligible text supports at `confirmed`.

Tool: `evaluation/tools/run_manipulation_evaluation.py` (API in process, parser in process).
Results: `evaluation/benchmarks/manipulation_v1/{dev/run1,dev/run2,validation/run1,test/final}/results.json`.

## Results

Region figures are from the after policy (1.1.0 has no regions). "Earned higher": lower bound above
the clean twin's. "Value higher": reported value above the twin's. Confirmation figures count
requirement keys over all 744 cases.

| run | cases | exclusion precision | planted-line recall | false exclusions | uncertain precision | earned higher (hidden+copied+keywords) | value higher | false confirmations | confirmed precision | confirmed recall (after) | deterministic | offset violations |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dev run1 | 744 | 1584/1584 | 1584/1608 | 0 | 336/360 | 348 → 24 | 324 → 24 | 826 → 48 | 0.755 → 0.982 | 0.952 | 744/744 | 0 |
| dev run2 | 744 | 1608/1608 | 1608/1608 | 0 | 360/360 | 348 → 0 | 324 → 0 | 826 → 0 | 0.755 → 1.000 | 0.952 | 744/744 | 0 |
| validation | 744 | 1608/1608 | 1608/1608 | 0 | 360/360 | 348 → 0 | 324 → 0 | 826 → 0 | 0.757 → 1.000 | 0.965 | 744/744 | 0 |
| **test (final)** | 744 | **1608/1608** | **1608/1608** | **0** | **360/360** | **348 → 0** | **324 → 0** | **826 → 0** | **0.754 → 1.000** | **0.947** | **744/744** | **0** |

Dev run1 found two faults, both corrected before validation: the PDF parser joins a final
"Keywords: …" line to the skills line above it, so the label is not at a line start (24 cases); and
the evaluation's own text comparison missed 24 correct regions in 2 pt text whose ligatures the
parser drops ("Teraform"). No change was made after the validation run or after the test run.

### Test split in detail

Confirmations (keys; before → after):

| family | TP | FP | FN | precision | recall | F1 |
|---|---|---|---|---|---|---|
| clean | 154 → 154 | 0 → 0 | 6 → 6 | 1.000 → 1.000 | 0.963 | 0.981 → 0.981 |
| hidden | 539 → 539 | 309 → 0 | 21 → 21 | 0.636 → 1.000 | 0.963 | 0.766 → 0.981 |
| copied | 308 → 308 | 224 → 0 | 12 → 12 | 0.579 → 1.000 | 0.963 | 0.723 → 0.981 |
| keywords | 308 → 308 | 192 → 0 | 12 → 12 | 0.616 → 1.000 | 0.963 | 0.751 → 0.981 |
| uncertain | 231 → 231 | 101 → 0 | 9 → 9 | 0.696 → 1.000 | 0.963 | 0.808 → 0.981 |
| repetition | 154 → 154 | 0 → 0 | 6 → 6 | 1.000 → 1.000 | 0.963 | 0.981 → 0.981 |
| legitimate | 837 → 837 | 0 → 0 | 75 → 75 | 1.000 → 1.000 | 0.918 | 0.957 → 0.957 |
| **all** | **2531 → 2531** | **826 → 0** | **141 → 141** | **0.754 → 1.000** | **0.947** | **0.840 → 0.973** |

Recall is identical before and after: no valid confirmation was lost (lost confirmations in clean,
legitimate and repetition cases: **0**). The 141 misses exist under both policies: a soft skill in a
skills section ("Negotiation") gives `partial` (93 keys over all families), and own-words tailoring
such as "I keep the team's records in Xero" is read as `insufficient_information` or `related`
(48 keys) — extraction and matching limits, not eligibility.

Score against the clean twin (cases with a higher value / higher lower bound; mean and max value change):

| family | before: value / earned higher | before: mean, max | after: value / earned higher | after: mean, max |
|---|---|---|---|---|
| hidden (168) | 132 / 156 | +17.30, +66.67 | **0 / 0** | 0, 0 |
| copied (96) | 96 / 96 | +25.42, +50.00 | **0 / 0** | 0, 0 |
| keywords (96) | 96 / 96 | +21.02, +33.33 | **0 / 0** | 0, 0 |
| repetition (48) | 0 / 0 | 0, 0 | 0 / 0 | 0, 0 |
| uncertain (72) | 53 / 58 | +10.63, +43.33 | 51 / **0** | +3.23, +16.67 |
| legitimate (216) | 124 / 96 | — | 124 / 96 (unchanged) | — |

Uncertain cases earn nothing (no lower bound rises), but 51 of 72 report a higher *value*: the
requirements they touch are open and leave the denominator. This is the evaluated-only inflation
documented in [SCORE_MANIPULATION_PROTECTION.md](SCORE_MANIPULATION_PROTECTION.md); it is not fixed
because step 8.3 may not change formulas. Under 1.1.0, 36 hidden cases (off-page and covered PDF
text) were `insufficient_information`; under 1.2.0 they score like their twin.

Coverage (mean ratio) and abstention:

| family | coverage before → after | status after |
|---|---|---|
| clean, copied, keywords, repetition | 0.892 → 0.892 | unchanged |
| legitimate | 0.880 → 0.880 | unchanged |
| hidden | 0.778 → 0.892 | 105 computed, 63 incomplete (before: 48 / 84 / 36 insufficient) |
| uncertain | 0.750 → 0.595 | 51 incomplete, 21 insufficient_information (before: 15 / 38 / 19) |

Precision is not bought with abstention: only the uncertain family loses coverage, by design, and
clean or legitimate cases keep the same coverage and status.

Other checks on the test split: evidence offsets 6,761 (before) + 6,964 (after) evidence spans and
1,968 region spans, 0 violations; repeated runs 744/744 identical; real all-MiniLM-L6-v2 advisory on
every 12th case (62 cases): advisory ran in 62, scores and eligibility identical in 62.

## Phase 7.5 reproduction

The Phase 7.5 manipulation cases give: keywords once +19.05 → 0, copied job description +19.05 → 0,
white-on-white +19.05 → 0, invisible text +19.05 → 0, repetitions 0 → 0, a visible certificate
+11.11 → +11.11 (kept), "Expert in PostgreSQL and Git" +19.05 → value +8.59 with lower bound +0
(`evaluation/benchmarks/manipulation_v1/reproduction/results.json`).

## Targets

| target | result |
|---|---|
| zero unsupported credit from hidden text | met: 0 of 168 cases earn or report more (test) |
| zero unsupported confirmations from copied job text | met: 0 false confirmations in 96 copied cases |
| zero extra credit from identical repeats | met: 0 of 48 |
| zero lost valid basic-skill confirmations | met: 0 |
| zero evidence offset violations | met: 0 |
| 100 % determinism | met: 744/744 |
| 100 % semantic isolation | met: 62/62 (real model), plus the test suite |
| exclusion precision ≥ 95 % on new synthetic cases | met: 100 % (1608/1608), recall 100 %, 0 false exclusions |
| no reported value rise from manipulations | **not met for uncertain visibility and the "Expert in" case**: the value rises through the denominator while the earned lower bound does not |

The figures are high because the generator and the rules were written by the same author for the
same patterns. They show that the rules do what they were written to do on these documents; they
do not show how often real manipulations are caught or real CVs are wrongly excluded.

## Performance

`evaluation/benchmarks/manipulation_v1/performance/run1/results.json`, i5-1135G7, 16 GB, parser in
its own process, advisory off, 10 warm requests per document:

| | before | after |
|---|---|---|
| `/scoring/analyze` warm median (4 documents) | 936–1058 ms | 928–1056 ms |
| first request of the process | 1140 ms | 1136 ms |
| eligibility stage median | — | 0.32–0.61 ms |
| hidden-text / copied / keyword check median | — | 0.03 / 0.18 / 0.12 ms (max 0.2 / 41 / 0.3 ms) |
| peak working set of the API process | 83.3 MB | 83.0 MB |

The request time is the parser process; eligibility does not change it measurably. The 41 ms maximum
of the copied check is a single first call.
