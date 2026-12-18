# Instructions for reviewers A and B (Step 8.1)

You are one of two people who label the same cases **independently**. Your answers become the first independent check of
this engine. How to decide each answer: [HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md). For numbers:
[HUMAN_SCORING_RUBRIC.md](HUMAN_SCORING_RUBRIC.md).

## What you get

Only the folder `evaluation/review_kits/phase8_1/`. It is best handed over as a copy or a zip of that folder alone.

| Sheet | Rows | Your file (A / B) | What you fill in |
|---|---|---|---|
| Requirement status | 82 | `matching/reviewer_A.csv` / `reviewer_B.csv` | `reviewer_status` |
| Evidence relevance | 90 | `retrieval/reviewer_A.csv` / `reviewer_B.csv` | `human_relevance`; for `supporting` also `human_evidence_sufficiency` |
| Document problems | 280 (70 documents × 4 questions) | `compatibility/reviewer_A.csv` / `reviewer_B.csv`, files in `compatibility/documents/` | `human_finding`; for `problem` also `human_severity` |
| Statement relation (optional, historical) | 60 | `nli/reviewer_A.csv` / `reviewer_B.csv` | `reviewer_relationship`, `reviewer_requirement_status` |
| Scores | empty until Step 8.2 | `score_review/reviewer_A.csv` / `reviewer_B.csv` | see the scoring rubric |

In every row also fill `reviewer_id` (your alias, the same in every row, for example `RA-01`) and `reviewer_confidence`
(`low`, `medium`, `high`). `reviewer_explanation` is optional, but write one for every `ambiguous`, `insufficient_information`,
`cannot_tell`, low confidence, hidden text or copied job text.

## Rules

* **Work alone.** Do not discuss cases with the other reviewer until both files are handed in. Do not look at the other file.
* **Do not open anything else in the project.** In particular not `author_labels.yaml`, `pairs.yaml`, `cases.yaml`, `key.json`,
  `labels.json`, anything under `evaluation/benchmarks/`, the engine's API or its reports. They hold the author's answers and
  the engine's predictions.
* **Do not run the engine** on the cases and do not ask an AI tool for answers.
* Change only the answer columns. Do not edit, sort away or delete rows; the tool refuses changed case text.
* **Unsure?** Record it: `ambiguous`, `insufficient_information` or `cannot_tell`, with low confidence and a reason. Do not guess
  to fill a gap. An empty answer means "not done"; the file is then incomplete and is not evaluated.
* Excel: save as **CSV UTF-8**. Commas or semicolons both work.
* Expect about 1–2 minutes per requirement row and 5–10 minutes per document (four questions).

## Hand-in and checks (for the coordinator)

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit check matching C:\path\reviewer_A.csv
```

The check lists:

* duplicate, missing or unknown case ids;
* edited case text;
* invalid values;
* answers given where they do not belong;
* more than one reviewer id;
* empty answers.

Only a `complete` file goes on.

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit compare matching C:\path\reviewer_A.csv C:\path\reviewer_B.csv --out round1
```

This writes `evaluation/benchmarks/human_review_v2/matching/round1/`:

* `agreement.json`: raw agreement, Cohen's kappa, weighted kappa for ordered answers, per-class agreement and the disagreement
  rate;
* `adjudication.csv`: every case with both answers. Where A and B agree, the agreed answer is already in the `final_…` column,
  marked `agreement`. Where they differ, it is empty.

Agreement figures are only produced from two complete, valid files by two different reviewer ids.

## Adjudication

A third person, the **adjudicator**, who is neither A nor B and has not seen engine output for these cases:

1. Opens `adjudication.csv`.
2. For every row marked `adjudication`, reads both answers and explanations and the case, and writes the final answer in
   `final_…`, an `adjudicator_id` and a short `adjudication_note`.
3. Does not change rows decided by agreement unless both reviewers clearly misread the rubric. Then the adjudicator notes it
   and also fills `adjudicator_id`.
4. If the rubric caused the disagreement, records it for a rubric revision; the rubric is not changed during a round.

Then, and only then, the engine is compared:

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit evaluate matching C:\path\adjudication.csv --out round1-eval
```

It refuses a file with any final answer missing, a disallowed value, or an adjudicated row without an adjudicator. It
compares the engine's frozen answers from earlier phases; nothing is filled from the author's labels. Compatibility rows can be
adjudicated now, but their comparison with the engine is defined in Step 8.2.

Numeric scores, once pairs exist:

```powershell
.\.venv\Scripts\python.exe -m evaluation.tools.review_kit scores C:\path\scores_A.csv C:\path\scores_B.csv --out round1
```

## What the result means

These cases were written by an AI assistant for diagnosis. Your labels make them independently **labelled**, not independently
**sourced**. The result shows how the engine agrees with people on these cases, not its accuracy on real CVs.
