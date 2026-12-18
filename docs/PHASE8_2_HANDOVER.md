# Handover to Step 8.2

Step 8.1 prepared the evaluation. Step 8.2A prepared a 30-case pilot of the matching rubric
([PILOT_PROTOCOL.md](PILOT_PROTOCOL.md)): run it before the full kit. Nothing has been labelled, collected or measured.

## Ready

| What | Where |
|---|---|
| Rubrics | [HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md), [HUMAN_SCORING_RUBRIC.md](HUMAN_SCORING_RUBRIC.md) |
| Protocol, sample sizes, targets | [INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md) |
| Data plan | [DATASET_ACQUISITION_PLAN.md](DATASET_ACQUISITION_PLAN.md) |
| Reviewer and adjudicator instructions | [HUMAN_REVIEW_INSTRUCTIONS.md](HUMAN_REVIEW_INSTRUCTIONS.md) |
| Blank reviewer copies (A and B) of the 512 rows, score sheet | `evaluation/review_kits/phase8_1/` with `manifest.json` |
| Checks, agreement, adjudication export, engine comparison | `evaluation/tools/review_kit.py` (tests in `tests/reliability/test_review_kit.py`) |
| Engine baseline | matching 1.1.0, compatibility 1.1.0, scoring 2.2.0; freeze record `phase7.5-final-verification` verifies |

## Owner actions before 8.2 can produce a number

1. Recruit two reviewers (A, B) and one adjudicator; none of them may have seen engine output for the cases.
2. Hand over only `evaluation/review_kits/phase8_1/` (a zip of that folder) and the two rubric documents and the instructions.
3. Decide the data sources and consent text of the acquisition plan; approve any third-party licence case by case.
4. Decide who anonymises CVs and where originals are kept, outside the repository.

## First steps of 8.2

1. Label the matching (82) and retrieval (90) sheets; then compatibility (280). NLI (60) is optional history.
2. `review_kit check` → `compare` → adjudication → `evaluate`. Report agreement before any engine comparison.
3. Define how the four compatibility questions map to engine findings (needed for `evaluate compatibility`), written down
   before any reviewer file is opened.
4. Collect and anonymise the first independent CVs and job descriptions; split by family; freeze the held-out split.

## Must stay true

* No reviewer sees engine scores, statuses, weights or explanations before answering.
* No empty answer is filled from author labels, the engine or an AI tool.
* The existing datasets are exposed: regression only, never held-out evidence.
* A score computed with the engine's formula from human labels is "policy-consistent", never an independent score validation.
* Engine changes (matching fixes, evidence rules) wait until a validation set exists, and get new policy versions.
