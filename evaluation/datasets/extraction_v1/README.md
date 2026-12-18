# extraction_v1: synthetic CV and job description dataset (Phase 3)

**Label: synthetic, machine-generated, NOT human-reviewed.** This dataset contains no real person's data. It was not scraped. It was written by the same author (an AI assistant) as the extraction engine, so it is **not independent** in the sense of a third-party benchmark. Results on it must not be presented as real-world accuracy.

| Split | CVs | JDs | Seed | Status |
|---|---|---|---|---|
| dev | 40 | 24 | 31001 | development: engine rules were tuned against it |
| val | 30 | 18 | 32002 | validation: looked at before the freeze; a few rules were val-informed (listed in docs/NLP_EXTRACTION.md and docs/JD_REQUIREMENTS.md) |
| test | 30 | 18 | 33003 | held-out: generated **after** the Phase 3 freeze, evaluated once; now **exposed** |

In total: 100 CVs and 60 JDs across 15 domains (software, data, devops, security, accounting, banking, hr, marketing, customer service, healthcare, education, engineering, logistics, hospitality, administration). Reference date: 2026-06-30.

## How it is made

`evaluation/tools/generate_extraction_dataset.py --split <name>` builds each document from a structured spec, which comes from `evaluation/tools/extraction_specs.py`: domain role ladders, the dataset's own skill surface forms (including out-of-taxonomy `oot:` skills), heading variants per split, bullet styles, date formats and layouts. It writes:

* `text/*.txt`: the oracle text (Mode A input);
* `pdf/*.pdf`: rendered with reportlab using the Arial TrueType font, so bullets survive;
* `docx/*.docx`: python-docx;
* `annotations/*.json`: the gold annotations;
* `manifest.json`: split, documents, domains and difficult-case tags.

**The gold annotations are derived from the spec, not from the extraction engine.** For example, a skill's gold status comes from a ledger of the contexts the generator wrote it into. The engine never produces or edits annotations. Where the engine and the gold disagree on interpretation (for example a job-title-only skill), the annotation was left unchanged.

## Difficult cases (tagged per document)

* CVs: `headless`, `negated_skill`, `learning_skill`, `third_party_skill`, `keyword_stuffing`, `ongoing_degree`, `sri_lankan_qualification`, `internship`, `volunteer`, `career_gap`, `overlapping_jobs`, `multi_role_same_employer`, `numeric_dates`, `year_only_dates`, `date_first_layout`, `numeric_distractors`, `out_of_taxonomy_skill`, `expired_certification`.
* JDs: `embedded_instruction` (a prompt-injection-style sentence), `skill_in_company_text`, `mixed_priority_line`, `negated_requirement`, `alternative_qualification`, `min_count_group`, `requirements_without_heading`, `out_of_taxonomy_requirement`.

## Human review

`HUMAN_REVIEW_MANIFEST.json` lists all 160 documents with the SHA-256 of each annotation and `review_status: not_reviewed`. **No document has been reviewed by a person.** If annotations are corrected after review, publish them as a new dataset version. Do not overwrite the held-out results recorded for extraction_v1.

## Contact data

All names, emails and phone numbers are synthetic. Email addresses use `example.com`.
