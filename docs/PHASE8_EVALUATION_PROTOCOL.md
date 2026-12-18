# Phase 8 evaluation protocol (proposal)

> Superseded by [INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md) (Step 8.1). Kept as written in Phase 7.5.

How the scores should be measured in Phase 8 so that the result means something beyond "the engine agrees with its author".
Nothing in this protocol has been carried out. No label below exists yet.

## 1. State of human review (audited in Phase 7.5)

The sheets were counted and read in Phase 7.5. **None of them was changed, and no AI or author label was added.**

| Sheet | Rows | Reviewer columns filled |
|---|---|---|
| `evaluation/datasets/compatibility_review_v1/human_review.csv` | 280 | 0 |
| `evaluation/datasets/confirmation_challenge_v1/human_review.csv` | 82 | 0 |
| `evaluation/datasets/nli_v1/human_review.csv` | 60 | 0 |
| `evaluation/benchmarks/hybrid_v1/run2/retrieval_human_review.csv` (the one the [guide](HUMAN_REVIEW_GUIDE.md) names) | 90 | 0 |
| **Total of the "512 rows"** | **512** | **0** |
| `hybrid_v1/run1` and `run3` copies of the retrieval sheet | 90 each | 0 (not counted above) |
| `evaluation/datasets/parsing_v2/review/review_manifest.csv` | 147 | `review_status: auto_verified` in all 147; `reviewer`, `reviewed_at` empty: automatic checks, **not** human review |

So there is **no independent human label** anywhere in the project. Every accuracy figure so far compares the engine with
labels written by its author.

## 2. Data

| Source | Use | Conditions |
|---|---|---|
| New synthetic CVs and job descriptions written by people who did not build the engine | development and validation | writers get the format only, never the rules or the existing cases |
| Real CVs with documented consent, or anonymised real CVs | validation and held-out test | consent form or legal basis on record; names, contact, photos, dates of birth, addresses removed or replaced before anyone else sees them; stored outside the repository; never sent to an external service |
| Real job descriptions (public postings) | all splits | no company names in the stored copy if not needed |
| Existing author-labelled sets (matching_v1, reliability_v1, challenge, NLI, compatibility_v1/v2) | regression only | never reported as accuracy |

Diversity to plan for, and to report per group: occupations (at least the ten of Phase 7.5 plus trades and care), seniority,
career changers and gaps, non-native English, templates (one and two columns, tables, Word and PDF from several programs, scans
when OCR is added), length (1–5 pages), short and long job descriptions.

**Splits**: development (rules may be changed on it), validation (looked at for decisions, not for rule writing), held-out test
(looked at once per release, by someone who did not write the rules). Split by source document, never by requirement, so that
one CV never sits in two splits. The held-out set is frozen with a hash record (`evaluation/tools/freeze.py`) before the first
measurement.

## 3. Annotation

* **Reviewers never see engine output first.** They get the CV text (or file) and the job description, and label from scratch.
  Engine output is shown only in a later, separate adjudication step, and that step is recorded as such.
* At least **two independent reviewers** per item; a third resolves disagreements. Reviewers work alone and see each other's
  labels only after both have finished.
* Agreement is reported before any engine comparison: Cohen's κ (two reviewers) or Krippendorff's α (more) for statuses and
  findings, ICC for score-level judgements. Items with α below 0.67 in a category are reported, and the guide is revised before
  the category is used for a target.
* Labels follow the [human review guide](HUMAN_REVIEW_GUIDE.md); reviewers write free comments for every `ambiguous`.
* Reviewer identity is an alias. Labels are versioned files; a changed label gets a new version, the old one stays.

## 4. Levels of evaluation

| Level | Unit | Label | Engine output compared |
|---|---|---|---|
| Parsing | character, reading order, section | reference text written by a person | normalised text |
| Extraction | skill, date range, degree, certification, requirement, priority | spans and values | CV and JD profiles |
| Requirement | (CV, requirement) pair | status (eight values) | `match_status` and credit |
| Compatibility finding | (document, check) | problem present / absent / cannot tell | issues and root causes |
| Score | (CV, JD) pair; (CV) | a **human rubric**: reviewers apply the written scoring rubric by hand to the item (0–100), each independently | job match and compatibility values |

The rubric for the score level must be written and agreed **before** reviewers see engine scores. It may follow the policy
(weights of 2.2.0) or differ from it; the choice is recorded, because comparing against the policy's own weights only checks
the decisions, not the weights.

## 5. Statistics

* Precision, recall and F1 with **95 % Wilson intervals**; per occupation and per document type as well as overall.
* Score errors: MAE, RMSE, bias, over- and underestimation rates, with **bootstrap intervals over documents** (not over
  requirements, which are not independent).
* Spearman correlation only for sets with at least 30 pairs and a real spread of values.
* No-score cases are reported separately from comparable pairs, and never counted as 0.
* A target counts as met only if the **lower** interval bound reaches it.

## 6. Proposed targets and the data they need

These are **proposals, not achievements**. "Needed" is the number of independent units for a ±2 percentage point half-width at
the target value (normal approximation); to show that a target is met the observed value must lie about that much above it.

| Target (proposed) | Unit | Needed (about) | Independent labels available now | Measurable now? |
|---|---|---|---|---|
| Parsing character accuracy ≥ 99 % | characters, from ≥ 100 documents | characters are plentiful; ≥ 100 documents for variety | 0 (147 auto-verified synthetic) | no |
| Skill extraction precision ≥ 95 % | extracted skills | 460 | 0 | no |
| Skill extraction recall ≥ 90 % | labelled skills | 870 | 0 | no |
| Confirmed requirement precision ≥ 97 % | confirmations | 280 | 0 (82 + 60 blank rows) | no |
| Confirmed requirement recall ≥ 92 % | labelled-confirmed requirements | 710 | 0 | no |
| Denial detection precision and recall ≥ 98 % | denials | 190 each (750 for ±1 pp) | 0 | no |
| Compatibility finding precision ≥ 95 %, recall ≥ 90 %, F1 ≥ 92 % | findings | 460 / 870 | 0 (280 blank rows) | no |
| Score MAE ≤ 5, RMSE ≤ 8 against an agreed human rubric | (CV, JD) pairs and CVs | ≈ 150 per score for ±1 point on the MAE (assuming error SD ≈ 6) | 0 | no |
| Evidence integrity 100 % | every cited span | all, automatic | automatic | yes (automatic check over every result) |
| Deterministic repeatability 100 % | requests | all, automatic | automatic | yes: 53 of 53 in 7.5 |
| Semantic score isolation 100 % | requests | all, automatic | automatic | yes: 53 of 53 × 3 configurations in 7.5 |
| Unfair score changes 0 | controlled variant pairs | 300 pairs give an upper bound of 1 % with 0 failures | 30 pairs (synthetic) | partly: 0 of 30, upper bound ≈ 10 % |

## 7. Order of work

1. Write the score rubric and update the review guide; recruit at least two reviewers.
2. Label the existing 82 challenge rows and the 90 retrieval rows (they need no new data) and report agreement.
3. Collect consented or anonymised real CVs and real job descriptions; build the three splits; freeze the held-out split.
4. Label, measure, and report every target with its interval and sample count, including the ones that are missed.
