# NLI v1 (Phase 5.0, step 8.1)

216 premise / hypothesis pairs about CV lines and job requirements. **Synthetic, written by an AI
assistant, not reviewed by a human.** Labels and rule were written before the model was downloaded.
Never edit these files after a run; make an `nli_v2` instead.

| File | Content |
|---|---|
| `pairs.yaml` | the cases: 54 groups of 4, split by group into dev (72), val (48), test (96) |
| `criteria.yaml` | how thresholds are chosen, and the rule for adopting the model |
| `smoke.yaml` | 10 smoke cases |
| `human_review.csv` | 60 of the pairs for a reviewer, without labels or predictions; the premise, which is unique, links a row to `pairs.yaml` |

Predictions are stored apart, in `evaluation/benchmarks/nli_v1/`. The test split was run once, after the
thresholds were frozen. It is exposed now: a later result on it is a regression check.

## Codes in `pairs.yaml`

Each pair is `[relation, category, accepted statuses, premise, other labels]`.

| Label | Values |
|---|---|
| Relation | `E` the premise entails the hypothesis, `C` contradicts it, `N` neither |
| Accepted statuses of the requirement | `c` confirmed, `p` partial, `n` not_evidenced, `i` insufficient_information, `a` ambiguous, `r` related; the first one is preferred |
| `in` | CV section of the line: `job`, `skills`, `education`, `certifications`, `languages`; default: summary |
| `own` | who did it: `other`; default: the candidate |
| `scope` | what the evidence is limited to: `professional`, `production`, `practical`, `level`, `completion`; for `C` without it, the denial is general |
| `num` | stated years against the requirement: `met`, `short`, `unknown` |

`compare_nli.pair_rows` derives two more labels. Evidence is "sufficient" when the first accepted status
is confirmed. The requirement is satisfied "yes" in that case, "no" when the relation is `C`, and
otherwise "not established": missing evidence is not evidence of absence.

The relation is not the match status. "Currently pursuing a bachelor's degree" is neutral towards "has
completed a bachelor's degree", and the match is not confirmed.

## How to review

Open `human_review.csv` in Excel and do not look at `pairs.yaml` first. Judge only the text shown.

* `reviewer_relationship`: `entailment` if the premise makes the hypothesis true, `contradiction` if it
  makes it false, `neutral` otherwise.
* `reviewer_requirement_status`: `confirmed`, `partial`, `related`, `contradiction`, `not_evidenced`,
  `insufficient_information` or `ambiguous`, as in the
  [earlier review sheet](../confirmation_challenge_v1/README.md).
* `reviewer_comments`: anything unclear.
