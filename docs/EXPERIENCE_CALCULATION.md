# Experience calculation (step 8.6)

How the engine turns dates in a CV into months of experience. What a requirement does with those
months is in [EXPERIENCE_MATCHING_POLICY.md](EXPERIENCE_MATCHING_POLICY.md).

Code: `src/ats_engine/extraction/dates.py` (reading), `src/ats_engine/extraction/durations.py`
(`union_months`), `src/ats_engine/matching/experience_analysis.py` (periods, types, skills).
Active with extraction 1.2.0 and matching 1.4.0. Older versions keep the older behaviour.

## Reading dates

| Form | Example | Read as |
|---|---|---|
| month and year | `Jan 2021 – Dec 2023`, `01/2022 – 06/2024`, `Mar-2021` | month precision |
| day, month and year | `15 March 2021`, `March 15, 2021`, `2021-03-15` | day kept, month used |
| short range | `Jan – Jun 2021`, `03/21 – 06/23` | month precision |
| year | `2020–2023`, `2005-2008`, `Q1 2021 – Q3 2022`, seasons | year precision, never a month |
| ongoing | `2021 to Current`, `Since March 2022` | ends at the reference date |
| no end | `Jan 2021 –` | unknown end, no months |

Unclear texts stay unread: `5/12 - 7/12`, `Mar 21 - Jun 23`, month 13. `Nov – Feb 2021` does not
get a guessed first year.

- The **reference date** is the one supplied with the request, not the clock.
- A period that ends before it starts, or starts after the reference date, never counts. The
  reason is listed in `excluded_records`.
- A period without a usable start or end adds no documented months. It can make the upper bound
  unknown (`possible_months_max: null`).

## Bounds instead of guesses

Every period has an earliest and a latest start and an earliest and a latest end. Month dates give
one number. A year alone gives a range: `2020 – 2023` is 26 to 48 months, because the work could
start in December 2020 and end in January 2023.

Three figures are reported:

| Field | Meaning |
|---|---|
| `documented_months_min` | certain from the CV |
| `documented_months_max` | the same records, read as long as their dates allow |
| `possible_months_max` | with every period that could count but is not proven; `null` means unknown |

Both the first and the last month of a period count.

## Overlaps

Periods become ranges of calendar months and are united. January 2020 – December 2022 and January
2022 – December 2023 are 48 months, not 60; `overlap_months` reports the 12 that a simple sum would
count twice. This holds for full and partial overlap, several parallel jobs, and a job beside a
project.

Part-time work counts in calendar months. The CV rarely gives hours, so no full-time equivalent is
invented. The type `part_time` stays visible on the record.

The same record written twice (same title, employer and period) counts once.

## Types of experience

`CandidateJobMatchReport.experience_totals` lists the calendar time of each type present in the CV:
`total_documented_work`, `professional`, `internship`, `freelance`, `volunteer`,
`academic_project`, `personal_project`. The totals are never added to each other. Total documented
work is all paid work and internships; professional work is the same without internships. Volunteer
work and projects have their own lines.

## Skills

A technology is **not** assumed to have been used for a whole job.

| Evidence (`skill_evidence`) | Example | Months |
|---|---|---|
| `dated_statement` | "Started using React in January 2023", "Python from March 2021 to June 2023" | from the statement, limited to the job |
| `continuous_role` | "Used React throughout", "every day", or a title that names the skill with described duties | the job |
| `dated_project` | a dated project that uses it | the project |
| `employment_associated` | "Built the portal in React" in a six-year job | 0 documented, 72 possible |
| none | only in a skills list | 0 documented, no upper bound |

A date belongs to the skill it stands next to. In "Built Java tools, and started using Python in
2022" only Python gets a start. Learning, plans, denials and other people's work give no months
(the evidence rules of steps 8.3 and 8.4 run first). Hidden and copied text is removed before dates
are read.

"Maintained" alone does not prove continuous use, although the evaluation rubric mentions it as a
possible sign. The stricter reading was chosen on purpose.

## Stated lengths

"Five years of Python" or "Python (4 years)" is kept as `stated_months` with its evidence, next to
the dated records. The matching policy decides what happens when the two disagree.

## Evidence

Each counted or possible period (`ExperienceInterval`) has its source, type, record, title, earliest
and latest months, and the text of the CV it comes from.
