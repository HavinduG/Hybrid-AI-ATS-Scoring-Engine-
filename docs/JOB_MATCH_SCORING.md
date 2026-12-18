# Job match score

How much of what one job description asks for is documented in one CV. A number from 0 to 100, or no number.

It is **uncalibrated** and for experimental self-assessment. It is no probability of an interview or of being hired, no proof of
competence, and no ranking: scores for different job descriptions have different criteria and cannot be compared. It is separate from
the [compatibility score](ATS_COMPATIBILITY_SCORING.md), and there is no combined score. No endpoint returns it.

```python
from ats_engine.scoring.job_match import JOB_POLICY_VERSION, JobMatchScorer

policy = load_scoring_policy(config_dir, JOB_POLICY_VERSION)  # 2.2.0
result = JobMatchScorer().score(job_extraction_result, match_report, policy)
```

Code: [job_match.py](../src/ats_engine/scoring/job_match.py) (credit, merging, result) and
[normalization.py](../src/ats_engine/scoring/normalization.py) (which statements ask for the same thing). Policy:
[v2.2.0.yaml](../config/scoring/v2.2.0.yaml). Decisions: [ADR-0019](adr/0019-job-match-credit-and-merging.md). Measurements:
[PHASE7_3_REPORT.md](PHASE7_3_REPORT.md).

## Steps

1. **Units.** A requirement, or an outermost logical group with everything in it ([requirements.py](../src/ats_engine/scoring/requirements.py)).
2. **Credit.** Each unit gets a credit or stays open. A credit can only be more careful than the decision of the matching engine. That
   decision stays visible as `match_status`.
3. **Merging.** Equal and implied statements count once.
4. **Arithmetic.** `calculate_score`, the same function as for compatibility ([formulas](SCORING_MATHEMATICS.md)).

Input is the extracted job description and the matching report through `scoring_report()`. Candidates, similarities and experimental
statuses of a semantic mode are not in it. Reports of another job or of another matching version are refused. Nothing is parsed, no
model is loaded, no request is made.

## Categories

| Category | Weight | Applicable requirements | Scoring policy |
|---|---|---|---|
| Skills | 0.40 | technical skills, domain knowledge | confirmed or not; a named level stays open |
| Experience | 0.30 | years: general, role, skill, internship | minimum reached or not; months are shown |
| Education | 0.10 | degrees, fields | completed and matching or not |
| Certifications | 0.10 | certificates, licences | held or not; "valid" stays open |
| Other requirements | 0.10 | soft skills, languages, duties, everything else | confirmed or not |

Inside a category the weight is shared by importance: required 1, preferred, unspecified and ambiguous 0.5, optional and not required 0.
A category the job does not ask for has no criterion. Its weight goes to the others, and having such a qualification earns nothing.

## Credit

| Requirement status | Credit policy | Coverage treatment |
|---|---|---|
| confirmed | 1 with valid evidence, unless the statement asks for more than the report shows (below) | evaluated, otherwise open |
| partial, months measured and too short | 0; `proportional` (months / required months) is an experimental option | evaluated |
| partial, stated maximum exceeded | 0 | evaluated |
| partial, degree or certificate in progress, expired, lower or in another field; language level too low | 0 | evaluated |
| partial, anything else: learning, limited knowledge, another role, length of use unknown | none | open |
| related | 0; named in the explanation | evaluated |
| not evidenced | 0 if the CV was read completely | evaluated, otherwise open |
| contradiction (stated and denied in one scope) | 0 | evaluated |
| insufficient information, ambiguous | none | open |
| not applicable, optional, not required | none | left out |

There is no default of 0.5. "Not evidenced" means missing documentation and is no proof that someone cannot do it.

**Confirmed, but open.** The report cannot show these things, so the score does not claim them (warning SCO-105):

* a level above basic: "advanced Python", "Java (expert)";
* a length of time in the statement that was not extracted, or one that may belong to a skill named next to it: "PostgreSQL and 2 years of Go";
* a valid or current certificate;
* professional years with a skill, when no evidence comes from a job.

**Conditions.** "Kubernetes is required if working remotely" stays open (SCO-102), because nobody knows whether it applies. The
extraction does not mark conditions, so the policy has five patterns for visible cues such as *if*, *only for*, *required for the
cloud team*. They are a safeguard and no complete reading of conditional language. A caller who knows the answer passes
`applicability={"req-002": True}` or `False`.

**Months.** The months come from the matching engine: own experience, no double counting of overlaps, no internship, no study project. The
length of a job says nothing about the length of using a skill. Progress stays visible as `required_months` and `evidenced_months`, and
the minimum stays unmet in the mandatory summary, under either policy.

**Ranges.** "3 to 5 years" excludes nobody above 5. "Up to 5 years" does.

## Groups

The outermost group is one unit. "And" needs all, "or" needs one, "at least two of" needs two *different* members, nested groups are
decided from the inside. A group is satisfied (1), not satisfied (0) or open, which happens only if an open member could still change
the answer. `member_credits` shows progress and gives no points. Unused alternatives cost nothing, and more than enough earns nothing. Circular
groups and a minimum nobody can reach stay open.

"Degree or equivalent experience" counts in the category of what the job description names first. The CV has no influence on that.

## Repeated statements

| Relation | Example | Treatment |
|---|---|---|
| Exact duplicate | "Python is required" twice | once |
| Alias | "PostgreSQL", "Postgres" | once |
| Extraction artifact | "3 years of Python" is extracted as years and as a skill; a duty and the skill named in it | once; the years count in experience, the duty as its skill |
| Implied by a stronger one | "Python" next to "3 years of Python" or "Advanced Python" | the stronger one counts, if it is at least as important |
| Independent | Java and JavaScript, AWS and Azure, "advanced Python" and "3 years of Python" | counted separately |
| Overlapping, relation unclear | "Python or Java" and "Python and Go" | counted separately, warning SCO-103 |
| Same thing, two priorities | required in one place, preferred in another | once, as *ambiguous*, warning SCO-101; never as required |

Requirements are compared by identity and fixed logic, never by similarity. Merged statements stay in the result with their ids, priority
and the kind of merge. Nothing from the CV influences which statements are merged.

A consequence of the fourth row: with "Python is required" and "3 years of Python is required", two years of Python give no credit for
either. The mandatory summary shows 24 of 36 months.

If the weight of an ambiguous priority were decided differently, the result would change. Coverage and bounds do not include that.

## When there is no number, or no bounds

| Situation | Result |
|---|---|
| No job description | `not_applicable` |
| No matching report, or the CV could not be read | `unavailable`, and no zero |
| No requirement with weight | `insufficient_information`, and not 100 |
| Less than 50 % of the weight evaluated | `insufficient_information` |
| Job description without headings, or a statement nobody understood | value, but no bounds |
| Job description cut off | value, no bounds, all categories uncertain |

## Result

Each entry in `contributions` has the credit, the applied weight, the points, the reason, the place of the evidence, the rule ids and
`job`: original requirement ids, normalised identity, priority, unchanged match status, group members, months, condition and merged
statements. The text of the CV is not copied.

`mandatory` lists every unit that is explicitly required: confirmed, unsatisfied or unresolved, whether the CV denies it, whether it has
a condition, months, what is open, evidence. It stands next to the value. It is no cap and no rejection.

| Warning | Meaning |
|---|---|
| SCO-101 | one requirement with different priorities |
| SCO-102 | a condition whose truth is unknown |
| SCO-103 | one subject in several different requirements |
| SCO-104 | required and not met |
| SCO-105 | confirmed by matching, but the statement asks for more |

## Worked example

Job: Python required, Java required, 4 years of Python preferred, 2 years of software development required, Bachelor's degree required.
CV: Python (2 years), a job of 25 months, a Bachelor's degree.

| Unit | Share of the whole | Credit | Points |
|---|---|---|---|
| Python | 0.4 / 0.8 × 1/2 = 0.25 | 1 | 25 |
| Java | 0.25 | 0 | 0 |
| 4 years of Python (preferred), 24 of 48 months | 0.3 / 0.8 × 0.5 / 1.5 = 0.125 | 0 | 0 |
| 2 years of software development | 0.3 / 0.8 × 1 / 1.5 = 0.25 | 1 | 25 |
| Bachelor's degree | 0.1 / 0.8 = 0.125 | 1 | 12.5 |

Value 62.5, coverage 100 %, bounds 62.5 to 62.5. Mandatory: 3 confirmed, 1 unsatisfied (Java).

## Limits

* **False confirmations reach the score with full credit.** On two harder synthetic sets 79.5 % and about 73 % of the confirmations
  were right. "Received weekly Tableau reports" still counts as Tableau. This blocks any release and cannot be repaired by arithmetic.
* A requirement that was not extracted is in no weight, no coverage and no bound.
* Weights, importances and thresholds are assumptions. Nobody has reviewed a result, and no real CV was used.
* With the binary default, 35 of 36 months and 1 of 36 months give the same credit. The months show the difference.
* Language levels, soft skills and duties are often open, so coverage is often below 80 %.
