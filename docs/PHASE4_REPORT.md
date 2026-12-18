# Phase 4 final report: requirement matching

**Labels.** *Synthetic*: generated data. *Not human-reviewed*: no person checked a label. *Not independent*: the data and the engine have the same author (an AI assistant). *Exposed*: the split was read before the run. *Unavailable*: not measured. No figure here is a real-world accuracy figure.

## 1. Executive summary

The matching engine, its policy, the diagnostic endpoint, a 225-pair dataset, two baselines and four evaluation modes are implemented and tested. It produces decisions with evidence, and no score.

**The held-out run missed 5 of 14 targets end to end**: confirmed precision (89.3 vs 97), confirmed F1 (93.6 vs 94), macro-F1 (84.0 vs 90), negation (0 vs 98) and general experience (93.6 vs 95). One unseen phrasing of a denial caused 62 of the 89 errors. The causes were fixed afterwards and the same data, now exposed, meets every target. The corrected engine has no unexposed measurement. ESCO was not imported.

## 2. Phase 3 regression corrections

| Phase 3 defect | Correction |
|---|---|
| Combined headings | The more specific section wins (SEC-004) |
| Missing AND relation between soft skills | Soft skills form their own groups |
| "No hands-on exposure to X" read as uncertain | Denials recognised by structure |
| "5+ years of Node.js development" read as general | Skill-specific experience |

Others found on the way are listed in [NLP_EXTRACTION.md](NLP_EXTRACTION.md) and [JD_REQUIREMENTS.md](JD_REQUIREMENTS.md). Results on the Phase 3 datasets: [MATCHING_EVALUATION.md](MATCHING_EVALUATION.md), section 5. On the exposed Phase 3 test split, sections went from 93.8 to 100 and groups from 90.8 to 100. One small loss: dev skills recall on oracle text went from 99.5 to 99.3. The official Phase 3 result file is unchanged.

## 3. Updated matching architecture

Pure Python engine, one matcher per requirement type, then uncertainty, contradictions, evidence checks, groups and explanations. See [MATCHING.md](MATCHING.md), section 1, and [ADR-0011](adr/0011-rule-based-requirement-matching.md).

## 4. Updated project structure

```
config/matching/v1.0.0.yaml          data/taxonomy/curated/1.1.0/
src/ats_engine/matching/             src/ats_engine/api/routes/matching.py
tests/matching/                      evaluation/datasets/matching_v1/
evaluation/benchmarks/matching_v1/   evaluation/benchmarks/freeze/phase4*.json
```

## 5. Implemented functionality

Skills (exact, alias, context, related), general and skill-specific experience, seniority, education, certifications, languages, soft skills, duties, nested logical groups, contradictions, uncertainty, evidence checks, keyword-stuffing flags, conditional recommendations, versioned policy, API and Python interface.

## 6. New and modified files

* **New:** everything in section 4; `tests/extraction/test_phase4_corrections.py`; the tools `matching_specs.py`, `generate_matching_dataset.py`, `run_matching_benchmark.py`, `measure_matching_performance.py` and `try_match.py`; MATCHING.md, MATCHING_EVALUATION.md, this report, ADR-0011 and ADR-0012.
* **Modified:** `domain/matching.py`, `domain/job.py`, `interfaces/matching.py`, `core/config.py`, the API app, document routes and capabilities; in `extraction/`: sections, skills, certifications, taxonomy, ESCO importer, CV and JD extractors; `freeze.py`, `run_extraction_benchmark.py`, README, ARCHITECTURE, PROJECT_PLAN, pyproject (comments only), `.env.example` and existing docs.
* **Breaking change:** the `MatchStatus` values from Phase 1 (`missing`, `insufficient_evidence`) were replaced.

## 7. Dependencies and licences

No dependency was added. No model was downloaded. The taxonomy and configuration were written for this project.

## 8. Actual ESCO import status

**Not imported.** The official download needs an accepted privacy statement and an email address, and that form was not submitted on the user's behalf. The importer was extended (relations, provenance, collisions, attribution) and tested on a small made-up CSV only. Steps: [TAXONOMY.md](TAXONOMY.md).

## 9. Taxonomy coverage and version

Curated 1.1.0: 276 records, 586 aliases, 15 domains. Only the leadership activity cues changed from 1.0.0.

## 10. Matching policy definitions

Eight statuses and the context table: MATCHING.md, sections 2 and 3. Values: `config/matching/v1.0.0.yaml`, uncalibrated.

## 11. Exact and alias matching

Both sides resolve to one canonical id on whole tokens. Held-out accuracy 99.5 end to end.

## 12. Context-aware matching

Demonstrated, certified, listed, training, uncertain, learning, third-party and denied mentions are treated differently. This is where the held-out run failed (section 27).

## 13. Experience matching

Interval arithmetic on dates, overlaps counted once, an explicit occupation table, and no conversion of job length into skill length. MATCHING.md, section 4.

## 14. Education and certification matching

Level, field and completion through a versioned map. Certificates are never verified. MATCHING.md, section 5.

## 15. Logical group evaluation

All-of, any-of with a minimum count, and nesting. Cycles are rejected, and duplicates count once. Nested groups are tested directly, but the benchmark data contains no nested group. Held-out accuracy 98.9.

## 16. Contradiction and uncertainty handling

Claim plus denial gives `contradiction`, unless the denial is limited to, for example, professional use. Unread pages turn absence into `insufficient_information`.

## 17. Evidence validation

Every span is compared with the source text. Held-out validity: 100% of 3,636 spans (PDF).

## 18. Keyword-stuffing protection

Repetition never changes a decision; it raises a flag. All 13 stuffed and 107 ordinary held-out CVs were classified correctly (oracle text).

## 19. Example matching API response

MATCHING.md, section 10.

## 20. API endpoint documentation

`POST /api/v1/matching/analyze`; MATCHING.md, section 10. Checked on a running server as well as in tests. There is no authentication, so it is for local development only.

## 21. Evaluation dataset composition

225 pairs, 3,528 requirement decisions, 337 group decisions, 15 domains; dev 60, val 45, test 120. Sample sizes per status: confirmed 996, partial 1,210, not evidenced 813, insufficient 318, related 90, contradiction 55, ambiguous 27, not applicable 19. The last three are small.

## 22. Ground-truth review status

Human-reviewed: **0 of 225**. Independent: **no**.

## 23–26. Baselines, oracle structured, oracle text and end-to-end results

Official held-out run. Synthetic, not human-reviewed, not independent.

| Metric | Baseline A | Baseline B | Oracle Structured | Oracle Text | End-to-End (PDF) | Target | Status |
|---|---|---|---|---|---|---|---|
| Confirmed precision | 41.6 | 45.7 | 100 | 89.3 | 89.3 | 97 | **missed** |
| Confirmed recall | 66.5 | 97.7 | 100 | 98.3 | 98.3 | 92 | met |
| Confirmed F1 | 51.2 | 62.3 | 100 | 93.6 | 93.6 | 94 | **missed** |
| Macro-F1 | 12.7 | 15.3 | 98.1 | 84.0 | 84.0 | 90 | **missed** |
| Exact and alias | 69.1 | 77.1 | 100 | 99.5 | 99.5 | 98 | met |
| Related discrimination | 71.4 | 70.0 | 96.5 | 95.8 | 95.8 | 95 | met |
| Negation | 1.7 | 0 | 100 | 0 | 0 | 98 | **missed** |
| General experience | 10.9 | 60.9 | 100 | 93.6 | 93.6 | 95 | **missed** |
| Skill-specific experience | 22.3 | 36.6 | 95.5 | 94.6 | 94.6 | 90 | met |
| Education | 19.2 | 40.0 | 100 | 100 | 100 | 95 | met |
| Certification | 38.3 | 38.3 | 100 | 100 | 100 | 95 | met |
| Groups | n/a | n/a | 100 | 98.9 | 98.9 | 95 | met |
| Evidence validity | n/a | n/a | 100 | 100 | 100 | 100 | met |
| Deterministic output | n/a | n/a | 100 | 100 | 100 | 100 | met |

The baselines can only answer a few statuses, so their macro-F1 is low by construction. Oracle structured shows the rules applied to perfect input, not application accuracy.

## 27. First held-out benchmark results

One run after the freeze; dataset hash `320df2a17dbe…`, result hash `7ca8e2136f29…`. It is the result of record. The rerun after the fixes is in MATCHING_EVALUATION.md, section 4, and is **exposed**: confirmed P/R/F1 100/100/100, macro-F1 98.0.

## 28. Confusion matrices

MATCHING_EVALUATION.md, section 3 (PDF). The matrices for all modes are in `results.json`.

## 29. Category-level performance

MATCHING_EVALUATION.md, section 3. Weakest: technical skills (accuracy 91.0) and experience (94.4). By domain, customer service was weakest (confirmed F1 78.7). Breakdowns by priority and domain are in `results.json`.

## 30. Automated test results

**593 passed, 0 failed, 1 skipped** (the skipped test needs Tesseract, which is not installed). Ruff and strict mypy report no issue.

## 31. Security test results

All security tests passed. New ones cover embedded instructions, oversized and blank job text, wrong file types, no personal data in logs, no network connection during analysis, very large input, cyclic groups and the matching timeout.

## 32. Performance measurements

Matching takes about 2 ms and a warm text request about 9 ms (p50). A live API request takes about 1 s, mostly for the isolated parser process. MATCHING.md, section 12.

## 33. Accuracy targets versus measured results

9 of 14 met, 5 missed in the official run (table above).

## 34. Failed cases and limitations

* Denials in an unseen wording were confirmed. They are now recognised by structure, but other wordings can still be missed.
* 14 errors are a conflict between labels and policy ("absent" skill next to a related one). The labels were left as they are.
* Validation negation is 95.5, below target (one CV).
* Paraphrased duties cannot be decided. Occupations and fields outside the tables are unknown.
* MATCHING.md, section 13.

## 35. Unverified assumptions

Real CVs and job descriptions; real ESCO data; Python 3.11; scanned CVs through OCR; whether recruiters agree with the policy; calibration.

## 36. Local installation and execution commands

```powershell
pip install -e ".[dev,parsing,nlp,eval]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ats_engine
.\.venv\Scripts\python.exe evaluation\tools\run_matching_benchmark.py --split dev
```

## 37. Phase 5 readiness

**Conditionally ready.** The structure, evidence and groups are a sound base for scoring, and development of the scoring formula can start. Do not present a score as reliable until:

1. the corrected engine is measured on a new split written or labelled by someone else;
2. a sample of matching_v1 is reviewed by a person;
3. some consented, anonymised real CVs are tried.

A missed denial would raise a score wrongly, so the first point matters most. Phase 5 was not started.
