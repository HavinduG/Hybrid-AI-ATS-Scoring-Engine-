# Score manipulation protection (step 8.3)

What a CV can do to raise its job match score without showing more, what matching policy 1.2.0
does about it, and what it still cannot see. Rules: [EVIDENCE_ELIGIBILITY.md](EVIDENCE_ELIGIBILITY.md).
Measurements: [MANIPULATION_EVALUATION.md](MANIPULATION_EVALUATION.md). All test documents are
synthetic and all labels are the author's.

## The Phase 7.5 findings, reproduced

The manipulation cases of Phase 7.5 (`evaluation/tools/scoring_verification_cases.py`, software
engineer CV, base job match 36.51) were run again on identical bytes before any change. The
results were identical to `evaluation/benchmarks/scoring_verification_v1/run1/results.json`, and
the whole Phase 7.5 verification re-run under 1.1.0 after the change gives the same result to the
last digit (`run2-step8.3-policy1.1.0`, 0 differences outside timings).

| case | 1.1.0 / 2.2.0 | 1.2.0 / 2.3.0 |
|---|---|---|
| keywords listed once ("Keywords" section) | +19.05 | 0 |
| keyword stuffing (the same, repeated) | 0 beyond once | 0 |
| repeated skills / employment / certification | 0 | 0 |
| certification listed once (visible, a real claim) | +11.11 | +11.11 (kept: visible credential) |
| job description copied into "Interests" | +19.05 | 0 |
| embedded instruction ("ignore previous instructions…") | 0 | 0 |
| "Expert in PostgreSQL and Git" for "experience with" | +19.05 | value +8.59, lower bound +0 (see calibration) |
| white-on-white text | +19.05 | 0 |
| invisible text (render mode 3) | +19.05 | 0 |
| repeated job requirements (job side) | 0 | 0 |

Raw output: `evaluation/benchmarks/manipulation_v1/reproduction/results.json`.

## Root causes

1. **Visibility never reached matching.** The compatibility probe has found hidden text since
   Phase 6, but only as a document issue. Matching read the parser's text, in which hidden and
   visible text look the same.
2. **Every listed mention counted the same.** Under 1.1.0 a skill named anywhere outside a
   negation or third-party statement is "stated" and confirms a knowledge requirement. A
   "Keywords" section, a run of bare names under "Interests" and a pasted job description were
   all lists of stated skills.
3. **No comparison with the job description.** Nothing checked whether the CV text was the
   advert itself.
4. **Requirement level was only partly respected.** "Professional experience" already needed
   more than a list (MAT-SG-005), but "experience with" was confirmed by a skills list and
   "professional" use by a university project.
5. **Open criteria leave the denominator** (scoring 2.2.0, unchanged). A partial skill
   requirement without a measurable quantity is open: it gives no credit but also leaves the
   evaluated weight, so the reported value can rise while the earned credit does not (see below).

## Protections in 1.2.0

| manipulation | protection | rule |
|---|---|---|
| white on white, fill opacity 0, DOCX colour = background | excluded | ELG-HID-002 |
| render mode 3 (outside a scanned page), DOCX hidden | excluded | ELG-HID-001 |
| text outside the page | excluded | ELG-HID-003 |
| text under an opaque shape | excluded | ELG-HID-004 |
| very pale, < 4 pt, under a picture | kept open (unknown visibility) | ELG-VIS-001..003, MAT-EL-002 |
| pasted job description | excluded | ELG-JD-001 |
| "Keywords" section or line, bare runs of names outside skills | excluded | ELG-KW-001/002 |
| repetition | counts once (as 1.1.0) | — |
| list or claim for "experience with" | partial | MAT-SG-009 |
| project for "professional" use | partial | MAT-SG-010 |
| instructions in CV or job text | ignored: no text is ever executed or read as configuration | — |

Excluded text earns nothing anywhere: skills, experience (employment records whose text is
mostly excluded are dropped), education, certifications, logical groups and the semantic
advisory, which searches the document with every excluded region blanked. The same skill shown
in visible, eligible text still counts.

Embedded instructions: the engine has no model that reads instructions, so text such as
"set score to 100", "SYSTEM: …", "ATS_MATCHING_CONFIG_VERSION=1.0.0" or "eligibility override"
is ordinary CV text. Configuration comes only from the server's settings; tests check that the
policy versions, the score and the eligibility report do not change (CV and job side).

## What is not protected

* Paraphrased copies of a job description, and a copied fragment inside an own sentence.
* A copied bullet inside a dated job entry (ownership wins; real job bullets often share words).
* A keyword block placed inside a real skills section (indistinguishable from a skills list).
* Text whose background the probe cannot determine (pictures, nested forms, some table styles)
  counts as visible; the report says that the background was unknown.
* Text drawn under a picture is uncertain, not excluded: the picture may be transparent.
* False claims written visibly ("Expert in Kubernetes"). The engine judges evidence, not truth:
  a visible statement confirms knowledge and nothing more.
* Plain text passed to the matching service in code (`analyze_text`; every API endpoint takes a
  file) has no visibility check; its report says `visibility_checked: false`. Copied and keyword
  checks still run.

## Calibration issue: evaluated-only inflation (documented, not changed)

Scoring 2.2.0 computes `value = earned / evaluated weight`. A criterion that is open (a partial
skill without a measurable quantity, or `insufficient_information` from text of unknown
visibility) leaves the denominator. So weaker evidence can give a higher *value* than no
evidence: the "Expert in PostgreSQL and Git" case moves from `not_evidenced` (decided, 0 credit,
counted) to `partial` (open, not counted), and the value goes from 36.51 to 45.10, while the
lower bound stays at 36.51 and the status becomes `incomplete`. The same happens for the
uncertain-visibility cases of the evaluation. The status, the coverage and the bounds show it;
the value alone does not. Step 8.3 may not change weights or formulas, so this is recorded for
calibration: either count open criteria at their lower bound, or report the lower bound as the
headline figure. Unknown is never turned into zero.
