# Requirement matching (Phase 4)

A deterministic, rule-based engine that compares an extracted CV with an extracted job description. It answers "what does the CV evidence, for each requirement?". It produces **no score, percentage, ranking or hiring decision**. It uses no model, no LLM and no network.

## 1. Architecture

```
CVExtractionResult + JobExtractionResult + reference date
  └► MatchingEngine.match  (src/ats_engine/matching/engine.py; pure Python)
       validate input (MAT-001…006)
       one matcher per requirement: skills · experience · education · certification · language · duty
       uncertainty propagation ► contradiction detection ► evidence validation
       logical groups ► explanations and conditional recommendations
  └► CandidateJobMatchReport
```

| Module | Contents |
|---|---|
| `skills.py` | `SkillMatcher`, `RelatedSkillAnalyzer` |
| `experience.py` | `OccupationMapper`, `ExperienceMatcher` |
| `credentials.py` | `EducationMatcher`, `CertificationMatcher`, `LanguageMatcher` |
| `groups.py` | `LogicalGroupEvaluator` |
| `checks.py` | `EvidenceValidator`, `ContradictionDetector`, `KeywordStuffingDetector` |
| `engine.py` | `ResponsibilityMatcher`, `UncertaintyPropagator`, `ExplanationGenerator`, `MatchingEngine` |
| `service.py` | `MatchingService`: text or parsed document in, report out (used by the API and the tools) |

Every component reports its name, version and configuration version in `metadata.components`.

## 2. Statuses

| Status | Meaning |
|---|---|
| `confirmed` | The CV states evidence that covers the requirement |
| `partial` | Some direct evidence, but weaker or less than asked |
| `related` | Only a related, **not equivalent**, item is evidenced |
| `not_evidenced` | Nothing found. This does not prove that the candidate lacks it |
| `contradiction` | The CV both claims and denies it |
| `insufficient_information` | The CV or requirement does not say enough (undated jobs, unread pages, unknown duties) |
| `ambiguous` | Several readings are possible and they disagree |
| `not_applicable` | Nothing to check ("no experience required", "Docker is not needed", or only a maximum is stated and the CV shows no experience) |

## 3. Skills

**Exact and alias.** Both sides are resolved to the same canonical skill id by the taxonomy, so "K8s" and "Kubernetes" are one skill. The report says whether the names were identical (`exact`) or different (`alias`). Matching is on whole tokens, so "Java" never matches "JavaScript".

**Context.** The status depends on how the CV mentions the skill (table in `config/matching/v1.1.0.yaml`):

| CV evidence | Technical | Soft | Named inside a duty |
|---|---|---|---|
| demonstrated in work or a project | confirmed | confirmed | confirmed |
| supported by a listed certification | confirmed | confirmed | partial |
| listed | confirmed | partial (a claim) | partial |
| training, uncertain, learning | partial | partial | partial |
| used by someone else ("a team that used X") | insufficient_information | insufficient_information | insufficient_information |
| mentioned without a claim ("X is the future") | insufficient_information | insufficient_information | insufficient_information |
| denied ("never used X") | not_evidenced | not_evidenced | not_evidenced |

**Familiarity.** Stated familiarity is `confirmed` when the job asks only for familiarity or basic knowledge.

**Related skills.** The taxonomy's related, parent and child links give `related`, never `confirmed`. A related skill never softens an explicit denial.

## 4. Experience

* Durations are intervals. "2020 – 2025" is 4 to 6 years. If the whole interval reaches the requirement it is `confirmed`; if none of it does, `partial` (or `not_evidenced` with no relevant job); if it straddles, `ambiguous`.
* Overlapping jobs are counted once (calendar months).
* Internships count only when the job says so. Volunteering never counts. Part-time work counts as calendar time, with a note.
* The top of "3–5 years" is not a cap. "No more than 3 years" is.
* A job title maps to an occupation only through the explicit table in the configuration. An unknown title gives `ambiguous`, not a guess.
* Seniority is compared through a fixed word table and is never inflated by years.
* "Experience in customer service" may name a skill or an occupation. When the whole phrase is in the occupation table, dated jobs of that occupation count (MAT-EX-013).

**Skill-specific experience.** "5 years of Docker" is confirmed only by an explicit duration for Docker. The length of a job that used Docker is reported as `role_associated` and gives at most `partial`.

## 5. Education, certifications, languages

* **Education** compares level, field and completion. The level order and the qualification map (including GCE O/L and A/L, HND, HNDE, NVQ) are in the configuration. A higher level satisfies a lower one. A related field counts only if the job says "or a related field". Professional qualifications are never converted into academic levels.
* **Certifications**: completed → confirmed; expired or in progress → partial; a course or workshop → related; unclear status → ambiguous. `verified` is always `false`: nobody is contacted.
* **Languages** compare stated levels only. Nothing is inferred from a name, place or nationality.

## 6. Logical groups

`all_of`, `any_of` with a minimum count, and nested groups. An unknown member makes the group unknown only when it could change the answer. Alternatives that resolve to the same skill count once. A cycle, or nesting deeper than 6, gives `ambiguous` with a warning. A group with an unclear and/or relation is decided only when both readings agree.

## 7. Contradictions, uncertainty and evidence

* A skill that is both claimed and denied is a `contradiction`, with both passages shown. A scoped denial is not: "Docker" listed plus "no professional Docker experience" is `partial`. "No AWS certification" denies the certificate, not the skill. The same certificate marked completed and in progress is also a contradiction.
* If part of the CV could not be read, `not_evidenced` becomes `insufficient_information` (except explicit denials).
* Every evidence span is compared with the source text. A span that does not match is dropped, and a decision left without evidence becomes `insufficient_information` (MAT-004).

* Every `confirmed` decision passes a last check (`matching/safeguards.py`, rules MAT-SG-001 to 008): the job asks for it, the evidence positively says that the candidate has it, the sentence does not deny it, no denial elsewhere is ignored, private projects or a bare skills list do not stand in for requested professional use, the minimum number of years is reached, and the qualification is completed. For a match proposed by a model, the check reads the sentence itself. The check can only lower a decision.

## 8. Keyword stuffing

Repeated mentions are one piece of evidence, so repetition never changes a decision. More than 3 mentions of a skill in a list, or more than 40 listed skills in one section, raises a flag for a person to read. Nothing is deducted.

## 9. Configuration

`config/matching/v1.1.0.yaml` (default; v1.0.0 is kept), selected by `ATS_MATCHING_CONFIG_VERSION`. Unknown keys, missing statuses and version mismatches are rejected at load time. `calibrated: false`: every value is a policy choice, not a value learned from recruitment data. To change a released policy, add a new version file.

## 10. Diagnostic API

`POST /api/v1/matching/analyze` (multipart; **no authentication: local development only**).

| Field | Where | |
|---|---|---|
| `file` | form | PDF or DOCX |
| `job_description` | form | text, limited by `ATS_MAX_JOB_DESCRIPTION_CHARS` |
| `job_title` | form | optional |
| `mode` | query | optional: `deterministic` (default), `semantic_advisory` or `validated_hybrid` ([SEMANTIC_MATCHING.md](SEMANTIC_MATCHING.md)) |
| `reference_date` | query | optional `YYYY-MM-DD`; "Present" is measured to this date. Set it for reproducible results |

```powershell
curl.exe -F "file=@C:\path\to\cv.pdf" -F "job_description=<C:\path\to\job.txt" "http://127.0.0.1:8000/api/v1/matching/analyze?reference_date=2026-06-30"
```

Errors use the standard envelope: 413 (file or job text too large), 415 (wrong type), 422 (unreadable document, blank job text). Python use: `MatchingService.analyze_text(cv_text, JobDescriptionInput(text=...), reference_date)`.

One decision, shortened:

```json
{"requirement_id": "req-003", "status": "not_evidenced", "category": "technical_skill",
 "priority": "required", "requirement_text": "PostgreSQL", "canonical_skill_id": "skill:postgresql",
 "cv_evidence": [], "jd_evidence": [{"snippet": "PostgreSQL", "span": {"start": 109, "end": 119}}],
 "group_ids": ["grp-001"], "component": "skill-matcher", "rule_ids": ["MAT-SK-020"],
 "explanation": "No evidence of PostgreSQL was found in the CV.",
 "recommendation": "If you genuinely have 'PostgreSQL', state it with where and how you used or earned it. Do not add it otherwise."}
```

## 11. Security and privacy

Job text and CV text are data: instructions inside them are never followed (tested). Limits cover file size, job length, 400 requirements, nesting depth and a 10-second matching deadline. Contact details are not part of the matcher's input. Names, age, gender, nationality, employer and institution names have no effect on decisions (tested). Logs hold a document fingerprint and timings, not content.

## 12. Performance

Measured on the development laptop (Windows 11, Python 3.13.1) with `evaluation/tools/measure_matching_performance.py`; stored in `evaluation/benchmarks/matching_v1/performance.json`.

| Step | Time |
|---|---|
| Taxonomy load and index (276 records) | 13 ms |
| Matching configuration load | 21 ms |
| Cold process, import the application | 1.4 s |
| First text request / warm text request (p50, p95) | 54 ms / 8.6, 11.6 ms |
| Matching only (p50, p95) | 1.8, 2.9 ms |
| Slowest matcher: experience (p50) | 0.7 ms |
| PDF end to end, parser in process (p50, p95) | 114, 150 ms |
| DOCX end to end, parser in process (p50, p95) | 52, 71 ms |
| One live API request with the isolated parser process | about 1.0 s |

Configuration and taxonomy are loaded once per process. Python memory for them is about 1.2 MB. Indexing 13,900 **generated** records (three aliases each) took 0.43 s. That indicates how an ESCO-sized import would scale; real ESCO data was not measured.

## 13. Known limitations

* Occupations, related skills and field families are small hand-written tables. Anything outside them is reported as ambiguous or unknown, or not found.
* Duties are compared only by identical wording or by the skills they name. Paraphrases give `insufficient_information`.
* Denials, third-party use and uncertainty depend on recognised sentence structures. The first held-out run showed how costly a gap is: one unseen phrasing made every denial in that split fail ([MATCHING_EVALUATION.md](MATCHING_EVALUATION.md)). Step 4.1 rewrote this part, and still missed 10 of 39 unseen denials ([MATCHING_RELIABILITY_REPORT.md](MATCHING_RELIABILITY_REPORT.md)). Since step 4.2 unrecognised wording is no longer a claim, except for sentences without a subject in a job or project entry ([POSITIVE_EVIDENCE_REPORT.md](POSITIVE_EVIDENCE_REPORT.md)).
* Skills outside the taxonomy are not extracted, so they cannot be matched.
* English only.
