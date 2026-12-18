# Phase 3 final report: CV information extraction and job requirement extraction

**Result labels used throughout:**

* **synthetic:** generated data, with no real person's data;
* **not human-reviewed:** no person has checked any annotation;
* **not independent:** the generator and the engine have the same author (an AI assistant), although the gold comes from the generator's spec, never from the engine;
* **exposed:** the test split has now been seen;
* **unavailable:** not measured.

No figure here is a real-world accuracy figure.

> **Later change.** Phase 4 corrected several defects listed here. The held-out figures in this report are the original ones. See [PHASE4_REPORT.md](PHASE4_REPORT.md), section 2.

## 1. Summary

Phase 3 adds a deterministic, rule-based, evidence-linked extraction engine for CVs and job descriptions, two local-only API endpoints, a versioned skills taxonomy with a reproducible ESCO importer, a 160-document synthetic dataset, metrics, two baselines and a frozen held-out evaluation.

On the held-out split (synthetic, not human-reviewed, not independent), every Phase 3 target was met except **section detection F1: 93.8 against ≥ 95**. Grouping passed narrowly (90.8 against ≥ 90). No scoring, matching or ranking was implemented.

## 2. Scope delivered

* Sections, headless section inference.
* Skills with occurrence context and evidence status.
* Employment, date normalisation, overlap-aware durations.
* Education (with Sri Lankan qualifications), certifications, projects, achievements, languages, contact (separate and redacted).
* JD sections, requirements, priority with basis, logical groups, experience requirements.
* Evidence and uncertainty, partial and unavailable results.
* API, dataset, metrics, Mode A/B, Baselines A/B, freeze, held-out run, tests and documentation.

## 3. Out of scope, respected

Not implemented:

* scoring, ranking, matching or semantic matching;
* embeddings, cross-encoders, LLMs, Ollama, Gemini or paid APIs;
* frontend, authentication or databases;
* Docker changes or deployment;
* Tesseract installation (OCR evaluation remains deferred).

The project did not proceed to Phase 4.

## 4. Starting point

Phase 2.1 parsing (geometric default, 3.40% held-out clean CER) and the domain models from Phase 1. The Python environment was kept (`.venv`, Python 3.13.1), and nothing was replaced.

## 5. Architecture

`extraction/` depends only on `domain/` and on the parser's `ParsedDocument` output. `ExtractionService` loads the configuration and taxonomy once. `CVExtractor` and `JobRequirementExtractor` are pure functions of their input and the reference date. See ARCHITECTURE.md and ADR-0008.

## 6. Parser changes

**None.** The parser joins a block's visual lines with spaces, which hid job headers inside blocks. This was solved in the extractor: `ExtractionText.from_document` finds each `TextLine` again in the block's normalised text. The geometric default strategy is unchanged, the hybrid strategy was not adopted, and there was no parsing optimisation.

## 7. Section detection

The heading lexicon is case-, punctuation- and spacing-insensitive, with layout cues (font size, bold, heading blocks), compound headings and nested subsections. When no heading exists at all, paragraphs are inferred as sections only under strict all-lines patterns (rule `SEC-030`, status `unknown`).

## 8. Skills taxonomy

Curated 1.0.0: 276 records (135 technical, 92 domain, 35 tool, 14 soft) with 586 aliases. It has flags for case sensitivity, ambiguity, abstract nodes and no-fuzzy, a hierarchy, related skills (never equivalents) and load-time validation. See docs/TAXONOMY.md.

## 9. ESCO import

`python -m ats_engine.extraction.esco_import` gives a reproducible conversion of a **user-downloaded** ESCO CSV. It is tested on a synthetic CSV only. **The real ESCO taxonomy has not been imported or verified**, and the engine is not ESCO-integrated. Nothing is downloaded automatically.

## 10. Alias resolution and ambiguity

The order is: exact match, then ambiguous names with technical context (two passes, list neighbours), then restricted fuzzy matching (≥ 9 characters, similarity ≥ 92, same token count, no role nouns, never across the whole taxonomy). Company suffixes and phrases such as "go to" are rejected. Fuzzy similarity is reported but never used as accuracy.

## 11. Skill context and claim vs demonstrated

There are 14 occurrence contexts, aggregated to an evidence status:

> demonstrated > certified > education_or_training > listed > uncertain > third_party_only > learning_only > negated_only

A negation together with any positive context gives `conflicting`. Further rules:

* a job-title-only mention is a claim;
* an in-progress credential gives learning;
* soft skills are demonstrated only by activity patterns.

Proficiency is copied verbatim and never invented. Years per skill come only from explicit text.

## 12. Employment

Header and body entries, separator-aware fields, five header layouts, internships and volunteering, grouped roles. Missing titles, employers or dates are not invented. A date is not attached to the nearest title without structural support.

## 13. Dates

Month-name, numeric, season, year-only and open-ended forms, a ±40-character context window, and an explicit reference date. The system clock is never used in evaluation.

## 14. Durations

Per role, plus a total over a month mask, so overlapping jobs are not double-counted. Held-out duration error: **0.0 months** (n = 25; synthetic).

## 15. Education

Degree patterns, including GCE O/L and A/L, HND, NVQ, CIMA and CA Sri Lanka. Status is completed, ongoing, expected or unknown: an ongoing degree is never reported as completed. There is no cross-system equivalence and no prestige inference.

## 16. Certifications

Name, issuer, dates, credential id and status. A dated listing under a certifications heading is read as completed, with an uncertainty note. Credentials are **never verified**, and no verification service is contacted.

## 17. Projects, achievements, languages

Achievements use only numbers present in the text; a currency amount needs a scope noun or a change verb. A language needs a stated level, and proficiency is never inferred from a name, location or the CV's language.

## 18. Contact and privacy

Contact details are a separate object, redacted in the API unless `include_contact=true`, and never logged (only a fingerprint and counts are). They are excluded from the profile used for later scoring. No protected characteristics are inferred, no external profiles are retrieved, and all test data is synthetic.

## 19. JD preprocessing and sections

A heading lexicon with per-kind default priority, non-requirement sections excluded, lead-in sentences opening unheaded requirement lists, and an `unclassified` pre-section.

## 20. Requirement extraction

Categories: technical, soft, domain, work experience, education, certification, language, responsibility, other. The text is treated as untrusted: embedded instructions are inert and tested. Skills are not automatically mandatory. See docs/JD_REQUIREMENTS.md.

## 21. Priority

Priority is decided per segment: a local cue, then the section heading, then unspecified, with `priority_basis` and the cue quoted. Conflicting cues give `ambiguous`. A negated requirement phrase is not a required cue. No numerical weights are assigned.

## 22. Logical groups

`any_of` (with `min_count`), `all_of`, `alternative_qualification`, and `ambiguous` for slash lists or mixed and/or. Requirements are not flattened when a group exists.

## 23. Experience requirements

Minimum, maximum and range; general, skill-specific or role-specific; internship; "or equivalent"; `none_required` for fresh graduates or "no … experience required".

## 24. Evidence, uncertainty and warnings

Every item has validated evidence; DOCX evidence has no coordinates. Item statuses and `uncertainty` notes are always present. Warnings `EXT-001…011` and `JDX-001…003`. OCR-needing or partial parses give a partial result with `is_complete=false`; unreadable documents give `unavailable`.

## 25. API

`POST /api/v1/documents/extract` and `POST /api/v1/jobs/extract`. They use the existing error envelope, extra fields are forbidden, limits return 413 or 422, and concurrency is capped by a semaphore. They are local development only, without authentication. There is no scoring endpoint.

## 26. Security and limits

Bounded and anchored regular expressions, line, text and occurrence caps, a 10-second deadline, and no network access during extraction. Twelve adversarial CV and JD inputs each finish in under 3 seconds in tests; measured worst case about 1 s. Temp-file cleanup is unchanged. No existing security test was weakened.

## 27. Dataset

extraction_v1 has 100 CVs and 60 JDs over 15 domains, split dev 40/24, val 30/18 and test 30/18. Formats: text, PDF (reportlab with Arial TTF) and DOCX. Gold comes from the spec, with difficult-case tags. Labels: **synthetic, not human-reviewed, not independent**. `HUMAN_REVIEW_MANIFEST.json` lists all 160 documents as `not_reviewed`.

## 28. Metrics and protocol

Micro and macro P/R/F1, exact and relaxed matching, statuses, association, dates, duration error, requirements, priority macro-F1, groups, polarity, evidence validity, repeatability and performance. Mode A (oracle text) and Mode B (PDF and DOCX through the parser), with error attribution. Freeze, then generate test, then one held-out run. See ADR-0010.

## 29. Baselines

* Baseline A: regex headings, canonical-name dictionary, basic dates; all JD skills required.
* Baseline B: spaCy PhraseMatcher over all aliases, NER ORG, and a "preferred" cue.

Both use the same taxonomy.

## 30. Results

The held-out run is the result of record; SHA-256 `1f90249e…7d43466`.

| Component | Baseline (A / B, Mode A) | Oracle-text F1 | End-to-end F1 (PDF / DOCX) | Held-out result | Target | Status |
|---|---|---|---|---|---|---|
| Section detection F1 | 12.9 / 12.9 | 93.8 | 93.8 / 93.8 | 93.8 | ≥ 95 | **not met** |
| Skills (P / R / F1) | 94.5/81.5/87.5 · 92.2/94.3/93.2 | 98.7 / 100.0 / 99.4 | 98.7/97.1/97.9 · 98.7/100.0/99.4 | 98.7 / 100.0 / 99.4 | P ≥ 95, R ≥ 90, F1 ≥ 92 | met |
| Skill normalisation | – | 100.0 | – | 100.0 | ≥ 98 | met |
| Employment F1 | 65.9 / 65.9 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 90 | met |
| Dates | 96.4 / 96.4 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 95 | met |
| Education F1 | 0.0 / 0.0 | 100.0 | 100.0 / 100.0 | 100.0 | ≥ 90 | met |
| Certification F1 | 0.0 / 0.0 | 100.0 | 98.8 / 98.8 | 100.0 | ≥ 90 | met |
| Requirements (P / R / F1) | 71.5/60.0/65.2 · 71.3/69.3/70.3 | 99.6 / 99.6 / 99.6 | same (JD is text input) | 99.6 / 99.6 / 99.6 | F1 ≥ 90 | met |
| Priority macro-F1 | 26.1 / 41.6 | 100.0 | same | 100.0 | ≥ 90 | met |
| Grouping F1 | 0 / 0 (not attempted) | 90.8 | same | 90.8 | ≥ 90 | met (narrowly) |
| Evidence validity | n/a | 100.0 | 100.0 / 100.0 | 100.0 | 100 | met |

Labels: synthetic · not human-reviewed · not independent · exposed.

Also measured on the held-out split:

* `skills_all` F1 97.8 (out-of-taxonomy gold counted as missed);
* skill status accuracy 96.3%; context false positives 0/8; association 100%;
* certification status accuracy 97.6%;
* repeatability 48/48;
* parsing-caused skill misses: PDF 9, DOCX 0.

Validation (pre-freeze), Mode A: sections 100, skills 98.4/100.0/99.2, employment 100, education 100, requirements 100, groups 93.0. Dev is the tuning split, so its figures are optimistic by construction. Full tables are in docs/EXTRACTION_EVALUATION.md.

**Development history (dev, Mode A, for transparency).** The first full dev run gave:

* employment F1 80.9;
* requirements P/R/F1 90.7/69.1/78.4;
* education 96.6, certifications 90.9, groups 93.4.

The first val run gave sections 95.8, employment 94.7 and education 76.6. The changes that followed are listed in docs/NLP_EXTRACTION.md and docs/JD_REQUIREMENTS.md.

## 31. Performance

Measured on Windows 11 with Python 3.13.1:

* CV extraction: median 5.9 ms, p95 7.0 ms; cold first document 42.3 ms;
* JD extraction: median 2.0 ms;
* configuration and taxonomy load: 17 ms; package import 0.70 s;
* parse median: 85 ms;
* largest component: skills, 2.85 ms median;
* Baseline B (spaCy): 36 ms per CV, plus 0.38 s model load.

## 32. Failure analysis (held-out; not fixed)

1. "Courses & Certifications" maps to *training*. This causes all 10 section FN/FP and the certified→education_or_training status differences.
2. The "communication and teamwork" `all_of` group is missed (11 groups).
3. Three negation phrasings are read as *uncertain*.
4. A vendor name in a credential is read as a certified skill.
5. "5+ years … in Node.js" is read as general experience.
6. Out-of-taxonomy tools are not extracted (by design).

All six were left unfixed: fixing them would turn the test split into a development split.

## 33. Tests

The full suite gives **458 passed, 1 skipped** (Tesseract not installed): `pytest`, executed after the last code change. Phase 3 has 145 tests: unit, pipeline (PDF and DOCX through the parser), JD, taxonomy and ESCO import, metrics, dev/val regression tests, API (including checks that no CV or JD content reaches the logs), and security (adversarial inputs, deadlines, limits, injection). ruff check, ruff format and mypy (strict, 75 files) are clean.

One existing test was changed: `tests/api/test_health.py` now expects `information_extraction` to be implemented, instead of `nlp` being unimplemented, because capabilities changed. No security test was weakened.

## 34. Documentation

README, ARCHITECTURE, PROJECT_PLAN, `.env.example`, `pyproject.toml` (nlp extra notes, lint scopes), docs/NLP_EXTRACTION.md, docs/JD_REQUIREMENTS.md, docs/TAXONOMY.md, docs/INSTALLATION_NLP.md, docs/EXTRACTION_EVALUATION.md, ADR-0008/0009/0010, the dataset README and the human-review manifest. Phase 2 and 2.1 evaluation results are preserved unchanged.

## 35. Limitations and recommended next steps

Limitations:

* All evaluation data is synthetic, unreviewed, and written by the engine's author, so real-world accuracy is **unavailable**.
* The section-detection target is missed on held-out.
* ESCO is not integrated.
* Rules cover only the layouts and phrasings seen in development.
* OCR remains unevaluated.

Next steps (not started; Phase 4 was not begun):

1. Have a person review the annotation manifest.
2. Collect consented, anonymised real CVs and JDs with independent annotation.
3. Fix the six held-out findings on new development data, and evaluate on a newly generated held-out split.
4. Import and review the real ESCO export.
