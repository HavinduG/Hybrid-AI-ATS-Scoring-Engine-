# Handover to Step 8.5

Step 8.4 added evidence interpretation (matching policy 1.3.0, scoring policy 2.4.0) and measured
it on synthetic, author-labelled data ([PHASE8_4_REPORT.md](PHASE8_4_REPORT.md)). Step 8.5 has
not been started. No figure in this repository is human-reviewed or independent accuracy.

## State

| What | Value |
|---|---|
| Active policies (`.env`, `.env.example`) | matching 1.3.0, compatibility 1.1.0, scoring 2.4.0 |
| Code defaults (no `.env`) | matching 1.1.0, compatibility 1.1.0, scoring 2.2.0 (unchanged) |
| Rollback | `ATS_MATCHING_CONFIG_VERSION=1.2.0` and `ATS_SCORING_CONFIG_VERSION=2.3.0` together (step 8.3); further back 1.1.0 + 2.2.0 |
| Weights, thresholds, credits, formulas | those of scoring 2.2.0 (2.4.0 changes only `matching_versions`) |
| MiniLM | advisory only; no status, score or eligibility depends on it |
| Freeze records | `phase8.4-before-test-split`, `phase8.4-final` (profile `phase8_4`) |
| Interpretation data | `evaluation/tools/interpretation_cases.py`; results `evaluation/benchmarks/interpretation_v1/` |

## What 8.4 left open

1. **Generalisation.** Frozen test: accuracy 64.8%, confirmed P/R 80.5/75.9%, macro-F1 50.3%,
   49 false confirmations. The reader matches phrasings; unseen wording fails. Any further
   pattern work must be measured on a **new** held-out split; the 8.4 test split is now exposed.
2. **Extraction gaps found by the test** (belong with 8.5/8.7 parsing work, not interpretation):
   "Skill: level" skills entries are not extracted (MAT-SK-020); "Computer Science BSc (Hons) -
   Institution" education lines give `ambiguous`; certificates without a completion word
   ("ACCA, valid until 2028") have unknown status; certification wording in prose is not read.
3. **Ownership left open on purpose:** "Collaborated with developers to deploy X" gives
   `insufficient_information`.
4. **Evaluated-only inflation** (step 8.8): turning a false `confirmed` into
   `insufficient_information` removes the criterion from the denominator; on the test split the
   value rose in 8 of 34 such cases while the lower bound never rose.

## Out of scope of 8.4, documented for later steps

| Step | Item |
|---|---|
| 8.5 | job-description extraction: required vs preferred, conditional requirements ("X or Y"), requirement phrasings read as `other` ("Knowledge of Angular": ambiguous alias) |
| 8.6 | durations: years per skill, overlapping jobs, "until 2016" (C044), "at least 2 years" from dates (C073) |
| 8.7 | layout/parser: joined PDF skill lines, "Field Degree (Hons) - Institution" lines |
| 8.8 | weights, coverage and the denominator effect |

## Must stay true

* Do not edit policies 1.0.0–1.3.0 or 2.0.0–2.4.0, the datasets, the freezes or any result folder.
* Do not tune on the 8.4 test split and then report it as held-out.
* The 512-row review kit, A/B workbooks, ZIPs, rubrics and labels stay untouched; reviewers are never simulated.
* MiniLM stays advisory; no NLI, Cross-Encoder or MPNet; nothing is downloaded.
