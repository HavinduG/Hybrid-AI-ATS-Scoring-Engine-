# Reviewer guide: ATS matching pilot

Thank you for helping. This guide takes about 15 minutes to read. The full rules are in `HUMAN_ANNOTATION_RUBRIC.md`, which
is in the same package. Where this guide is shorter, the rubric decides.

## What the ATS engine does

The engine reads a CV and a job advertisement. For every requirement in the job, such as "Experience with Python", it
decides what the CV shows about it, and quotes the CV text it used. You will not see what the engine decided. Your answers
are used to check those decisions, so they must be your own reading.

## What you assess

Each row of the sheet `Review` has:

* one **requirement** from a job advertisement;
* the **CV evidence**, which is all the CV says that is relevant for this case.

You choose one **status**: what does this CV text show about this requirement? You also give a **confidence**, and you can
add an explanation.

The basic rule: judge what the CV **shows**, not what the person can probably do. "Not evidenced" means "the CV does not show
it". It does not mean "this person cannot do it".

## How to choose the status

Work through these questions in order and stop at the first "yes".

1. Does the job text say the thing is **not needed**? → `not_applicable`
2. Does the CV **both claim and deny** it? → `contradiction`
3. Does the CV **deny** it, in any wording ("never", "not part of my work", "would be new to me")? → `not_evidenced`
4. Is it **not mentioned at all**? → `not_evidenced`
5. Is it mentioned, but **not as this person's own use** (the team's, a client's, a relative's, or passive contact such as
   meetings, reports received or sitting near the team)? → `insufficient_information`
6. Are there **two readings** that are about equally likely and lead to different statuses? → `ambiguous`
7. Does the person show **something similar** but not the thing itself? → `related`
8. Does the person show the thing, but **less than asked** (fewer years, a lower level, only learning or a course, a credential
   not yet obtained, or just a skills-list entry where experience is asked)? → `partial`
9. Does the person show the thing **fully, as asked**? → `confirmed`

### When to use `insufficient_information`

Use it when the CV mentions the thing but you cannot tell whether the person used it themselves: "The data team ran it",
"Our client used it", "I attended a demo". Do not use it to avoid a decision that the text lets you make.

### When to use `ambiguous`

Use it only if you can write down two concrete readings, for example "Oracle could mean the database or the business
software". If you are simply unsure, choose the better status, set confidence to `low` and explain.

## A mention or real experience?

* **Mention**: a skills list or a claim ("Skills: C#", "Strong C#"). This is enough for a requirement that names only the
  skill ("C#", "Knowledge of C#").
* **Demonstrated experience**: the person describes using it ("Wrote the billing service in C#").
* A requirement that asks for **experience, years or professional use** needs demonstrated experience for `confirmed`. A bare
  mention is then `partial`.

A normal, visible skills list is fine. It is not cheating.

## Unclear durations

* Count months from the dates given. "Jan 2019 – Dec 2020" is 24 months.
* If years are asked and the CV shows use **without dates**, choose `partial` and write "duration unknown".
* Do not guess years from age, graduation year or job titles.
* The length of a job does not count for every tool named in it. Count a period for a tool only when the text ties the tool
  to that work.

## Other people's work

"My team", "the platform team", "our clients", "colleagues", "my manager", "a family member": what they did is not the
person's experience. Choose `insufficient_information`, unless the person also says what they did themselves.

## Confidence and explanations

* `high`: another careful reviewer would very likely choose the same.
* `medium`: probably the same.
* `low`: another reviewer could well choose differently. Please explain why.

Set `more_context_needed` to `yes` when the evidence shown was too short for a fair decision. Write on the sheet `Feedback`
anything in the rules that was unclear.

## Practice examples

These are **not** among the cases you review. Cover the answer and try first.

| Requirement | CV evidence | Answer | Why |
|---|---|---|---|
| Experience with Figma. | Designed the onboarding screens of our mobile app in Figma. | `confirmed` | the person's own use |
| Five years of C# experience. | Skills: C#, .NET | `partial` | a mention, where years of experience are asked |
| Experience with Snowflake. | The data team moved our warehouse to Snowflake last year. | `insufficient_information` | the team's work, not the person's |
| Experience with GraphQL. | GraphQL is not something I have worked with. | `not_evidenced` | a denial |
| Experience with Vue. | Built two client websites in Svelte. | `related` | a similar framework, not Vue |
| Professional experience with Go. | Completed an online Go course in 2025. | `partial` | learning where professional use is asked |
| At least 3 years of Excel. | Finance Assistant, Jan 2019 – Dec 2020: monthly cost reports in Excel. | `partial` | 24 months, fewer than 36 |
| Experience with Oracle. | Worked on Oracle projects for two years. | `ambiguous` | the database, or Oracle's business software? |
| Selenium is required where the project includes web testing. | Wrote Cypress tests for the web shop. | `insufficient_information` | the condition cannot be settled from the job text; write "condition unknown" |
| A driving licence is not required. | No licence mentioned. | `not_applicable` | the job says it is not needed |
| Advanced SQL. | SQL (basic) | `partial` | a lower level than asked |
| Experience with Jenkins. | Jenkins expert. … I have never set up or used Jenkins. | `contradiction` | claimed and denied |

## How to hand in

1. Work alone, and do not use AI tools.
2. Fill every row: `reviewer_id` (the same alias in every row), `reviewer_status`, `reviewer_confidence`.
3. Save the workbook as `.xlsx`. Do not rename sheets, delete rows or change the requirement or evidence text.
4. Send only the workbook back to the coordinator. Do not discuss the cases with the other reviewer until both have handed in.

The coordinator checks the file automatically. If something is missing or invalid, you get the list back and fix only those
rows.
