# Independent evaluation protocol (Step 8.1, version 1.0)

How the engine will be measured against independent human labels in Step 8.2 and later. It supersedes the outline in
[PHASE8_EVALUATION_PROTOCOL.md](PHASE8_EVALUATION_PROTOCOL.md). **Nothing here has been measured yet.** All existing figures
compare the engine with labels written by its own author.

Baseline under test (verified in Step 8.1, unchanged since Phase 7.5):

* matching policy 1.1.0, compatibility policy 1.1.0, scoring policy 2.2.0 (uncalibrated);
* MiniLM advisory retrieval only;
* semantic matching off by default;
* experimental hybrid mode off.

## 1. Objectives

Each objective is measured on its own, with its own unit. A score is never a probability of employment, of an interview or
of passing a commercial ATS.

| # | Objective | Unit | Reference | Main metrics |
|---|---|---|---|---|
| 1 | PDF and DOCX parsing | character and line of each document | source text supplied with the document, or text typed by a reviewer from the rendered page | character accuracy (1 − CER), line order agreement, share of documents fully read |
| 2 | CV information extraction | field: section, role, period, degree, certificate, skill mention | reviewer spans | precision, recall, F1 per field type |
| 3 | JD extraction | requirement | reviewer requirement list (rubric §4) | requirement P/R/F1; priority accuracy; group and condition accuracy |
| 4 | Skill normalisation | skill mention | reviewer's canonical name, or "not in taxonomy" | accuracy; unknown rate |
| 5 | Requirement matching | (CV, requirement) decision | adjudicated status (rubric §1) | per-class P/R/F1, macro-F1, confirmed P/R, false confirmation and false downgrade rates, abstention |
| 6 | Evidence validity and relevance | cited evidence span | reviewer: supports / contradicts / unrelated, and own work or not | share of valid evidence; integrity (span text equals the source) |
| 7 | Compatibility findings | (document, check) | reviewer finding (rubric §5) | P/R/F1 of `problem`; `cannot_tell` rate |
| 8 | Job match score | (CV, JD) pair | adjudicated human score ([HUMAN_SCORING_RUBRIC.md](HUMAN_SCORING_RUBRIC.md)) | MAE, RMSE, bias, max error, availability |
| 9 | Compatibility score | CV file | adjudicated human score | same as 8 |
| 10 | Manipulation resistance | controlled variant pair | the unmanipulated original | score change; share of variants with a rise |
| 11 | Fairness | controlled variant pair | the original | share of pairs with any score change (target 0) |
| 12 | Availability, abstention, coverage | request; decision | human availability and abstention | availability rate, abstention rate, coverage, and accuracy on what was answered |

## 2. Data separation

Three splits with fixed roles:

* **development**: rules may be written and changed against it;
* **validation**: looked at for decisions, never for writing rules;
* **held-out test**: opened once per release, by someone who did not change the rules; results reported whatever they are.

Leakage controls (all are checked by the split script of Step 8.2 and recorded in the dataset manifest):

| Risk | Control |
|---|---|
| Same candidate | split by a candidate key; all CVs of one person in one split |
| Same CV with small changes (variants, translations, reformatted copies) | a family id per original; the whole family in one split; near-duplicates found by text similarity above 0.9 are grouped |
| Same job description reworded | a job family id; the same in one split |
| Shared source templates | template id; a template used in test is not used in dev or validation |
| Repeated synthetic patterns (same generator, same sentence frames) | generator and frame ids; a held-out set has none of the dev generators |
| Earlier exposure | every case once shown in a failure analysis, a report or a rule change is **exposed** and moves to a regression set; it never counts as held-out evidence again |

**Already exposed and never held-out**: `matching_v1` (including its test split), `reliability_v1`,
`confirmation_challenge_v1`, `nli_v1`, `compatibility_v1/v2`, `parsing_v1/v2`, `extraction_v1`, the Phase 7.5 scenarios.
These stay as regression and diagnostic sets.

**Versions and checksums.** Every split gets a dataset version (`<name>_v<major>.<minor>`), a manifest with the sha256 of every
file and of every label file, the split assignment with its seed, and a freeze record (`evaluation/tools/freeze.py`) written
before the first measurement. A label correction makes a new minor version; the old one stays.

## 3. Sample sizes

Unit counts needed for a 95 % interval of ±2 percentage points at the target value (normal approximation, n = 1.96² · p(1−p)
/ 0.02²). To show a target is met, the observed value must be about that margin above it.

| Measure at its target | Unit | n for ±2 pp | n for ±1 pp |
|---|---|---|---|
| Confirmed precision 97 % | engine confirmations judged by people | 280 | 1,120 |
| Confirmed recall 92 % | human-confirmed requirements | 710 | 2,830 |
| Denial precision / recall 98 % | denials | 190 each | 750 each |
| Finding precision 95 % | engine problem findings | 460 | 1,830 |
| Finding recall 90 % | human-found problems | 860 | 3,460 |
| Unfair change rate 0 | variant pairs with no change | 150 (upper bound 2 %) | 300 (upper bound 1 %) |

Score error: the half-width of a 95 % interval of the MAE is about 1.96 · σ / √n, with σ the standard deviation of the
absolute errors. With σ ≈ 6 points, ±1 point needs about 140 pairs; with σ ≈ 8, about 250.

Decisions within one CV are not independent. Intervals are computed with a **bootstrap over documents** (CV–JD pairs), and
the effective sample is smaller than the decision count.

**Recommended first independent set.** About 400 CV–JD pairs from about 300 CVs and 100 job descriptions over the ten
fields of the acquisition plan, split by family: 100 development, 100 validation, 200 held-out test. With about 10 requirements
per pair this gives about 2,000 test decisions. If about 40 % are confirmed, that is about 800, enough for ±1.2 pp on
confirmed precision. Denials are rare in real CVs; the denial target needs a separate, purpose-written set of about 200
denials. Kappa: with about 200 items per answer type, a kappa near 0.7 has a standard error of about 0.04–0.05.

## 4. Metrics and acceptance rules

* **Precision, recall, F1** per class, with Wilson intervals; **macro-F1** over the classes present in the human labels.
* **Confirmed precision** is reported as "correct confirmations / evaluated predicted confirmations" with **both counts**,
  for example 776 / 800.
* **False confirmation rate**: engine `confirmed` where people say anything else, over all engine confirmations.
* **False downgrade rate**: the engine shows less support than people (`confirmed` > `partial` > `related` > others), over all
  human-supported decisions.
* **Abstention** (`insufficient_information`, `ambiguous`) is reported for the engine and for people. Recall counts engine
  abstentions on human-confirmed items as misses, so abstaining cannot raise recall.
* **Coverage and selective accuracy**: accuracy on answered items is always shown together with the share answered. A change
  that raises precision by abstaining more is accepted only if the abstention rate on human-decidable items does not rise by
  more than 2 pp.
* **Scores**: MAE, RMSE, mean signed error (bias), largest error, share within 5 and 10 points, on pairs where **both** have a
  number. Separately: pairs where the engine had no number but people did (engine unavailable), and the reverse. An engine
  without a number never counts as error 0. Availability must be within 5 pp of human availability for a score target to count.
* **Evidence integrity**: every cited span must equal the source text at its offsets (automatic, 100 %).
* **Reviewer agreement**: raw agreement, Cohen's kappa, linear weighted kappa only for ordered answers (severity, confidence,
  numeric bands), per-class specific agreement, disagreement rate, and for scores the reviewer MAE and correlation.
  Answer types with kappa below 0.6 are reported but not used for a target until the rubric is revised and re-labelled.
* A **target is met** only when the lower end of its 95 % interval reaches it on the held-out test set.

## 5. Proposed targets

Proposed engineering targets. **None of the label-based ones has been measured.**

| Target | Needs independent labels | Needs the agreed score rubric | Verifiable by engineering tests now |
|---|---|---|---|
| Confirmed precision ≥ 97 % | yes | no | no |
| Confirmed recall ≥ 92 % | yes | no | no |
| Denial precision and recall ≥ 98 % | yes (purpose-written denial set) | no | no |
| Compatibility finding precision ≥ 95 % | yes | no | no |
| Compatibility finding recall ≥ 90 % | yes | no | no |
| Compatibility finding F1 ≥ 92 % | yes | no | no |
| Score MAE ≤ 5 points | yes | yes | no |
| Score RMSE ≤ 8 points | yes | yes | no |
| Evidence integrity 100 % | no | no | yes |
| Deterministic repeatability 100 % | no | no | yes (53/53 in Phase 7.5) |
| Semantic score isolation 100 % | no | no | yes (159/159 in Phase 7.5) |

## 6. Procedure per measurement

1. Freeze the engine (freeze record) and the dataset version.
2. Reviewers A and B label independently ([HUMAN_REVIEW_INSTRUCTIONS.md](HUMAN_REVIEW_INSTRUCTIONS.md)).
3. `review_kit check`, then `review_kit compare`: agreement report and adjudication file.
4. Adjudication by a third person.
5. `review_kit evaluate`: engine against the adjudicated labels. Incomplete files are refused.
6. Report every metric with its counts and interval, including the missed ones. Results are never overwritten.
