# Scoring configuration

File: [config/scoring/v2.2.0.yaml](../config/scoring/v2.2.0.yaml). Schema: [scoring/policy.py](../src/ats_engine/scoring/policy.py).

**Every number here is uncalibrated.** They are engineering assumptions. No data was fitted and no person has reviewed a result.

## Versions

| Version | Schema | State |
|---|---|---|
| 1.0.0 | `ScoringConfig` | Phase 1, unchanged. No longer loaded by the app since Phase 7.4; kept with its loader for old reports |
| 2.0.0 | `ScoringPolicy` | Phase 7.1, unchanged. Weights and shared rules without criteria; the compatibility score refuses it |
| 2.1.0 | `ScoringPolicy` | Phase 7.2. Same weights, thresholds and job match part; adds `compatibility.scoring`. The compatibility score works with it; the API refuses it (no job match rules) |
| 2.2.0 | `ScoringPolicy` | Phase 7.3. Everything of 2.1.0 unchanged; adds `job_match.scoring`. Code default since Phase 7.4; accepts matching 1.1.0 only |
| 2.3.0 | `ScoringPolicy` | Step 8.3. Identical to 2.2.0 (same weights, thresholds, credits, formulas, `algorithm_version` 2.2.0) except `matching_versions: [1.1.0, 1.2.0]`. Was active in step 8.3 with matching 1.2.0 |
| 2.4.0 | `ScoringPolicy` | Step 8.4. Identical to 2.3.0 except `matching_versions: [1.1.0, 1.2.0, 1.3.0]`. Was active in steps 8.4 and 8.5 with matching 1.3.0 |
| 2.5.0 | `ScoringPolicy` | Step 8.6. Identical to 2.4.0 except `matching_versions: [1.1.0, 1.2.0, 1.3.0, 1.4.0]`. **Activated in `.env`** with matching 1.4.0; roll back by setting 2.4.0 and 1.3.0 |

The extraction version (`ATS_EXTRACTION_CONFIG_VERSION`: 1.2.0 in `.env` since step 8.6, code default 1.0.0) is not part of this
pairing. Since 1.1.0 a job description with unread statements gives an `incomplete` score without bounds; no number changes.

Why not extend 1.0.0: its rules ATS-001 to ATS-041 do not exist any more, it treats "required" and "preferred" as categories, gives
every partial match half of the credit, and has thresholds for semantic similarity. A released file is never edited.

## ATS compatibility weights

| Category | Proposed weight | Rationale | Calibration status |
|---|---|---|---|
| Text accessibility | 0.30 | Without readable text nothing else can be processed | uncalibrated |
| Layout and reading order | 0.25 | Mixed or cut text changes what the document says | uncalibrated |
| Document integrity | 0.20 | Damaged, wrongly coded or doubled text reaches the reader in another form | uncalibrated |
| Section structure | 0.15 | Headings help to place information; the text stays readable without them | uncalibrated |
| Information accessibility | 0.10 | Contact details and dates are few fields, and a person can still find them | uncalibrated |

`rule_categories` gives each of the 48 rules one category. `root_cause_categories` does the same for each of the 36 causes. A test
compares both with the rule registry, so a new rule without a category fails the build.

| Category | Rule groups |
|---|---|
| Text accessibility | TEXT, OCR, copy restriction (FILE-005), pictures, text boxes, diagrams and embedded objects (GRA), notes (INT-003) |
| Layout and reading order | LYT, ORD, TAB |
| Document integrity | FILE (others), TYP, HID, doubled and repeated text (INT-001, INT-002) |
| Section structure | STR |
| Information accessibility | HDR, CON, DAT |

In 2.0.0 the rule GRA-004 stood under document integrity, although its cause `text_in_graphics` is in text accessibility.

There are no penalties. `needs_policy_findings` accepts only `exclude`.

## Compatibility criteria (`compatibility.scoring`, 2.1.0)

| Key | Value | Note |
|---|---|---|
| `compatibility_versions` | 1.1.0 | reports of other versions are refused |
| `credit` | `binary` | 1 or 0 |
| `criterion_weighting` | `equal_in_category` | |
| `warning_on_criterion`, `possible_consequence` | `unresolved` | neither a failure nor a pass |
| `advice_on_criterion` | `ignored` | |
| `prerequisites.causes`, `.rules` | 5 causes; FILE-001 to 004, TEXT-001 | must pass |
| `prerequisites.minimum_words` | 60 | provisional |
| `prerequisites.maximum_unread_page_share` | 0.5 | provisional; pages that show text which was not read |
| `criteria` | 19 | each a root cause with its rules and the property in words |
| `not_scored` | 12 causes | each with a reason |
| `descriptive_rules` | LYT-001, STR-004 | never a problem |

The schema refuses a rule or a cause without exactly one role, a criterion in another category than its rules, a category without
a criterion, and unknown keys. The complete list is in [ATS_COMPATIBILITY_SCORING.md](ATS_COMPATIBILITY_SCORING.md).

## Job match weights

| Category | Proposed weight | Rationale | Calibration status |
|---|---|---|---|
| Skills and technical competencies | 0.40 | The most frequent and most specific requirements | uncalibrated |
| Relevant professional experience | 0.30 | The second most frequent kind of requirement | uncalibrated |
| Education | 0.10 | Often replaceable by experience; extraction is less certain | uncalibrated |
| Certifications and licences | 0.10 | Rarely required; self-reported and never verified | uncalibrated |
| Other explicit job requirements | 0.10 | Soft skills, languages and duties are hard to show in a CV | uncalibrated |

The weights are not universal. `calculate_score(category_weights=…)` accepts another profile. Nothing chooses one automatically.

| Extracted requirement | Scoring category |
|---|---|
| `technical_skill`, `domain_knowledge` | skills |
| `work_experience` (general, role, skill-specific, internship) | experience |
| `education` | education |
| `certification` | certifications |
| `soft_skill`, `language`, `responsibility`, `other` | other requirements |

## Priorities

| Priority | Importance | Note |
|---|---|---|
| required | 1.0 | also listed in the summary of mandatory requirements |
| preferred | 0.5 | |
| unspecified, ambiguous | 0.5 | the job description does not say; the schema forbids treating it like "required" |
| optional | 0 | shown, costs and earns nothing |
| not_required | 0 | the schema accepts no other value |

Importance is the relative weight inside a category. It is no category of its own.

## Credit per match status

| Status | Policy | Meaning |
|---|---|---|
| confirmed | `full` | only with valid evidence, otherwise unresolved |
| partial | `measured` | no number without validated quantities; there is no default of 0.5. See below |
| related | `none` | a related skill is no equivalent |
| not_evidenced | `none_if_analysed` | no credit if the CV was read completely, otherwise unresolved |
| contradiction | `none` | |
| insufficient_information, ambiguous | `unresolved` | no credit, no deduction, lower coverage |
| not_applicable | `excluded` | leaves the denominator |

The schema has a list of allowed policies per status. A configuration cannot give full credit to anything but `confirmed`, and cannot
turn an open status into a success or a failure.

## Job match rules (`job_match.scoring`, 2.2.0)

| Key | Value | Note |
|---|---|---|
| `matching_versions` | 1.1.0 (2.3.0: 1.1.0, 1.2.0; 2.4.0: also 1.3.0; 2.5.0: also 1.4.0) | reports of other versions are refused |
| `experience_credit` | `binary` | a minimum that is not reached gives 0; `proportional` is experimental |
| `qualitative_partial` | `unresolved` | learning, limited knowledge |
| `unmet_qualification` | `none` | in progress, expired, lower, other field |
| `group_credit` | `binary` | `member_share` only for sensitivity analysis |
| `cross_category_group` | `first_stated_requirement` | |
| `duplicates`, `subsumption`, `skill_with_duration` | `count_once`, `stronger_requirement_counts`, `counted_as_experience` | |
| `priority_conflict`, `unknown_condition` | `ambiguous`, `unresolved` | |
| `unverifiable_levels`, `unverifiable_validity` | words such as *advanced*, *valid* | a confirmation stays open |
| `condition_patterns` | 5 regular expressions | must compile; no complete reading of conditions |
| `prerequisites.minimum_units` | 1 | units with weight |
| `limitations` | 7 texts | part of every result |

Only `experience_credit` and `group_credit` have a second value. Meaning of each rule: [JOB_MATCH_SCORING.md](JOB_MATCH_SCORING.md).

## Other settings

| Key | Value | Note |
|---|---|---|
| `minimum_coverage` | 0.5 for both scores | below it there is no number. Provisional |
| `display_decimals` | 1 | display only |
| `skill_specific_experience` | `same_identity_as_skill` | "Python" and "3 years of Python" are one identity |
| `logical_groups` | outermost group once; matching status decides; progress apart; conditional unresolved | |
| `mandatory_gaps` | `reported_separately` | no cap, no rejection |
| `calibration` | `uncalibrated`, no dataset, no human review | part of every result |
| `excluded_attributes` | personal characteristics | the complete list of `core/privacy.py` is enforced |

Keys with one allowed value are decisions, not switches. Another behaviour needs code, a new version and a review.

## A new version

1. Copy the file to `vX.Y.Z.yaml` and change `config_version`. Never edit a released file.
2. Change `algorithm_version` if the code calculates differently.
3. `status: calibrated` is refused without a dataset version and human review.
