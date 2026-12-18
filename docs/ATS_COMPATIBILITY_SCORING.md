# ATS compatibility score

A number from 0 to 100 for one question: **how much of what this engine can check about reading the file is in order?** It needs
no job description and reads no property of the candidate.

It is no probability, no statement about a commercial ATS, and no accuracy. All weights and thresholds are **uncalibrated**
assumptions. No endpoint returns it yet (step 7.4).

```python
from ats_engine.scoring import load_scoring_policy
from ats_engine.scoring.compatibility import POLICY_VERSION, CompatibilityScorer

policy = load_scoring_policy(config_dir, POLICY_VERSION)  # 2.1.0
result = CompatibilityScorer().score(report, policy)  # report: ATSCompatibilityReport
```

Code: [scoring/compatibility.py](../src/ats_engine/scoring/compatibility.py). Policy:
[config/scoring/v2.1.0.yaml](../config/scoring/v2.1.0.yaml). Decisions: [ADR-0018](adr/0018-compatibility-score-by-root-cause.md).

## Five things that are kept apart

| Thing | Example |
|---|---|
| Criterion (fixed list in the policy) | `column_order`: columns are read one after the other |
| Rule (Phase 6) | ORD-001, ORD-003 |
| Outcome of a rule in this document | ORD-001 `fail` |
| Evidence | page 1, block 4 |
| State and credit of the criterion | `evaluated`, 0 |

The list never depends on the document. A clean document therefore has criteria that were met, and 100 means "everything that
applies was checked and nothing was broken", not "no finding was made".

## The 19 criteria

| Category | Weight | Applicable criteria (rules) | Scoring policy |
|---|---|---|---|
| Text accessibility | 0.30 | `scanned_pages` (TEXT-002, OCR-001, GRA-001), `text_as_outlines` (TEXT-003), `text_in_graphics` (GRA-003, GRA-004), `text_in_notes` (INT-003) | equal parts of the category |
| Layout and reading order | 0.25 | `column_order` (ORD-001, ORD-003), `page_edge` (LYT-002), `overlapping_text` (LYT-003), `table_text` (TAB-001) | same |
| Document integrity | 0.20 | `page_failed` (FILE-007), `unmapped_text` (TYP-001), `wrong_encoding` (TYP-002), `letter_spacing` (TYP-003), `missing_spaces` (TYP-004), `broken_words` (TYP-006), `duplicate_text` (INT-001) | same |
| Section structure | 0.15 | `section_headings` (STR-001 to 003) | same |
| Information accessibility | 0.10 | `contact_details` (CON-001), `date_format` (DAT-001, DAT-002), `detached_dates` (DAT-004) | same |

Every one of the 48 rules and 36 root causes has exactly one role. The schema refuses a policy that forgets one.

| Role | Causes | Effect |
|---|---|---|
| Criterion | 19 | credit 1, credit 0, or open |
| Prerequisite | 5: `file_type`, `file_damaged`, `password_protected`, `engine_limit`, `no_text` | without them there is no number |
| Not scored, with a written reason | 12: for example `hidden_text`, `low_contrast`, `text_boxes`, `nested_tables`, `stored_order`, `content_in_header` | listed in `excluded_findings` |
| Descriptive rules | LYT-001, STR-004 | nothing |

## State of a criterion

The first line that fits decides.

| Situation | State | Credit |
|---|---|---|
| The cause is an eligible issue (a demonstrated failure with a cause of its own) | evaluated | 0 |
| One of its rules is switched off | disabled | none |
| The failure can be a consequence of another issue | unknown | none |
| There is only a warning | unknown | none |
| All its rules do not apply, or gave only advice | not applicable | none |
| A rule found a problem that belongs to another cause | unknown | none |
| **Every** rule that applies ran and passed | evaluated | 1 |
| A rule came to no result | unknown | none |
| A check needs something this engine lacks (rendering, OCR) | unsupported | none |
| A check did not run | not evaluated | none |

There is no partial credit and no number per severity: nothing exists that could justify one. A warning is no failure and no pass.

## One problem counts once

The analysis groups findings by root cause, and a criterion *is* a root cause. Three rules or forty pages with the same cause cost
the same as one. `occurrences` shows how many places there are. Two causes are two criteria, and both cost something.

A disadvantage: one bad page and ten bad pages of the same kind cost the same, as long as there is a number.

## Calculation

The shared [formulas](SCORING_MATHEMATICS.md). With *n* applicable criteria in a category of weight *W*, each weighs *W / n*:

    score    = 100 × (weight of met criteria) / (weight of met and broken criteria)
    coverage = (weight of met and broken criteria) / (weight of all applicable criteria)
    bounds   = the open criteria all broken … all met

What a single broken criterion costs, if everything else is met and known (PDF without tables / DOCX without tables):

| Criterion | PDF | DOCX (rendered) |
|---|---|---|
| `section_headings` | 15.0 | 15.0 |
| `scanned_pages` | 15.0 | 10.0 |
| `text_as_outlines` | 15.0 | – |
| `text_in_graphics`, `text_in_notes` | – | 10.0 |
| `column_order` | 8.3 | – |
| `page_edge`, `overlapping_text` | 8.3 | 12.5 |
| `contact_details`, `date_format`, `detached_dates` | 3.3 | 3.3 |
| each criterion of document integrity | 2.9 | 4.0 |

These prices follow from equal parts. Nobody has judged them. That a lost footnote costs three times as much as unreadable letters
is not a finding about CVs; it is the result of few criteria in one category and many in another. Calibration has to look at this first.

## When there is no number

| Condition | Status |
|---|---|
| FILE-001 to 004 or TEXT-001 did not pass on a file that could not be opened | `unavailable`, no criteria |
| The document was opened, but TEXT-001 did not pass | `insufficient_information` |
| Fewer than 60 words were read | `insufficient_information` |
| More than half of the pages show text that was not read | `insufficient_information` |
| Coverage below 50 % | `insufficient_information` |

60 words, half of the pages and 50 % are provisional and can be configured.

**A scan without OCR** gets no number: not 0, because nobody read it, and not 100. The result shows the broken criterion
`scanned_pages`, its need for OCR, the open criteria, and first the advice to export a file with real text. Whether a commercial
system has OCR is unknown, and the result does not claim anything about it.

**Some pages are scans:** there is a number for the pages that were read, the status is `incomplete`, the missing pages are named,
and there are **no bounds**, because the unread pages can contain any other problem. The coverage counts criteria, not pages, so it can
still say 100 % here. Always show `missing_information` with it.

**A page with a photo, a chart or a drawing** costs nothing. `scanned_pages` stays open, because nobody knows whether the picture
contains text.

## What the result shows

| Field | Content |
|---|---|
| `contributions` | per criterion: category, weight, credit, points, state, reason, rules, root cause, place of the evidence, `occurrences`, `requires`, `recommendation` |
| `components` | per category: weight, value, points, coverage, bounds |
| `coverage` | evaluated, open and excluded weight, ratio, number per state |
| `prerequisites` | each condition, met or not, with its reason |
| `excluded_findings` | what was found and costs nothing, and why |
| `recommendations` | the advice of the analysis, ordered: prerequisite, demonstrated failure, open, not scored |
| `limitations` | what the engine cannot see, and which criteria that weakens |
| `calibration` | uncalibrated, no dataset, no human review |

No text of the CV is copied, only page, block and span. The number can be recalculated from the JSON alone; a test does this for every
test document. No recommendation promises points.

## Examples

| Document scenario | Score | Coverage | Lower bound | Upper bound | Availability |
|---|---|---|---|---|---|
| PDF, everything in order | 100.0 | 100 % | 100.0 | 100.0 | computed |
| PDF, e-mail address unreadable | 96.7 | 100 % | 96.7 | 96.7 | computed |
| PDF, columns mixed | 90.2 | 85 % | 76.7 | 91.7 | incomplete |
| DOCX, everything in order | 100.0 | 75 % | 75.0 | 100.0 | incomplete |
| DOCX, text in footnotes | 86.7 | 75 % | 65.0 | 90.0 | incomplete |
| PDF with a chart page | 100.0 | 85 % | 85.0 | 100.0 | incomplete |
| PDF, second page is a scan | 85.0 | 100 % | none | none | incomplete |
| PDF, full scan | none | 32.9 % | none | none | insufficient information |
| Damaged file | none | none | none | none | unavailable |

The third line by hand. Applicable: two text criteria (0.15 each), three for layout (0.0833 each), seven for integrity (0.0286 each), one
for structure (0.15), two for information (0.05 each). `column_order` is broken. `section_headings` is open, because mixed columns
can hide headings.

    evaluated = 1 − 0.15 = 0.85            coverage = 85 %
    met       = 0.85 − 0.0833 = 0.7667     score    = 0.7667 / 0.85 = 90.2
    lower     = 76.7                       upper    = 76.7 + 15 = 91.7

## Word files

A DOCX has no pages before it is rendered, so `page_edge` and `overlapping_text` are unsupported. They matter, so they stay in the
coverage: a flawless DOCX reaches 75 % (83 % with a table) and is always `incomplete`. This is a limit of the engine, not of the file.
**Do not compare the score of a PDF with the score of a DOCX without their coverage.**

## Limits

Inside the criteria and visible as open: pages that are pictures, warnings, page geometry of Word files.

Outside the criteria, listed in `limitations`, and **able to make a score too high**:

* columns whose lines the file itself stores side by side
* letters that are missing without a trace
* text inside a picture that is not a full page; text under shapes; skill levels drawn as bars
* quality of OCR; the behaviour of any commercial ATS

See the [report](PHASE7_2_REPORT.md) for the measured effect. No bound contains these errors.
