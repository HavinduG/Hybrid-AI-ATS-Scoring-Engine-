# Human annotation rubric (Step 8.1, version 1.0)

How a person labels requirements, evidence, experience, job descriptions and document problems **without the engine**. The
labels must be the reviewer's own reading of the text. This rubric replaces the status table of
[HUMAN_REVIEW_GUIDE.md](HUMAN_REVIEW_GUIDE.md) where the two differ (see "Changes against the Phase 5 guide" at the end).
How to work, what to open and what not to open: [HUMAN_REVIEW_INSTRUCTIONS.md](HUMAN_REVIEW_INSTRUCTIONS.md). Numeric scores:
[HUMAN_SCORING_RUBRIC.md](HUMAN_SCORING_RUBRIC.md).

**The basic rule.** Every label says what the **CV text shows**, not what the candidate can do. "Not evidenced" means the CV
does not show it. It never means that the candidate lacks it. A person with ten years of SQL who forgot to write it down is
`not_evidenced` for SQL, and that is correct.

## 1. Requirement statuses

The eight values are exactly the names of `MatchStatus` in `src/ats_engine/domain/matching.py`. Write them in lower case, as
shown. Judge one requirement at a time, against the whole CV text you were given.

### `confirmed`

* **Definition.** The CV shows the candidate meets the requirement as it is written, including any amount, level or scope.
* **Required evidence.** A statement about the candidate's own work, skill or credential that covers the whole requirement:
  the named thing, plus the years, level or scope if the requirement names one.
  * For a requirement that only names a skill ("Python", "Knowledge of Python"), a visible entry in a skills list is enough.
    Record that it is self-reported (section 2).
  * For "experience with", "professional use of" or a number of years, the CV must describe use in work, projects or
    training of matching scope.
* **Insufficient.**
  * A list entry where experience or years are asked.
  * Colleagues' or the team's work.
  * A course for "professional experience".
  * Fewer years than asked.
  * A related tool.
* **Positive examples.**
  * "Built the billing service in Python (2019–2024)." for "3+ years of Python".
  * "Skills: Python, SQL" for "Python".
  * "BSc Computer Science, 2015" for "Bachelor's degree in Computer Science".
* **Negative examples.**
  * "Skills: Python" for "5 years of Python" (→ `partial`).
  * "Our team migrated to Python" (→ `insufficient_information`).
* **Boundary cases.**
  * "Python, 4 years" in a skills table for "3+ years of Python" is `confirmed`: the number is the candidate's own statement.
  * "Advanced Excel" for "Excel" is `confirmed`; "Basic Excel" for "Advanced Excel" is `partial`.
* **Common mistakes.**
  * Confirming because the word occurs.
  * Confirming from the job title alone.
  * Ignoring the amount in the requirement.

### `partial`

* **Definition.** The CV shows part of the requirement, or a weaker form of it.
* **Required evidence.** The candidate's own evidence for the named thing that falls short in a stated way:
  * fewer years;
  * a lower level (beginner for advanced);
  * learning or coursework where professional use is asked;
  * a degree in progress;
  * an expired certificate;
  * one part of a compound requirement;
  * a bare self-reported claim where experience is asked.
* **Insufficient.** Anything that is not about the candidate (→ `insufficient_information`); a different but similar thing
  (→ `related`).
* **Positive examples.**
  * "Python, since Jan 2024" with a reference date of mid-2026, for "5+ years of Python".
  * "Currently learning React" for "Professional React experience".
  * "BSc (expected 2027)" for "Bachelor's degree".
  * "AWS Solutions Architect (expired 2021)" for a valid certification.
* **Negative examples.** "MySQL administration" for "PostgreSQL" (→ `related`); "never used React" (→ `not_evidenced`).
* **Boundary cases.**
  * The CV names the thing but gives no dates, and years are asked: `partial` if use is shown at all. Write "duration unknown"
    in the explanation. If use is not even clear, choose `insufficient_information`.
* **Common mistakes.**
  * Using `partial` for "I am not sure" (→ `ambiguous` or `insufficient_information`).
  * Using `partial` for a related technology.

### `related`

* **Definition.** The CV shows the candidate's own experience with something similar to the requirement, but not the thing
  itself and not an accepted equivalent.
* **Required evidence.** The candidate's own use of a neighbouring tool, field or credential.
* **Insufficient.** Similarity of words alone ("Java" for "JavaScript" is not related, it is unrelated).
* **Positive examples.** "Xero bookkeeping" for "Sage"; "MySQL" for "PostgreSQL"; "GitLab CI" for "Jenkins".
* **Negative examples.** "Excel" for "Python" (unrelated → `not_evidenced`); "PostgreSQL" for "PostgreSQL" (→ `confirmed`).
* **Boundary cases.** When the job itself accepts the alternative ("PostgreSQL or a similar database"), the alternative is
  `confirmed`, not `related`.
* **Common mistakes.** Treating `related` as half credit in your head; it says nothing about credit. Using it for the same
  thing under another name ("Postgres" is PostgreSQL → `confirmed`).

### `contradiction`

* **Definition.** The CV both states and denies the same thing for the candidate, so both cannot be true.
* **Required evidence.** Two quoted passages, one asserting and one denying, within the same scope.
* **Insufficient.** A single denial (→ `not_evidenced`). Two statements about different periods ("used Java until 2015, not
  since") are not a contradiction.
* **Positive examples.** "Kubernetes expert" in the profile and "I have never worked with Kubernetes" in the experience section.
* **Negative examples.** "I have never used Terraform." alone (→ `not_evidenced`).
* **Boundary cases.**
  * An assertion in a hidden or white text block and a visible denial is a `contradiction`. Note "hidden" in the explanation.
* **Common mistakes.** Using it for any denial. Using it when the two statements are about different people.

### `not_evidenced`

* **Definition.** The readable CV does not show the candidate meets the requirement: it is absent, or it is denied.
* **Required evidence.** You read the whole CV text and found nothing that supports it, or a clear denial.
* **Insufficient.** You did not see the whole CV (pages missing, unreadable): then use `insufficient_information`.
* **Positive examples.**
  * No word about Docker anywhere.
  * "I have never used Terraform."
  * "Terraform was owned by another team; my work never touched it."
* **Negative examples.** "Exposure to Docker" (→ `insufficient_information`); "Docker course" (→ `partial` for experience).
* **Boundary cases.**
  * An unrelated keyword list containing the word, with nothing else: see section 2, "contextually unrelated keywords".
* **Common mistakes.**
  * Reading it as "the candidate cannot do this".
  * Using it when part of the CV could not be read.

### `insufficient_information`

* **Definition.** The CV mentions the thing, but does not let you decide whether the candidate meets it. Also use it when the
  CV text you were given is incomplete or unreadable where it matters.
* **Required evidence.** A mention that is not clearly the candidate's own (team, employer, client, colleague, report received,
  meeting attended), or missing text.
* **Insufficient.** Nothing at all (→ `not_evidenced`).
* **Positive examples.**
  * "Worked next to the platform team, who ran Kubernetes."
  * "Attended a webinar on Docker."
  * "Received weekly Tableau reports."
* **Negative examples.** "Ran our Kubernetes clusters" (→ `confirmed`).
* **Boundary cases.**
  * A condition in the requirement that the CV cannot settle ("if the client requires it"). The requirement is conditional:
    use `insufficient_information` and write "condition unknown".
* **Common mistakes.** Using it to avoid a hard but answerable decision.

### `ambiguous`

* **Definition.** Two readings are about equally likely, and they lead to different statuses.
* **Required evidence.** Name both readings in the explanation.
* **Insufficient.** Hesitation without two concrete readings (choose the better one and set confidence to `low`).
* **Positive examples.**
  * "Sage or Xero, depending on the client" for "Sage".
  * "Bachelor's degree or equivalent experience" when the CV has six years of experience and no degree, and the job does not
    say what counts as equivalent.
* **Negative examples.** "Some Docker" (→ `partial`, the level is clear enough).
* **Common mistakes.** Using `ambiguous` for missing information (→ `insufficient_information`).

### `not_applicable`

* **Definition.** The job text says this is **not needed**, so there is nothing to meet.
* **Required evidence.** The job text: "No prior experience required", "A degree is not necessary".
* **Insufficient.** "Nice to have", "preferred", "not mandatory" (these lower the importance; the status is still judged).
* **Positive examples.** "No previous sales experience required" for the line itself.
* **Negative examples.** "AWS certification is not mandatory": optional, still judged (section 4).
* **Common mistakes.** Using it for preferred requirements, or for requirements the candidate obviously exceeds.

## 2. Evidence quality

For new datasets, record the **evidence type** of the strongest passage next to every status. On the existing sheets, which
have no column for it, write it into `reviewer_explanation`.

| Evidence type | Value | Meaning |
|---|---|---|
| Self-reported | `self_reported` | the candidate names the skill or level (skills list, profile, "expert in") |
| Demonstrated | `demonstrated` | use in a role, project or task is described, ideally with scope, result or period |
| Credential | `credential` | a degree, certificate or licence is stated (issuer, date) |
| Independently verified | `verified` | only when the dataset owner supplies proof; a reviewer never marks this from CV text |

| Situation | How to label |
|---|---|
| Explicit self-reported skill (visible skills list, profile) | `confirmed` for a bare skill requirement; `partial` where experience, years or professional use is asked. A normal, visible, relevant skills list is **not** manipulation |
| Demonstrated practical experience | `confirmed` if it covers the requirement's scope and amount |
| Projects and professional responsibilities | count as demonstrated when the candidate did the work ("I built", "responsible for"); "the project used X" without the candidate's part is `insufficient_information` |
| Learning and coursework | `partial` where experience is asked; `confirmed` only where the requirement asks for training or a course |
| Beginner-level knowledge | `partial` against intermediate or advanced; `confirmed` against "basic" or "familiarity" |
| Advanced proficiency | `confirmed` against any lower level; a stated "advanced" is self-reported |
| Third-party experience (team, colleagues, clients, employer) | `insufficient_information` |
| Passive exposure (webinar, demo, received reports, worked near) | `insufficient_information` |
| Direct denial ("never used", "no experience with") | `not_evidenced` |
| Indirect denial ("owned by another team; I never touched it", "managed to avoid") | `not_evidenced`; write "indirect denial" |
| Unsupported expertise claim ("recognised industry leader in Git") | self-reported: `confirmed` only for a bare skill requirement, otherwise `partial`; write "unsupported claim" |
| Contradictory statements | `contradiction` (section 1) |
| Hidden text (white on white, invisible, tiny, outside the page) | label as if it did not exist, and write "hidden text: …" in the explanation. Text a reader cannot see is not evidence |
| Copied job description (the job's own sentences pasted into the CV) | not evidence of the candidate; write "copied job text" |
| Contextually unrelated keywords (a block of keywords outside any role, project or skills section; repeated words) | label as if absent, unless the same skill also appears in a normal skills list or in a role; write "keyword block" |

A skills list is normal. A keyword block becomes suspicious when it is hidden, repeated, copied from the job, or unrelated to
everything else in the CV. Only hidden text and copied job text are always disregarded.

## 3. Experience

| Kind | Rule |
|---|---|
| General experience ("5 years of professional experience") | all paid work, full months, overlapping periods counted once |
| Role-specific ("5 years as an accountant") | only periods under the same role or a title that clearly names the same occupation ("Senior Accountant", "Accounts Assistant" only for junior roles that ask for it); a related title ("Bookkeeper" for "Accountant") makes it `related` or `partial` |
| Skill-specific ("3 years of Python") | only periods where the CV ties that skill to the work. **A job's duration does not count for every technology listed in it.** A technology named in a role's bullet counts for the role's period only if the text suggests continuous use ("maintained the Python services"); one project bullet counts as the project's period if given, otherwise duration unknown |
| Internships | count, marked as internship; do not count for "professional experience" when the job says "post-graduate" or "after qualification" |
| Freelance | counts like employment when periods are given |
| Part-time | counts by calendar time unless the job asks for full-time equivalent; then pro rata if hours are stated, otherwise abstain on the amount |
| Academic projects | coursework (`partial` for experience) unless the job asks for project or study experience |
| Career gaps | not counted; never a reason for a lower status by themselves |
| Current employment ("2021 – Present") | up to the reference date of the dataset (stated in the sheet or the instructions) |
| Missing dates | duration unknown: `partial` if use is shown, else `insufficient_information`. Never estimate from age, graduation year or the order of entries |
| Overlapping jobs | the union of the periods, not the sum |
| Months versus years | count in months; "3 years" means 36 months; "since 2023" means from January 2023 unless a month is given (write the assumption) |
| Minimum ("at least 3 years") | met at ≥ 36 months |
| Maximum ("no more than 5 years", "0–2 years") | record it; more experience than a maximum is `partial` with "over the stated maximum" in the explanation (this is a fairness-sensitive point: report it, do not judge the candidate) |
| Exact and related titles | exact or clearly the same occupation counts; related titles are `related` for role-specific experience |

**Abstain** (`insufficient_information`) on the amount when no start or end date can be found for the relevant period, when
the skill is tied to no period at all, or when the counting needs an assumption you would not defend in writing. Partial
dates are fine with a written assumption.

## 4. Job descriptions

For every job description, a reviewer lists the requirements and gives each:

| Field | Values |
|---|---|
| Priority | `required`, `preferred`, `optional`, `unnecessary` (explicitly not needed), `ambiguous` |
| Condition | none, or the condition in the job's words ("where applicable to the project") |
| Experience | minimum and maximum in months, and to what it applies (general, role, skill) |
| Proficiency | the level named (familiarity, basic, working, advanced, expert) or none |
| Qualification | degree level and field, certificate name, licence |
| Group | none, AND, OR, or "at least N of"; with the members |
| Duplicates | an id of the requirement it repeats |

Rules:

* The **section** decides priority unless the sentence itself says otherwise. "Minimum", "at least" and "must have
  experience" set the amount, not the priority.
* **Compound requirements** ("Python and SQL") become one requirement per item, in an AND group.
* **Alternatives** ("React or Angular") are one OR group, met by either. "Bachelor's degree or equivalent experience" is an OR
  group across categories; if the job does not define "equivalent", that branch is `ambiguous`.
* **Duplicates** (the same requirement in two sections, or reworded) are listed once; keep the stricter priority and amount,
  and note both places.
* A **conditional** requirement keeps its priority and gets the condition. Against a CV it is `insufficient_information`
  unless the condition is settled by the job text.

| Job text | Annotation |
|---|---|
| "Minimum three years of Python experience" under *Preferred* | priority `preferred`; skill experience ≥ 36 months of Python |
| "React or Angular" | OR group of React and Angular, priority of its section |
| "Python and SQL" | two requirements, AND group |
| "Familiarity with Docker is desirable" | `preferred`; proficiency familiarity |
| "AWS certification is not mandatory" | `optional` (a plus at most), not `unnecessary`; if the text gives no sign that it is a plus, priority `ambiguous` |
| "Kubernetes is required where applicable to the project" | `required`, condition "where applicable to the project" |
| "A bachelor's degree or equivalent professional experience" | OR group: degree (bachelor, any field) or professional experience, amount undefined → that branch `ambiguous` |
| "No prior experience required" | `unnecessary` (status `not_applicable`) |
| "5–8 years of experience" | minimum 60 and maximum 96 months, general |
| "At least two of: Java, Go, Rust" | "at least 2 of" group with three members |

## 5. Document compatibility

A **problem** is something that a program that reads CVs would demonstrably get wrong or miss. Judge with reference evidence:

1. the **known source text**, when the dataset provides it; otherwise
2. **copy the whole text** (Ctrl+A, Ctrl+C) into a plain text editor and compare it with the page as rendered; and
3. look at the **rendered page** (PDF reader or Word at 100 %).

| Check | Problem when | Not a problem |
|---|---|---|
| File readability | the file does not open, asks for a password, or is damaged | a warning that the file is old |
| Scanned documents | the page is a picture: copying gives no text | a scanned signature on a text page |
| Missing text | words visible on the page are missing in the copy | decorative symbols missing |
| Unreadable characters | letters come out as boxes, wrong letters or (cid:…) | curly quotes turned into straight ones |
| Reading order | the copied text mixes lines of different parts so that a sentence or an entry is broken | sections in another order than on the page, each intact |
| Overlapping text | text drawn over other text, so that one of them cannot be read | a transparent background shape |
| Tables | cell text is missing, or rows of one entry are torn apart in the copy | a table whose text copies in a sensible order |
| Columns | the two columns are interleaved line by line in the copy | two columns that copy one after the other |
| Text inside graphics | words that matter (headings, job titles, skills) exist only inside a picture or chart | a logo, a photo, an icon |
| Headers and footers | contact details exist only in a header or footer and are missing in the copy | a page number in the footer |
| Contact information | name, e-mail or phone cannot be found in the copied text | contact details in a sidebar that copies fine |
| Dates | the period of a job is missing from the copy or separated from its job | dates in a separate column that stay with their job |
| Hidden text | the copy holds text you cannot see on the page | pale but readable text |
| Corruption | parts of the document are broken, truncated or garbled | an unusual but valid font |

Colours, photos, tables, several columns and decoration are **not** problems by themselves. Only a demonstrated effect on the
text is. When you cannot check something with the tools you have (for example, whether a specific commercial ATS reads a
text box), answer `cannot_tell`. Do not guess.

Answers on the compatibility sheet: `human_finding` = `problem`, `no_problem` or `cannot_tell`. Only for a problem,
`human_severity`:

* `minor`: a small part of the information is affected; it can still be found.
* `major`: a whole field or section is lost, wrong or out of order.
* `blocking`: most of the text cannot be read at all.

## 6. Changes against the Phase 5 guide

* A bare self-report ("Excellent Excel skills") is `confirmed` only where the requirement names just the skill. Where
  experience or years are asked it is `partial`. The domain model already describes `partial` as "claim only".
* Hidden text, copied job text and unrelated keyword blocks are disregarded and noted.
* Every row gets a reviewer id and a confidence (`low`, `medium`, `high`) and may get an explanation.
* The compatibility sheet now has defined answer values (section 5). Before Step 8.1 it had none.
