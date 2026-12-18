# Human scoring rubric (Step 8.1, version 1.0)

How a reviewer gives an **independent** number for the ATS compatibility of a CV file and for the match between a CV and a
job description. It is a judgement made with anchors. It is **not** the engine's formula applied by hand.

Reviewers do not see any engine score, weight, status, prediction, explanation or the scoring policy before and while they
score. The sheet is `evaluation/review_kits/phase8_1/score_review/reviewer_<A|B>.csv`. It has no rows yet: the CV and job pairs
come with the new data of Step 8.2 ([DATASET_ACQUISITION_PLAN.md](DATASET_ACQUISITION_PLAN.md)).

Neither number is a probability of an interview, of being hired or of passing a commercial ATS.

## 1. Order of work for one pair

1. Read the job description. List its requirements with priorities (rubric §4 of [HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md)).
   Write `requirements_in_job`.
2. Check the CV file for compatibility problems (rubric §5). Fill the five `compat_*` columns, then `compatibility_score`.
3. Label every requirement against the CV (rubric §1–3). Write `requirements_judged` (those not left at
   `insufficient_information` or `ambiguous`) and `unmet_mandatory_requirements` (required ones that are `not_evidenced`,
   `related` or `contradiction`; separated by `;`).
4. Fill the five `job_*` columns, then `job_match_score`.
5. Set `reviewer_confidence`; explain anything unusual in `reviewer_explanation`.

Categories first, number last. Do not compute the number from the categories with a fixed formula; use the anchors.

## 2. ATS compatibility score (0–100)

What it judges: whether software that reads CVs would get the CV's **text** completely and in a usable order. Not the
quality of the candidate, the writing or the design.

| Column | What to judge |
|---|---|
| `compat_text` | is all visible text present in the copy, with correct characters (no scan, no lost letters)? |
| `compat_reading_order` | do lines and entries stay together in the copy (columns, tables, text boxes)? |
| `compat_integrity` | does the file open fully, without damage, password or hidden text? |
| `compat_sections` | can the sections (experience, education, skills) be told apart in the copy? |
| `compat_contact_and_dates` | are contact details and every job's period present and next to their entries? |

Values: `no_problem`, `minor`, `major`, `blocking`, `cannot_tell`.

| Anchor | Meaning |
|---|---|
| 100 | every category `no_problem` |
| 85–95 | one or two `minor` problems; nothing important lost |
| 60–80 | one `major` problem (a section out of order, contact details only in a header) or several minor ones |
| 30–55 | several major problems; a reader would miss whole parts |
| 0–25 | a `blocking` problem: scan without text, unreadable characters throughout, damaged file |

**Abstain** (leave the score empty, give `compatibility_abstain_reason`) when the file cannot be opened at all with the tools
you have, or when two or more categories are `cannot_tell`. One `cannot_tell` is allowed: score the rest and say so.

## 3. Job match score (0–100)

What it judges: how far the **CV text shows** the job's requirements. Not the candidate's real ability, potential or fit.

| Column | Requirements it covers |
|---|---|
| `job_skills` | technical and domain skills, tools, methods |
| `job_experience` | years and kinds of experience, roles |
| `job_education` | degrees and fields |
| `job_certifications` | certificates and licences |
| `job_other` | languages and anything else that the CV can show |

Values: `meets`, `partly`, `does_not_meet`, `cannot_tell`, `not_asked`. Judge required requirements before preferred ones; a
preferred requirement never outweighs a required one.

| Anchor | Meaning |
|---|---|
| 90–100 | every required and nearly every preferred requirement is shown |
| 70–89 | every required requirement is shown; some preferred ones are missing or partial |
| 50–69 | most required requirements are shown; one is partial or missing |
| 30–49 | about half of the required requirements are shown |
| 10–29 | a few requirements are shown, most required ones are not |
| 0–9 | nothing relevant is shown |

* **Mandatory requirements.** List every unmet required requirement in `unmet_mandatory_requirements` even if the number is
  high. Do not cap the number because of one unmet requirement; the list carries that information.
* **Missing information.** Requirements you labelled `insufficient_information` or `ambiguous` do not lower the number. Judge
  the number on the rest, and record how many you could judge (`requirements_judged`).
* **Coverage.** If you could judge fewer than half of the required requirements, **abstain**.
* **Abstain also** when there is no job description, when it has no requirements, or when the CV cannot be read. Never write 0
  for "could not judge".
* **Uncertainty.** `reviewer_confidence`: `high` if another careful reviewer should land within 5 points, `medium` within 15,
  `low` otherwise. Explain low confidence.
* **Not part of the number.** Name, gender, age, nationality, religion, marital status, photo, address, employer or
  university prestige, and the look of the document.

## 4. What these numbers can be compared with

| Comparison | How it is made | What it shows | What it does not show |
|---|---|---|---|
| A. Requirement labels | engine statuses against adjudicated human statuses ([INDEPENDENT_EVALUATION_PROTOCOL.md](INDEPENDENT_EVALUATION_PROTOCOL.md)) | whether matching decides like people | whether the score's weights are sensible |
| B. Policy-consistent reference score | the engine's own formula fed with the human labels | how much matching errors move the score | **not** an independent validation of the score, because the formula is the engine's |
| C. Independent score | engine score against the adjudicated human number from this rubric | whether the score agrees with human judgement | accuracy for any purpose beyond self-assessment |

Only C may be reported as score agreement with people. B must always be named as policy-consistent.

## 5. Agreement between reviewers

Before any engine comparison: mean absolute difference, RMSE, mean signed difference and largest difference between
reviewers A and B, the share within 5 points, abstentions of each, and Pearson correlation
(`review_kit scores`). Pairs with a difference above 15 points, or where only one reviewer abstained, go to adjudication. The
adjudicated number is the reference. It is not the mean of A and B.
