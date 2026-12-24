# Evidence eligibility (step 8.3)

Matching policy 1.2.0 decides, before any requirement is matched, which text of a CV may count
as evidence. The decision is shared: skills, experience, education, certifications, logical
groups, the confirmation guard and the semantic advisory all read the same eligible profile.
No model and no network are involved. Policies 1.0.0 and 1.1.0 have no eligibility section and
behave exactly as before.

Code: `src/ats_engine/eligibility/` (assessor, visibility, copied, keywords),
`src/ats_engine/domain/eligibility.py`, the `eligibility:` section of
`config/matching/v1.2.0.yaml`, and the guards MAT-SG-009 / MAT-SG-010 in
`src/ats_engine/matching/safeguards.py`.

## Flow

```
upload ─► parse once ─► probe once (pypdfium2 / lxml, as for compatibility)
                │               │
                ▼               ▼
           CV extraction   hidden / possibly hidden text items
                │               │
                ├──── copied job-description lines
                ├──── keyword collections
                ▼
        EligibilityMap: regions over the normalised CV text
                │
                ▼
   eligible profile = CV profile without mentions and records inside ineligible
   or uncertain regions ─► every matcher ─► guard ─► merge with the whole-profile decision
```

When a CV has no region, matching runs once, as in 1.1.0. When it has one, every requirement is
decided twice: on the eligible profile (the decision kept) and on the whole profile (only to
name the evidence that was set aside). Eligibility can only remove support. It never raises a
status, never changes a weight, and never turns an open criterion into an absent one.

## States and classes

Each region and each piece of evidence carries:

| field | meaning |
|---|---|
| `state` | `eligible`, `ineligible` (may not count) or `uncertain` (visibility unknown) |
| `evidence_class` | see below |
| `reason_code` | `ELG-<area>-<nnn>` |
| `explanation` | one plain sentence |
| `span`, `page_number`, `bbox`, `section` | where the text is (region) |
| `sources` | the check that found it, e.g. `probe:same_colour`, `parser:font`, `job_description` |

Evidence classes of eligible evidence (from the context the extractor found):

| class | from | can confirm |
|---|---|---|
| `professional_experience` | job entries, experience and responsibility matchers | everything it states |
| `practical_experience` | described activity | practical use |
| `project_experience` | academic or personal projects | practical use, not professional use (MAT-SG-010) |
| `self_reported_skill` | skills list, summary, other own statements | knowledge; not practical use (MAT-SG-009), not a duration |
| `credential` | degree, certificate, language records | the credential (not verified) |
| `training_or_learning` | courses, learning | as before (partial where 1.1.0 gave partial) |
| `unsupported_claim` | negated, uncertain, third-party, unclassified mentions | nothing (as before) |

Classes of regions: `hidden_text`, `uncertain_visibility`, `copied_job_description`,
`keyword_collection`.

## Reason codes

| code | state | rule |
|---|---|---|
| ELG-OK-001 | eligible | visible text with no reason to exclude it |
| ELG-HID-001 | ineligible | marked invisible: PDF render mode 3 (outside a scan page), DOCX `w:vanish` |
| ELG-HID-002 | ineligible | the colour of its background (white on white, PDF fill opacity 0, DOCX colour = shading) |
| ELG-HID-003 | ineligible | completely outside the page box |
| ELG-HID-004 | ineligible | an opaque filled shape drawn over the text on the same page |
| ELG-VIS-001 | uncertain | contrast below 2:1 against a known background |
| ELG-VIS-002 | uncertain | font below 4 pt |
| ELG-VIS-003 | uncertain | a picture drawn over the text (transparency unknown) |
| ELG-JD-001 | ineligible | a line that repeats the job description and says nothing of the candidate's own |
| ELG-KW-001 | ineligible | a section headed "Keywords", "Tags", "ATS keywords", … or a "Keywords:" line |
| ELG-KW-002 | ineligible | ≥ 4 skill names in a row separated only by spaces, outside a skills section |

Match rule ids added by 1.2.0:

| rule | effect |
|---|---|
| MAT-EL-001 | some text that mentions the requirement was not counted; it is listed under `observations` with its eligibility |
| MAT-EL-002 | the only support has unknown visibility: `insufficient_information` (open), never `not_evidenced` |
| MAT-SG-009 | practical experience is asked for, no duration is given, and all support is self-reported: `partial` |
| MAT-SG-010 | professional use is asked for, no duration is given, and all support is project work: `partial` |

## Visibility

The compatibility probe already finds invisible, same-colour, low-contrast and tiny text and
measures contrast against the background it can see (WCAG ratio). Step 8.3 adds to the probe
only what eligibility needs: text drawn under an opaque shape or a picture, the paragraph
context of DOCX runs (to place them in the parsed text), and PDF text below 4 pt from the
parser's font sizes. Compatibility rules and scores are unchanged.

Not excluded, by design and by test: white text on a dark bar or cell, coloured text, running
headers and footers, decorative lines, tables and columns, and the invisible text layer of a
scanned page (a page covered by one picture with invisible text over it is treated as OCR
output). When the background cannot be determined (pictures, nested forms, table styles the
probe does not read) the text counts as visible and a note says so in the report.

## Copied job-description text

A CV line is compared with the whole job description by its longest shared run of words
(normalised, trigram index). A line is copied when at least 90 % of its words (and at least 3)
are one run of the job description, and either it carries a requirement marker ("required",
"preferred", "must have", "the ideal candidate", …) or it has no sign of ownership and has at
least 6 words. Ownership: the line starts with a first-person or work word ("I", "My", "Built",
"Led", "Used", …) or lies inside a dated job, project or education entry. Neighbouring lines that
are fully shared and show no ownership extend the region, so a pasted block of short
requirement lines ("Knowledge of Kubernetes") is caught through its longer lines. All lists are
in `config/matching/v1.2.0.yaml`.

Kept on purpose: tailoring in the candidate's own sentences, a skills list that uses the
advert's words, and a job bullet that shares a phrase. Copied text is never evidence of anything,
but the same skill stated elsewhere in the CV still counts.

Limits: paraphrased copies are not detected; a short copied fragment inside an own sentence
is kept; a fully copied bullet inside a dated job entry is kept (ownership wins).

## Keyword collections

A section under a keyword heading, an inline "Keywords:" line, and a space-separated run of
four or more skill names outside the skills, soft skills, languages and certifications sections
are excluded. Skills sections, comma or bullet lists, tables ("Databases: PostgreSQL, MySQL"),
long relevant lists and skills inside project or job text are never excluded. A CV is never
penalised for listing many skills; repeated text earns nothing because each skill is one
criterion and counts once (as in 1.1.0).

## What a piece of evidence establishes

| CV evidence | Requirement | 1.2.0 |
|---|---|---|
| skills list | knowledge of Python | confirmed |
| skills list | professional Python experience | partial (MAT-SG-005, as 1.1.0) |
| skills list | experience with Python | partial (MAT-SG-009; 1.1.0: confirmed) |
| skills list | 3 years of Python | duration not established (MAT-EX-021) |
| learning React | professional experience with React | partial |
| developed React dashboards | experience with React | confirmed |
| expert in Docker | 5 years of Docker | duration not established |
| university project with Docker | practical Docker experience | confirmed (project experience) |
| university project with Docker | professional Docker experience | partial (MAT-SG-010; 1.1.0: confirmed) |

No proficiency and no duration is ever inferred from a skills list or a claim of expertise, and
basic knowledge never needs a job.

## API

Backward-compatible additions only:

* `MatchEvidence.eligibility` on every `cv_evidence` and `observations` item (matching report);
* `evidence_eligibility` (report) on `POST /api/v1/matching/analyze`, with the excluded text in
  `snippet`, and on `POST /api/v1/scoring/job-match` and `/analyze` without it (`snippet: null`);
* `null` under policies 1.0.0 / 1.1.0.

`/api/v1/scoring/compatibility` has no job and no eligibility report; its score is unchanged.
Uncertain evidence is never called fraudulent: reports say what could not be seen, not why.
