# Confirmation challenge v1

Short synthetic job requirements with CV evidence, prepared for a human reviewer (Step 4.2).
**No case has been reviewed by a human yet.**

| File | Content |
|---|---|
| `human_review.csv` | what the reviewer fills in: requirement, CV evidence, an empty `reviewer_status` |
| `cases.yaml` | the same cases for the runner, with the requirement part that is judged (`target`) |
| `author_labels.yaml` | labels of the engine's author; do not open before reviewing |

Predictions are stored apart, in `evaluation/benchmarks/confirmation_challenge_v1/`.

## How to review

Open `human_review.csv` in Excel. Judge only from the text shown and write one status per row.
If a requirement names two things, judge the one that the CV evidence is about; rows with the
same evidence for two things are the exception, and `cases.yaml` names the target.

| Status | Use it when |
|---|---|
| `confirmed` | the candidate clearly states or shows it (a skills list is enough for plain knowledge) |
| `partial` | only part is shown: learning, basic knowledge, too few years, not in production |
| `related` | something similar, but not the same, is shown |
| `contradiction` | the CV both states and denies it |
| `not_evidenced` | it is denied, or not mentioned at all |
| `insufficient_information` | it is mentioned, but not whether the candidate has it |
| `ambiguous` | two readings are equally possible |
| `not_applicable` | the job does not ask for it |

## Limits

The author of the rules also wrote these cases and labels, so results against
`author_labels.yaml` are provisional. After the first run the cases are exposed. Never edit
the cases or labels; report disagreements with the reviewer instead.
