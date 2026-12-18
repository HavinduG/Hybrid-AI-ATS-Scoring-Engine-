# Step 8.1 report: evaluation rubric and independent dataset preparation

Step 8.1 prepared an independent evaluation. It changed no engine code, policy, weight, threshold, model, dataset, label or
result. **No independent evaluation has taken place, and no human label exists.** Step 8.2 has not started.

## 1. Current evaluation assets

| Asset | Size | Labelled by | Status for independent evaluation |
|---|---|---|---|
| `parsing_v1`, `parsing_v2` | 81 / 524 files; 147 documents in the review manifest | generator; `auto_verified` = automatic checks | exposed; regression only |
| `extraction_v1` | 645 files, dev/val/test | the AI assistant that wrote the engine | exposed |
| `matching_v1` | 225 pairs, 3,528 decisions | same | exposed (test split run and analysed) |
| `reliability_v1`, `confirmation_challenge_v1` (82), `nli_v1` (216 pairs), `semantic_v1`, `model_comparison_v1`, `reranking_v1` | small diagnostic sets | same | exposed |
| `compatibility_v1`, `compatibility_v2`, `compatibility_review_v1` (70 documents) | 106 documents in all | same | exposed |
| Phase 7.5 scenarios | 53 cases, 15 risk cases | same | exposed |
| `evaluation/datasets/validation`, `test` | empty placeholders (`.gitkeep`) | – | the README called them "human-labelled"; corrected to "empty placeholder" |
| Benchmarks | 18 result folders, 15 freeze records | – | unchanged |
| Tools | `human_review.py` (matching, retrieval, NLI; no compatibility), `build_review_kit.py` (parsing) | – | reused, unchanged |

Baseline configuration (real `.env`, `/health/ready`):

* matching 1.1.0, compatibility 1.1.0, scoring 2.2.0;
* `uncalibrated`, `human_reviewed: false`;
* semantic matching off; hybrid off;
* MiniLM advisory only.

MiniLM integrity: `ok`, revision `1110a243…`, files unchanged, no network attempt.

## 2. Annotation rubric

[HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md) §1: the eight `MatchStatus` names exactly as in the domain model
(`confirmed`, `partial`, `related`, `contradiction`, `not_evidenced`, `insufficient_information`, `ambiguous`,
`not_applicable`). Each has a definition, required and insufficient evidence, positive and negative examples, boundary cases
and common mistakes. It states the basic rule: `not_evidenced` means not shown in the CV, never that the candidate lacks it.

## 3. Evidence-quality rules

Rubric §2. Four evidence types: `self_reported`, `demonstrated`, `credential` and `verified`. Only the dataset owner may mark
`verified`, never a reviewer.

| Situation | Label |
|---|---|
| Visible skills list | normal: `confirmed` for a bare skill requirement, `partial` where experience is asked |
| Learning, beginner level | `partial` against higher demands |
| Third-party experience, passive exposure | `insufficient_information` |
| Direct and indirect denials | `not_evidenced` |
| Unsupported claims | self-reported |
| Hidden text, copied job text | disregarded and noted |
| Unrelated keyword blocks | disregarded unless the skill also appears normally |

## 4. Experience evaluation rubric

Rubric §3 covers:

* general, role-specific and skill-specific experience;
* internships, freelance and part-time work, academic projects;
* gaps, current employment, missing dates;
* overlaps (union, not sum), months, minimum and maximum;
* exact and related titles.

The duration of a job does not count for every technology listed in it. Reviewers abstain when no period can be tied to the
skill, or when the count needs an assumption they would not defend in writing.

## 5. JD annotation rubric

Rubric §4 has these fields per requirement:

* priority: `required`, `preferred`, `optional`, `unnecessary` or `ambiguous`;
* condition;
* minimum and maximum months;
* proficiency;
* qualification;
* group: AND, OR or at-least-N;
* duplicates.

Rules: the section decides priority, "minimum" sets the amount and not the priority, compound requirements are split, and
duplicates are merged. All seven required difficult examples are annotated, plus three more.

## 6. Compatibility annotation rubric

Rubric §5 covers 14 checks, each with "problem when" and "not a problem".

* **Reference evidence:** the known source text, then the copied text against the rendered page.
* **Never a problem by themselves:** colours, photos, tables, columns, decoration.
* **Unsupported checks:** `cannot_tell`.
* **New answer values** (the sheet had none before): `problem`, `no_problem`, `cannot_tell`; severity `minor`, `major`,
  `blocking`.

## 7. Independent scoring rubric

[HUMAN_SCORING_RUBRIC.md](HUMAN_SCORING_RUBRIC.md): separate rubrics for the two scores. Each has:

* five category judgements, made before the number;
* anchored 0–100 bands;
* rules for missing information, mandatory summaries, coverage and abstention;
* confidence as uncertainty.

Reviewers see no engine output. Three comparisons are kept apart:

* **A. Requirement labels:** engine statuses against human statuses.
* **B. Policy-consistent reference score:** the engine's formula applied to human labels. It is not independent.
* **C. Independent human score.** Only C may be called score agreement.

## 8. Human-review sheet audit

| Sheet | Rows | Unique ids | Evidence and requirement present | Answer fields blank | Engine prediction or author label shown | Answer options defined | Reviewer id and confidence |
|---|---|---|---|---|---|---|---|
| compatibility_review_v1 | 280 (70 docs × 4) | yes | yes, documents present, metadata neutral | yes (0 filled) | no; **but `key.json` in the same folder names each document's problem** | **no** (none defined before 8.1) | no |
| confirmation_challenge_v1 | 82 | yes | yes | yes | no | yes | no |
| nli_v1 | 60 | yes | yes | yes | no | yes | no |
| hybrid_v1/run2 retrieval | 90 (30 requirements × 3) | yes | yes; order inside a requirement is not the model's rank | yes | no | yes | no |
| **Total** | **512** | | | **0 filled** | | | |

Also checked:

* The original sheets still match `human_review_manifest.json`; `human_review.py` reports all three as `unreviewed`.
* The parsing manifest's 147 rows are `auto_verified`, which is not a human review.
* The runs 1 and 3 copies of the retrieval sheet (90 rows each) are blank and are not counted in the 512.

The reviewer-ready copies fix the three gaps:

* **Answer leak:** the documents are copied without `key.json`.
* **Undefined answers:** the compatibility answers now have defined values.
* **Missing fields:** every sheet has `reviewer_id`, `reviewer_confidence` and `reviewer_explanation`.

The originals are unchanged (sha256 recorded in the kit manifest).

## 9. Reviewer instructions

[HUMAN_REVIEW_INSTRUCTIONS.md](HUMAN_REVIEW_INSTRUCTIONS.md):

* **Reviewers A and B:** the same cases, working alone, with no engine output and no other project files. They record doubt
  instead of guessing.
* **Hand-in checks** before any comparison.
* **Adjudication** by a third person, recorded per row.
* **Agreement** is reported only after real submissions exist; none exist.

## 10. Dataset acquisition strategy

[DATASET_ACQUISITION_PLAN.md](DATASET_ACQUISITION_PLAN.md):

* **Sources, in order:** consented volunteer CVs; CVs written to order by outsiders; public job advertisements copied by
  hand; public datasets only after the owner approves each licence.
* **Never:** scraping, purchased databases, paid AI generation or labelling.
* **Coverage:** ten fields; four seniority levels plus career changers; strong, moderate, weak and ambiguous pairs; several
  PDF producers and DOCX.
* **Data handling:** anonymisation and minimisation are defined. Nothing was downloaded or collected.

## 11. Dataset separation strategy

[INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md) §2:

* **Splits:** development, validation and held-out test, split by candidate, CV family, job family, template and generator.
* **Near-duplicates:** grouped.
* **Exposure:** exposed cases become regression cases, and all existing sets are declared exposed.
* **Versioning:** each version has a manifest with sha256 values, the split seed, and a freeze record written before the
  first measurement.

## 12. Sample-size recommendations

Protocol §3: ±2 percentage points at the target needs about:

* 280 judged confirmations (precision 97 %);
* 710 human confirmations (recall 92 %);
* 190 denials;
* 460 / 860 findings (precision 95 % / recall 90 %);
* 140–250 pairs for ±1 point on the MAE;
* 150–300 variant pairs for a 2–1 % bound on unfair changes.

Recommended first set: about 300 CVs, 100 job descriptions and 400 pairs (100 / 100 / 200), plus about 200 denial statements.
Intervals use a bootstrap over documents.

## 13. Accuracy targets

All proposed, **none measured**.

* **Need independent labels:** confirmed precision ≥ 97 % and recall ≥ 92 %, denial precision and recall ≥ 98 %, and the
  compatibility finding targets (precision ≥ 95 %, recall ≥ 90 %, F1 ≥ 92 %).
* **Need labels and the agreed score rubric:** MAE ≤ 5 and RMSE ≤ 8.
* **Verifiable by engineering tests now:** evidence integrity, deterministic repeatability (53/53 in 7.5) and semantic isolation
  (159/159 in 7.5).

The protocol also defines how results are reported:

* Confirmed precision is given as two counts.
* Abstentions count against recall.
* An abstention-driven gain in precision is accepted only within 2 pp more abstention.
* Unavailable scores are reported apart and never count as error 0.

## 14. Reviewer-ready file paths

All under `evaluation/review_kits/phase8_1/` (blank; `manifest.json` holds their sha256):

| Sheet | Reviewer A | Reviewer B |
|---|---|---|
| Matching (82) | `evaluation/review_kits/phase8_1/matching/reviewer_A.csv` | `evaluation/review_kits/phase8_1/matching/reviewer_B.csv` |
| Retrieval (90) | `evaluation/review_kits/phase8_1/retrieval/reviewer_A.csv` | `evaluation/review_kits/phase8_1/retrieval/reviewer_B.csv` |
| Compatibility (280; documents in `compatibility/documents/`) | `evaluation/review_kits/phase8_1/compatibility/reviewer_A.csv` | `evaluation/review_kits/phase8_1/compatibility/reviewer_B.csv` |
| NLI (60, optional) | `evaluation/review_kits/phase8_1/nli/reviewer_A.csv` | `evaluation/review_kits/phase8_1/nli/reviewer_B.csv` |
| Scores (no rows until 8.2) | `evaluation/review_kits/phase8_1/score_review/reviewer_A.csv` | `evaluation/review_kits/phase8_1/score_review/reviewer_B.csv` |

## 15. Evaluation utility changes

New `evaluation/tools/review_kit.py`. It reuses `human_review.py` for reading, Cohen's kappa and the engine comparisons, and
leaves it unchanged.

| Command | What it does |
|---|---|
| `prepare` | builds the kit from blank originals only; never replaces a kit |
| `status` | progress of each reviewer file |
| `check` | refuses duplicate, missing or unknown ids, edited cases, invalid values, answers where they do not belong and mixed reviewer ids; reports empty answers as incomplete |
| `compare` | needs two complete, valid files with different reviewer ids; reports raw agreement, Cohen's kappa, linear weighted kappa (only for severity and confidence), per-class specific agreement and the disagreement rate; writes `adjudication.csv` |
| `evaluate` | engine against adjudicated labels; refuses missing final answers and adjudications without an adjudicator; compatibility comparison deferred to 8.2 |
| `scores` | reviewer-to-reviewer MAE, RMSE, bias, max difference, within 5 points, Pearson and abstentions |

Results go to `evaluation/benchmarks/human_review_v2/` and are never overwritten. Tests:
`tests/reliability/test_review_kit.py` (11, with made-up answers in temporary folders only).

## 16. Test results

* **First run:** 2,828 passed (2,817 earlier + 11 new), 2 skipped (a duplicate covered elsewhere; Tesseract not installed),
  1 xfailed (known Terraform denial gap).
* **New tool tests:** 1 failure while writing them, in my own expected value (the per-class agreement is 0.5, not 0.25);
  fixed in the test.
* **Static checks:** ruff clean, format clean (347 files), mypy strict clean (133 files), pip check clean.

Verified unchanged:

* **Engine:** freeze record `phase7.5-final-verification` (951 files: `src/`, all configs, datasets, tools, examples) verifies.
* **Scores:** the Phase 7.5 verification rerun into a scratch folder differs from `run1` in 0 places (timings excluded).
* **Model:** MiniLM integrity check `ok`.
* **Original sheets:** unchanged and still blank.
* **Files:** of 2,956 files hashed at the start, only the 5 intended documentation files changed.
* **Downloads:** no download and no new dependency.

## 17. Known limitations

* The kit's cases are synthetic and written by the AI assistant that wrote the engine. Human labels will make them
  independently **labelled**, not independently **sourced**.
* The rubric is version 1.0 and has not been tried by a reviewer; agreement may show unclear rules.
* The compatibility sheet's four broad questions do not map one-to-one to engine findings yet.
* The score sheet has no pairs; no independent CV or job description exists.
* The rubric changes one convention of the Phase 5 guide: a bare claim is `partial` where experience is asked. Results under
  the two guides are not directly comparable.
* Sample-size figures use a normal approximation and assumed error spreads.

## 18. Exact actions the project owner must take

1. Recruit reviewer A, reviewer B and an adjudicator who have not seen engine output for these cases. Give each an alias.
2. Give them a zip of `evaluation/review_kits/phase8_1/` only, plus `docs/HUMAN_ANNOTATION_RUBRIC.md`,
   `docs/HUMAN_SCORING_RUBRIC.md` and `docs/HUMAN_REVIEW_INSTRUCTIONS.md`.
3. Ask them to label matching and retrieval first, then compatibility; NLI is optional.
4. Collect the returned files outside the kit folder and run `review_kit check`, then `compare`, adjudication and `evaluate`.
5. Decide the data sources, consent text, retention and anonymisation responsibility in
   [DATASET_ACQUISITION_PLAN.md](DATASET_ACQUISITION_PLAN.md). Approve any third-party licence individually.
6. Approve the start of Step 8.2.

## 19. Readiness for Step 8.2

Ready to start labelling. The rubrics, instructions, blank kit, checking and agreement tooling, protocol and engine baseline
are in place and verified. Not ready to report any accuracy: that needs real reviewer submissions, adjudication and, for
scores and held-out claims, newly collected independent data.
