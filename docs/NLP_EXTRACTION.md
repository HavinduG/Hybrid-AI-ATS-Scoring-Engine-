# CV information extraction (Phase 3)

This document covers the deterministic, rule-based extraction engine. It turns a parsed CV (or plain text) into a structured, evidence-linked candidate profile. It does **no scoring, ranking or matching**: those are later phases. Job description extraction is covered in [JD_REQUIREMENTS.md](JD_REQUIREMENTS.md), the taxonomy in [TAXONOMY.md](TAXONOMY.md), and evaluation in [EXTRACTION_EVALUATION.md](EXTRACTION_EVALUATION.md).

## Principles

* **Deterministic and explainable.** Every extracted item carries `SourceEvidence`: a verbatim snippet, character span, rule id, extractor name and version, and section. The same input with the same reference date always gives the same output. The only exception is `metadata.component_timings_ms`.
* **No invention.** A missing title, employer, date, proficiency level, institution or credential status is left `null` with an `uncertainty` note. Nothing is guessed from a name, location or language of the CV.
* **No external calls.** There are no cloud NLP services, LLMs, transformers or downloads. spaCy is used only by the comparison baseline, never by the engine.
* **Untrusted input.** CV and JD text is data. Instructions inside it are never executed. The extraction code has no code path that acts on document content.
* **Privacy.** Contact details are extracted into a separate `contact` object. The API redacts them unless `include_contact=true`. They are never logged: the API logs a document fingerprint and counts only. They are not part of the profile used by later phases.

## Pipeline

`CVExtractor.extract(document, reference_date)` or `extract_text(text, reference_date)`:

| Step | Module | Notes |
|---|---|---|
| Lines | `extraction/text.py` | Plain text: one `Line` per text line. Parsed documents: one per visual line. The parser joins a block's lines with spaces, and the extractor finds each `TextLine` prefix again in the block's normalised text. **No parser code was changed in Phase 3.** |
| Sections | `sections.py` | A heading lexicon (case-, punctuation- and spacing-insensitive), plus layout cues (font size, bold, heading block) and compound headings (`Skills & Tools`). Nested subsections use font size. |
| Headless inference | `headless.py` | Runs only when no heading is found (warning `EXT-004`). See below. |
| Employment | `employment.py`, `segments.py` | Entries are a header plus body. Fields are split on separators (`\|`, `–`, `at`, `@`, tabs, commas with company-suffix merging). Layouts handled: title/employer, employer/title, two-line headers, grouped roles under one employer, and `at (dates)`. |
| Dates | `dates.py` | Month-name, numeric (`03/2021`, `2021-03`), season, year-only, and open forms ("Present", "Current", "Now", "to date"). The context window is ±40 characters. Uses a fixed reference date, never the system clock in evaluation. |
| Durations | `durations.py` | Per role, plus a total that is overlap-aware (month mask). Experience is never invented for a skill: years come only from explicit text ("Python – 5 years"). |
| Education | `education.py` | Degree patterns, including Sri Lankan qualifications (GCE O/L and A/L, HND, NVQ, CIMA, CA Sri Lanka). Status is completed, ongoing, expected or unknown: an ongoing degree is never reported as completed. No equivalence across systems and no prestige inference. |
| Certifications | `certifications.py` | Name, issuer, dates, credential id and status (completed, in progress, expired, training course, workshop, participation, unknown). Never verified: the CV's claim only. |
| Projects, achievements | `projects.py`, `achievements.py` | Only numbers that appear in the text. A currency amount counts as an achievement only with a scope noun or a change verb. |
| Languages | `languages.py` | Natural languages with a stated level only. Proficiency is never inferred from name, location or CV language. |
| Contact | `contact.py` | Email, phone, URLs and location as separate, redactable fields. |
| Skills | `skills.py` | See "Skills with context". |
| Linking and evidence check | `cv_extractor.py` | Links skills and achievements to records. Every evidence span is validated against the source text; an invalid span is a bug and raises. |

### Headless CVs (no headings)

When the section detector finds no heading at all, the text is split into blank-line paragraphs. A paragraph becomes an inferred section (`heading: null`, rule `SEC-030`, status `unknown`) only when **every** line fits one narrow pattern:

* **education:** every line names an academic qualification;
* **certifications:** most lines name a credential and the rest are dated entries of the same list;
* **languages:** a single line made of language names with optional levels;
* **skills:** an unbulleted, undated line of four or more short comma-separated items.

Employment in unlabelled text is handled by the employment extractor itself: it reads only dated entries, and skips lines that name a qualification or credential.

## Skills with context

Matching is done by a custom token matcher (spaCy splits `C#` and mis-tags `Go`), in three stages:

1. exact canonical names and aliases;
2. case-sensitive and ambiguous aliases (`Go`, `R`, `C`, `Rust`, `PLC`), accepted only with technical context: a skills section, a skill label, or a technical neighbour in the same list;
3. restricted fuzzy matching (rapidfuzz). Only n-grams of 9 or more characters are compared, only against long, unambiguous aliases that allow fuzzy matching, with similarity of at least 92. A role noun ("Administrator", "Engineer") is never fuzzy-matched to an activity ("administration", "engineering").

A company suffix ("Bank PLC") is never read as a skill. The similarity score is reported as `fuzzy_similarity`; it is a matching score, **not** an accuracy estimate.

Each **occurrence** has a context. The contexts are: `skill_list`, `summary_claim`, `work_experience`, `project`, `education`, `certification`, `training`, `learning`, `negated`, `uncertain`, `third_party`, `self_reported_claim`, `demonstrated_activity`, `unclassified` and `other`. Context comes from local cue phrases (for example "no experience with", "have not yet worked with", "currently learning", "familiar with", "worked alongside a team that used"), then from the record the mention sits in, then from the section.

Some rules use the record directly:

* a skill named only in a job title ("DevOps Engineer") is `other`, which aggregates to *listed*: a title is a claim, not evidence of the work;
* a credential still in progress gives `learning`;
* a training course gives `training`.

Each **entity** aggregates its occurrences, and the strongest positive evidence wins:

> demonstrated > certified > education_or_training > listed > uncertain > third_party_only > learning_only > unclassified_only > negated_only

A negation together with any positive context is `conflicting`, never silently resolved. Soft skills are *demonstrated* only by an activity pattern ("led a team of five"). Otherwise they are *self-reported*. Proficiency is copied verbatim when stated, never invented. Skill stuffing (the same skill three or more times on a line) raises a warning.

## Uncertainty, warnings and partial results

* Item statuses: `clear`, `ambiguous`, `partial`, `conflicting`, `unknown`, `not_found` (absent from the provided content, which is not proof of absence) and `unavailable`.
* A document whose pages need OCR (with OCR not applied), or whose parse is partial or insufficient, gives a result with `status: partial` and `is_complete: false`, plus warning `EXT-001`. Parser warnings are propagated. An unreadable document gives `EXT-002`, `status: unavailable`, and no invented content.
* Other warnings: `EXT-003` line limit; `EXT-004` no headings; `EXT-011` per-skill occurrence cap; JD `JDX-001/002/003`.
* Limits: text 200,000 characters, JD 50,000, 5,000 lines, 10-second deadline, 25 occurrences per skill. All regular expressions are bounded and anchored. Adversarial inputs (long separators, slashes, nested brackets, repeated dates) finish in under 1 second each; see `tests/security/test_extraction_security.py`.

## Evidence

`SourceEvidence` contains: `snippet` (verbatim), `span` (character offsets into the text the extractor read), `text_basis` (`plain_text` or `document_normalized_text`), `page_number` and `bbox` (PDF only; **DOCX never claims coordinates**), `method`, `rule_id`, `extractor`, `extractor_version`, `section`, `section_id`, and `taxonomy_version` for skills. Evidence validity is checked for every item at the end of extraction, and is also a benchmark metric (100% on dev, val and the held-out test).

## API (local development only)

* `POST /api/v1/documents/extract` takes a multipart file (PDF or DOCX, the same validation as `/parse`) and optional `reference_date` and `include_contact` (default `false`) query parameters.
* `POST /api/v1/jobs/extract` takes JSON `{"text": "...", "title": null, "reference_date": null}` (extra fields are rejected). It returns 413 above the size limit and 422 for blank text.

Both endpoints use the existing error envelope and run under a concurrency semaphore (`MAX_CONCURRENT_EXTRACTIONS`, default 4). There is **no** scoring endpoint. Capabilities (`GET /api/v1/capabilities`) report `information_extraction: implemented`.

## Configuration

* Extraction configuration: `config/extraction/v1.0.0.yaml`. It is immutable once released; add a new version file to change values. Its thresholds were set on the development split. Note that its header comment names that split's folder `development`, but the folder is actually `dev`. The file is frozen as is.
* Configuration 1.2.0 (step 8.6, active in `.env`) adds date forms and the length of an internship ([experience calculation](EXPERIENCE_CALCULATION.md)).
* Configuration 1.1.0 (step 8.5) adds `corrections`: [job descriptions](JD_EXTRACTION_ACCURACY.md) and [CV wording](CV_EXTRACTION_CORRECTIONS.md). 1.0.0 reproduces the older results exactly.
* Taxonomy: `data/taxonomy/curated/1.1.0` (1.0.0 until Phase 4).
* Settings: `ATS_EXTRACTION_CONFIG_VERSION`, `ATS_TAXONOMY_VERSION`, `ATS_TAXONOMY_EXTRA_SOURCES`, `ATS_MAX_CONCURRENT_EXTRACTIONS` (see `.env.example`).

## Changes made while analysing dev and val (before the freeze)

All of these were general rules, each covered by `tests/extraction/test_dev_regressions.py`, with no dataset strings copied into the engine:

* Body-line detection counts only words with letters, so long `|`-separated headers stay headers. A header ending in a company abbreviation ("Data Co.") is not a sentence.
* Unbalanced brackets left by removed dates are stripped; balanced ones ("Professional (CISSP)") are kept.
* A comma inside a piped credential name is kept.
* A dated listing under a certifications heading is read as completed, with an uncertainty note.
* Headless section inference was added, and qualification lines in headless text are no longer read as jobs.
* An entry also ends at a blank line after a contact block. Document paragraphs always look separated, so a blank line alone never splits a job header.
* Job-title-only skills are claims. Role nouns are excluded from fuzzy matching. Company suffixes are not skills. An in-progress credential gives learning.
* New negation cues ("have not yet worked with" and similar).
* The bare heading "Qualifications" maps to education. This change was informed by val.
* JD changes are listed in [JD_REQUIREMENTS.md](JD_REQUIREMENTS.md).

## Known limitations (also visible in the held-out result)

* The heading "Courses & Certifications" is classified as *training*, not *certifications*, so credentials under it get training status. This was found on the held-out split and was **not** fixed (see the evaluation report).
* Some negation phrasings fall through to *uncertain*. A skill appearing in a credential name only through its vendor ("HubSpot … Certification") is reported as certified.
* Credential names that do not contain the skill's words ("CISSP" for cybersecurity) are not linked to the skill.
* All evaluation data is synthetic and was written by the same author as the engine. Real CVs will contain layouts and phrasing not covered here.

## Corrections made in Phase 4

The held-out limitations above describe the Phase 3 release. Phase 4 changed (component versions 1.1.0):

* **Headings:** a combined heading such as "Courses & Certifications" takes the more specific section (SEC-004).
* **Denials:** recognised by sentence structure, before or after the name ([ADR-0012](adr/0012-structural-denial-detection.md)). "No hands-on exposure to X" is a denial, not uncertainty.
* **Stated years:** "X (5 years)" is read as a duration as well as a proficiency.
* **Not evidence:** skill words inside an employer name or a certificate issuer, and soft-skill words inside a degree name.
* **Ambiguous names:** a capitalised name in a sentence ("Used Workday to …") and a bullet with only the name are accepted.
* **Activities:** "led 5 staff" demonstrates leadership (taxonomy 1.1.0).

## Corrections made in Phase 5.0, step 4.1

Skill extractor 1.2.0, language extractor 1.1.0 ([ADR-0013](adr/0013-statement-reading-and-confirmation-guard.md)):

* **Statements:** `extraction/statements.py` reads the whole clause around a name, including a wrapped line and a list under "No experience with:". It separates denials, limited denials, past use, plans, courses and other people's work.
* **Qualifier:** each mention says what it is limited to, for example `professional_denied`, `historical` or `personal`.
* **Stated durations:** months and number words ("three months of Python").
* **Languages:** "I do not speak German" is no longer German.

Measured results and the sentence patterns still missed: [MATCHING_RELIABILITY_REPORT.md](MATCHING_RELIABILITY_REPORT.md).

## Change made in Phase 5.0, step 4.2

Skill extractor 1.3.0, certification extractor 1.2.0 ([ADR-0014](adr/0014-confirm-by-positive-evidence.md)): free text must positively say
that the candidate has or used the skill. Otherwise the mention is `unclassified`, and it is ignored when a denial exists.
Results: [POSITIVE_EVIDENCE_REPORT.md](POSITIVE_EVIDENCE_REPORT.md).
