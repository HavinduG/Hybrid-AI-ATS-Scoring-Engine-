# Human review guide

> **Superseded for new reviews (Step 8.1).** Reviewers now work from the copies in `evaluation/review_kits/phase8_1/`
> with [HUMAN_REVIEW_INSTRUCTIONS.md](HUMAN_REVIEW_INSTRUCTIONS.md) and [HUMAN_ANNOTATION_RUBRIC.md](HUMAN_ANNOTATION_RUBRIC.md).
> This guide stays for the original sheets and `human_review.py`.

Your answers are the first independent check of this engine. Until now only its author has labelled the cases.

## Before you start

* **Do not open** `author_labels.yaml`, `pairs.yaml`, or anything in `evaluation/benchmarks/` except the sheet itself.
  They hold the author's labels and the engine's answers.
* Copy the sheet, and name the copy with an alias, for example `R1.csv`. Leave the original blank.
* Change only the reviewer columns. Do not sort away, delete or edit cases.
* In Excel, save as **CSV UTF-8**. Commas and semicolons both work.
* Judge only the text shown. Not sure? Use `ambiguous` and say why in the comment. Empty means "not reviewed".
* Work alone. If there are several reviewers, compare only when everyone has finished.

| Order | Sheet | Rows | What you fill in |
|---|---|---|---|
| 1 | `evaluation/datasets/confirmation_challenge_v1/human_review.csv` | 82 | `reviewer_status` |
| 2 | `evaluation/benchmarks/hybrid_v1/run2/retrieval_human_review.csv` | 90 | `human_relevance`, `human_evidence_sufficiency` |
| 3, optional | `evaluation/datasets/nli_v1/human_review.csv` | 60 | `reviewer_relationship`, `reviewer_requirement_status` |

Sheet 3 is history: the model it tests was rejected.

## Requirement status (sheets 1 and 3)

Does the CV text show that the candidate meets the requirement? Choose one:

| Value | Use it when | Example (not from the sheets) |
|---|---|---|
| `confirmed` | the candidate clearly states or shows it | "Ran the payroll in Sage for two years." for Sage |
| `partial` | part of it, or a weaker form: learning, basics, too few years, only private use | "Took a Sage course last month." for Sage experience |
| `related` | something similar, but not the same | "Ran the payroll in Xero." for Sage |
| `not_evidenced` | it is denied, or not mentioned at all | "I have never used Sage." |
| `contradiction` | the CV **both states and denies** it | "Sage expert." and later "I have no Sage experience." |
| `insufficient_information` | it is mentioned, but not whether the candidate has it | "Our accountant used Sage." |
| `ambiguous` | two readings are equally possible | "Sage or Xero, depending on the client" for Sage |
| `not_applicable` | the job does not ask for it | "Sage is not needed." |

A plain denial is `not_evidenced`, not `contradiction`. If a requirement names two things, judge the one that the
CV text is about.

### Distinctions that matter

* **Claim or proof.** "Excellent Excel skills" is the candidate's own claim. It is enough for `confirmed` here. It
  does not mean that anyone has checked the skill.
* **Relevant or sufficient.** "Two years of Sage" is relevant for "five years of Sage", but not sufficient: `partial`.
* **Denied or absent.** Both are `not_evidenced`. Use the comment if the difference matters.
* **Learning or experience.** A course, a book or a plan to learn is at most `partial` when experience is asked for.
* **General or specific experience.** Five years as an accountant are not five years of Sage.
* **Whose experience.** Work of colleagues, suppliers or customers is not the candidate's.
* **Required or optional.** "Nice to have" changes the importance, not your status. Only "not needed" is `not_applicable`.

## Retrieval (sheet 2)

Would this CV line help someone to judge the requirement? `human_relevance`:

| Value | Meaning | Example for "Payroll processing" |
|---|---|---|
| `supporting` | it speaks for the requirement | "Paid 60 staff every month." |
| `contradictory` | it speaks against it | "Payroll was never my job." |
| `related` | same area, but it shows nothing about the requirement | "Filed invoices by supplier." |
| `unrelated` | no connection | "Plays chess." |
| `ambiguous` | you can read it either way | "Helped the payroll office." |

Only for `supporting`, also fill in `human_evidence_sufficiency`: `sufficient` if the line alone shows the
requirement, otherwise `insufficient`.

## Relation (sheet 3)

`reviewer_relationship`: `entailment` if the premise makes the hypothesis true, `contradiction` if it makes it false,
`neutral` otherwise.

## Evaluate

State of the original sheets:

```powershell
.\.venv\Scripts\python.exe evaluation\tools\human_review.py
```

Completed copies, one file per reviewer:

```powershell
.\.venv\Scripts\python.exe evaluation\tools\human_review.py matching C:\path\R1.csv C:\path\R2.csv --out run1
```

Use `retrieval` or `nli` for the other sheets. Results go to `evaluation/benchmarks/human_review_v1/` and are never overwritten.

* The tool refuses sheets with duplicate, missing, unknown or edited cases and unknown values, and lists them.
* Empty fields stay empty. A sheet with gaps is `partially_reviewed`, and its numbers cover the reviewed rows only.
* With several reviewers it reports each one separately, their agreement, Cohen's kappa, and the cases to discuss. It
  never builds a consensus. After you have settled the differences, save the result as a sheet of its own and run that.
* You give one status, while the author accepted several for some cases. So the numbers differ a little from earlier
  ones: with the author's own first choices, 10 confirmations count as false instead of 8.

## What the result can and cannot show

It shows how often the engine agrees with people **on these cases**, which an AI assistant wrote. It is not an accuracy for
real CVs, and 82 or 90 rows are too few for a general figure: at 40 confirmations, a precision of 80% has an
uncertainty of about 12 points either way. The retrieval sheet holds only MiniLM's three best lines per requirement, so it can give a
precision but **no recall**. Needed later, for Phase 8: CVs and job descriptions written by others, or real
ones with consent and anonymised, and at least two reviewers for the unclear cases.
