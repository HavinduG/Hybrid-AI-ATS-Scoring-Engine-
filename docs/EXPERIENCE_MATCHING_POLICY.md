# Experience matching policy (matching 1.4.0)

How a requirement such as "5+ years as a Civil Engineer" is decided. The months come from
[EXPERIENCE_CALCULATION.md](EXPERIENCE_CALCULATION.md). Code: `src/ats_engine/matching/experience.py`,
settings: section `experience_analysis` of `config/matching/v1.4.0.yaml`.

Credit stays binary. Weights, formulas, the coverage threshold and aggregation are unchanged.

## Which records count

The wording of the requirement decides. There is no general rule that experience must be
professional.

| Wording | Counts |
|---|---|
| "3 years of experience", "professional", "commercial" | employment and freelance work |
| "including internships" | also internships |
| "internship experience", "freelance experience", "volunteering" | that type |
| "project experience", "including personal projects" | also projects |
| "2 years of React" (no type named) | paid work, internships and personal projects; academic projects and volunteer work only raise the possible figure |

## Titles

| Relation | Example (asked → held) | Effect |
|---|---|---|
| `exact` | Civil Engineer → Civil Engineer, Senior Civil Engineer | counts |
| `alias` | Software Engineer → Software Developer | counts |
| `same_field` | "web development" → Web Developer | counts |
| `related` | Cloud Engineer → DevOps Engineer; Accountant → Assistant Accountant | does not count, stays open |
| `lower_seniority` | Senior Accountant → Accountant | does not count, a shortfall |
| `unknown` | a title the taxonomy does not know | not counted, stays open |
| `unrelated` | Civil Engineer → Waiter | does not count |

An exact title counts even when it is in no occupation list ("Radiographer"). "DevOps Engineer or
Cloud Engineer" accepts either. Seniority is never derived from years, and no employer is worth more
than another.

## Limits

"At least three years", "three or more", "minimum of 36 months", "six months", "between two and
five", "up to three", "no more than five", "more than three" (one month above).

| Documented months against the limit | Status |
|---|---|
| lower bound reaches the minimum | `confirmed` |
| the minimum lies between the lower and the upper documented bound | `ambiguous` |
| below the minimum, but possible periods could reach it | open (`partial` or `ambiguous`), no credit |
| even the upper bound is below it | `partial`, a certain shortfall (MAT-EX-031 for a skill with known dates) |
| above a real maximum ("no more than two years") | `partial` |

"3 to 5 years" is a target range, so seven years still satisfies it. Only wording such as "no more
than" makes the upper figure a limit. 35, 36 and 37 months are tested on both sides of a three-year
requirement.

## Disagreeing statements

"Five years of Python" beside dated records that allow at most two years:

- both figures and their evidence are kept, and `discrepancy` describes the difference;
- the status is `ambiguous` (MAT-EX-032) when the answer depends on which one is right;
- when both lead to the same answer, that answer stands and the difference is only reported;
- the engine never calls a statement false. A difference of up to 6 months is ignored, and a course
  of study that covers the claimed years explains it.

## What the report shows

`ExperienceMatch.analysis` (new, `null` for policies before 1.4.0) has the required minimum and
maximum, documented and possible months, the difference, precision, counted types, title relations,
skill evidence, counted and possible periods with their text, overlap, excluded records with
reasons, a stated length and any discrepancy. The existing fields are unchanged.

New rules: MAT-EX-030 (dated use of a skill), MAT-EX-031 (certain shortfall), MAT-EX-032 (stated
length against dated records).

## Versions, migration and rollback

| Setting | Before | Active now | Code default |
|---|---|---|---|
| `ATS_EXTRACTION_CONFIG_VERSION` | 1.1.0 | 1.2.0 | 1.0.0 |
| `ATS_MATCHING_CONFIG_VERSION` | 1.3.0 | 1.4.0 | 1.1.0 |
| `ATS_SCORING_CONFIG_VERSION` | 2.4.0 | 2.5.0 | 2.2.0 |
| `ATS_COMPATIBILITY_CONFIG_VERSION` | 1.1.0 | 1.1.0 | 1.1.0 |

Scoring 2.5.0 differs from 2.4.0 only in accepting reports of matching 1.4.0. **Matching and scoring
are changed as a pair.** To roll back, put the values of the "Before" column in `.env` and restart;
`/health/ready` shows the versions in use. A wrong pair stops the start-up. Clients need no change:
the new fields are additions.
