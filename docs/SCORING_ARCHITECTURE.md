# Scoring architecture

Phase 7.1 built the shared foundation, step 7.2 the [compatibility score](ATS_COMPATIBILITY_SCORING.md) and step 7.3 the
[job match score](JOB_MATCH_SCORING.md). No endpoint returns a number.

A score is for experimental self-assessment and improvement of a CV. It is not a probability of an interview or of being hired, it
does not say whether a commercial ATS accepts a file, and it does not verify anyone's competence.

## Two independent scores

| | ATS compatibility | Job match |
|---|---|---|
| Question | Can software read this file? | Does the CV show evidence for the requirements? |
| Job description | never needed | always needed; without one: `not_applicable`, no value |
| Input | `ATSCompatibilityReport` | `JobExtractionResult` and the match report, through `scoring_report` |
| Interface | `ATSCompatibilityScorer.score(report, policy)` | `JobMatchScorer.score(job, report, policy)` |
| Never uses | skills, experience, level of qualification | document findings, similarities, model outputs |

There is no combined score. The two interfaces have no common input but the policy.

## Parts

    compatibility report ─ scoring_input ─► eligibility.py ─► compatibility.py ─┐
                                                                              ├─► aggregation.calculate_score ─► ScoreResult
    match report ─ scoring_report ─► requirements.py ─► job_match.py ─────────┘
                                     normalization.py ─────┘
                                           policy.py (config/scoring/) ─► all of them

| Module | Work |
|---|---|
| [domain/scoring.py](../src/ats_engine/domain/scoring.py) | result models and their rules |
| [scoring/policy.py](../src/ats_engine/scoring/policy.py) | schema of the policy |
| [scoring/config.py](../src/ats_engine/scoring/config.py) | Phase 1 schema, shared loader and weight check |
| [scoring/aggregation.py](../src/ats_engine/scoring/aggregation.py) | score, coverage, bounds, availability, breakdown, rounding |
| [scoring/eligibility.py](../src/ats_engine/scoring/eligibility.py) | one entry per root cause; eligible and withheld as two types |
| [scoring/compatibility.py](../src/ats_engine/scoring/compatibility.py) | prerequisites, the state of each criterion, excluded findings |
| [scoring/requirements.py](../src/ats_engine/scoring/requirements.py) | units, identities, credit policy, mandatory summary |
| [scoring/normalization.py](../src/ats_engine/scoring/normalization.py) | which statements of a job ask for the same thing, or for more |
| [scoring/job_match.py](../src/ats_engine/scoring/job_match.py) | credit, merging, warnings, prerequisites of the job match score |

All of it is pure Python: no file except the policy, no network, no model, no web framework, no parser. A test checks the imports.

## Result

`ScoreResult` of Phase 1 was extended. Old results stay valid.

| Field | Content |
|---|---|
| `value`, `rounded_value` | full precision and display value, or none |
| `status` | see below |
| `coverage` | total and evaluated weight, ratio, number of criteria per state, uncertain categories, gaps |
| `bounds` | lowest and highest result of the open criteria |
| `components` | per category: configured and applied weight, value, points |
| `contributions` | per criterion: state, credit, applied weight, points, reason, root cause, place of the evidence |
| `mandatory` | required groups: confirmed, unsatisfied, unresolved (job match only) |
| `prerequisites` | conditions for a number; with an unmet one the schema refuses a value |
| `excluded_findings`, `recommendations`, `limitations` | what costs nothing and why; advice; what the engine cannot see |
| `warnings`, `missing_information` | what a reader must know |
| `calibration`, `config_version`, `algorithm_version` | where the numbers come from |

Excluded and unknown criteria are `contributions` with their state. Evidence is a rule or requirement id, page, block and span: the
text of the CV is not copied.

| Status | Meaning | Value |
|---|---|---|
| `computed` | every applicable criterion was evaluated | yes |
| `incomplete` | some are open; a result with open criteria cannot be `computed` | yes |
| `insufficient_information` | coverage below the provisional minimum, or a prerequisite is missing | no |
| `unavailable` | nothing to calculate with, such as an unreadable file | no |
| `not_applicable` | no job description, or no criterion applies | no |

## Criterion states

| Criterion state | Scoring treatment | Coverage treatment |
|---|---|---|
| evaluated | credit counts | in total and evaluated weight |
| unknown | no credit, no deduction; widens the bounds | in total weight only |
| not_evaluated | same | in total weight only |
| unsupported (the engine cannot check it, and it matters) | same | in total weight only |
| not_applicable | left out | left out, number shown |
| disabled (diagnostic) | left out | left out, number shown |

Something that matters but has no criterion is named in `gaps`. It makes the score incomplete and removes the bounds.

## Eligibility and root causes

* The compatibility analysis decides what is eligible (Phase 6.1). Scoring does not repeat or change it.
* `group_root_causes` returns `EligibleCause` for independent demonstrated failures and `WithheldCause` for everything else. A
  function that asks for the first type cannot get a warning, a portability risk or advice.
* A cause appears once and has one category, whatever number of rules found it. Independent causes stay apart.
* Possible consequences are named at the cause (`possible_consequences`) and stay withheld.
* Photos, charts, colours and tables by themselves produce no eligible cause. Missing experience or certificates are no finding.

## Requirements and logical groups

A **unit** is a requirement or an outermost group with everything in it. A unit gets one weight; members get none of their own.

| Group | Satisfied if | Unit |
|---|---|---|
| AND (`all_of`) | all members are confirmed | one |
| OR (`any_of`), "degree or experience" | one is confirmed | one |
| at least *n* | *n* different members are confirmed | one |
| nested | decided from the inside to the outside | the outermost group |
| circular | open | one, nothing is lost |
| conditional | confirmed if evidenced; otherwise open, because nobody knows whether the condition holds | unchanged |

The matching engine decides satisfaction ([groups.py](../src/ats_engine/matching/groups.py)), and its status stays visible. The job
match score applies the same logic to the credits of the members, because a confirmed member can be open for the score.
`satisfied` (yes, no, open) is separate from progress, which `member_statuses` shows. Two of three confirmed AND members are progress,
not satisfaction.

`identities` names what a unit is about. `repeated_identities` finds one thing in several units, and `calculate_score` refuses two
applicable criteria with one identity. This happens in practice: for "Python is required" and "3 years of experience with Python" the
extraction returns three requirements about Python. `merge_units` in `job_match.py` counts them once.

## Missing categories

| Situation | Treatment |
|---|---|
| The job description does not ask for it | no criterion; the weight goes to the others; no credit for having it |
| It asks, and the CV shows nothing | a criterion without credit |
| It may ask, but extraction was not reliable | `uncertain_categories`: lower coverage, no bounds, `incomplete` |
| Optional or not required | weight 0 |

## Mandatory requirements

`mandatory_summary` lists every unit with an explicit "required": confirmed, unsatisfied or unresolved, with the requirement's text
and the place of the evidence. It stands next to the value, so a high value cannot hide a gap. It is no cap and no rejection. A
later cap would need its own configured, calibrated policy.

## Fairness

Gender, ethnicity, religion, age, nationality, marital status, disability, health, politics, family, photos, and the prestige of
employers or schools are no input. There is no field for them, and the policy must list them as excluded. Compatibility never sees the
level of qualification.

## Limits

* Weights, importances and thresholds are assumptions. A difference between two scores has no proven meaning.
* No label was reviewed by a person, and no real CV was used.
* Errors of parsing, extraction, matching and analysis go into a score unseen. The bounds do not include them.
* Conditions such as "if you work remotely" are not always recognised by the extraction. The job match score looks for visible cues and
  leaves such a requirement open; unusual wordings are missed.
