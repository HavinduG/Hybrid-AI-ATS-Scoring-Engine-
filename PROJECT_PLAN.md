# Project plan

Each phase ends with passing tests, and with measured results wherever accuracy is
involved. No phase starts automatically. Each one needs explicit approval.

## Phase 1: Engine foundation ✅

Packaging, environment configuration, domain schemas with invariants, component
interfaces, versioned scoring config, upload security validation, temp-file lifecycle,
privacy-safe logging, a structured error envelope, a FastAPI app with liveness and
readiness probes, evaluation metrics and dataset schema, documentation, and a Dockerfile.

## Phase 2: Document parsing and layout ✅

Delivered: `PdfPlumberParser`, `PythonDocxParser`, `PageContentDetector`, optional
`TesseractOCREngine`, `XYCutLayoutAnalyzer`, `UnicodeLayoutNormalizer`, subprocess
isolation with process-tree kill, `DocumentParsingService`, `POST /api/v1/documents/parse`,
versioned parsing config, 40-document synthetic dataset with template-disjoint
validation and test splits, a benchmark against two baselines, and 23 security fixtures.
Design: [docs/PARSING.md](docs/PARSING.md). Results: [docs/EVALUATION.md](docs/EVALUATION.md).

Open items carried forward (measured, not hidden):

* Clean-PDF CER on the test split is 3.15% after fixes (target < 1%). The causes are a row
  layout misread as multi-column, and complex full-width/column interleaving.
* The dataset has no PDF whose drawing order differs from its reading order, so the
  benefit over the content-stream baseline (pypdf) is unmeasured. Add such templates to
  validation first.
* OCR accuracy and overhead have not been measured (Tesseract is not installed).
* Ground truth has not been reviewed by a human. There are no real-world (anonymised) CVs yet.
* No memory cap on Windows (needs a Job Object). Python 3.11 and POSIX limits have not been verified.

## Phase 2.1: Parsing accuracy and independent validation ✅

Delivered:
* root causes of the Phase 2 held-out failures, and generic layout fixes behind the new config
  `1.1.0` (config 1.0.0 still reproduces Phase 2 exactly);
* content-stream evidence per block, and three reading-order strategies (default geometric,
  ADR-0007);
* dataset parsing-v2: three PDF producers, pixel-identical drawing-order variants, template-disjoint
  splits, and a 7-document OCR set;
* a comparison of six parsing systems, and a frozen-state record;
* a held-out test split generated after the freeze and evaluated once;
* a review kit (manifest, previews, expected text), metamorphic tests, and a Windows OCR guide.

Results and remaining errors: [docs/EVALUATION.md](docs/EVALUATION.md), Part B.

Open items carried forward:

* Held-out clean CER is 3.40% (target < 1%). It is caused by band merging across coincidental
  full-width gaps in sidebar and two-column layouts. Fixing this needs new development data and a new
  held-out split, because the parsing-v2 test split must not be used for tuning.
* `hybrid` scored better than `geometric` on held-out base documents (1.11% vs 3.40%) and
  slightly worse on variants. Re-evaluate it on new held-out data.
* No ground truth has been reviewed by a person (review kit:
  `evaluation/datasets/parsing_v2/review/`). There are no real (anonymised) CVs.
* OCR accuracy is unmeasured (Tesseract is not installed). No Windows memory cap. Python 3.11 is unverified.

## Phase 3: CV information extraction and job requirement extraction ✅

Delivered (details: [docs/PHASE3_REPORT.md](docs/PHASE3_REPORT.md)):
* A deterministic, rule-based, evidence-linked CV extractor:
  * sections, and headless inference;
  * skills with occurrence context and evidence status;
  * employment and dates with overlap-aware durations;
  * education (including Sri Lankan qualifications), certifications (never verified),
    projects, achievements and languages;
  * contact details kept separate and redacted.
* A JD requirement extractor: sections, categories, priority with basis, logical groups,
  experience requirements. JD text is treated as untrusted.
* A versioned curated taxonomy (276 records, 586 aliases) and a reproducible ESCO importer.
  ESCO itself is **not** imported or verified.
* `POST /api/v1/documents/extract` and `POST /api/v1/jobs/extract` (local development only).
* Dataset extraction_v1: 100 CVs and 60 JDs, 15 domains, dev/val/test. Synthetic and not
  human-reviewed; a review manifest is included.
* Metrics, Mode A/B with error attribution, Baselines A (regex/dictionary) and B (spaCy),
  a freeze, and a single held-out run.

Held-out (synthetic): all targets met except section F1 (93.8 vs ≥ 95).
See [docs/EXTRACTION_EVALUATION.md](docs/EXTRACTION_EVALUATION.md).

Open items carried forward:
* "Courses & Certifications" is mapped to training (held-out section misses). The
  "communication and teamwork" all-of group is missed. Some negation phrasings are read as
  uncertain. Fix these on new development data, with a newly generated held-out split.
* Run the ESCO import on the real export, review it, and evaluate with ESCO enabled.
* Human review of annotations, and real (consented, anonymised) CVs and JDs.
* The generator and engine have the same author. An independent annotation effort is needed
  before any accuracy claim.

## Phase 4: Rule-based requirement matching (implemented; targets partly missed)

Delivered (details: [docs/PHASE4_REPORT.md](docs/PHASE4_REPORT.md)):
* Corrections of the Phase 3 defects listed above (headings, groups, negation, durations).
* `matching/`: eight statuses with evidence, rule ids and explanations; versioned policy;
  `POST /api/v1/matching/analyze`. No score.
* Dataset matching_v1: 225 synthetic pairs, 3,528 decisions; two baselines; four modes.

Held-out, end to end (synthetic, not human-reviewed): confirmed P/R/F1 89.3 / 98.3 / 93.6.
Missed targets: precision, F1, macro-F1, negation (0%) and general experience. The causes were
fixed, but the corrected engine has only an **exposed** measurement.

Open items:
* A new held-out split whose sentences and labels are written by someone else.
* Human review of matching_v1, and consented, anonymised real CVs.
* The ESCO import (needs a manual download, see [docs/TAXONOMY.md](docs/TAXONOMY.md)).

## Phase 5.0: Semantic matching (engineering complete, not production-validated)

* Steps 1 to 4 done: environment, MiniLM installed and evaluated
  ([docs/SEMANTIC_EVALUATION.md](docs/SEMANTIC_EVALUATION.md)). Semantic matching is off.
* Step 4.1 done, targets partly missed: denial, context, priority and experience corrections
  ([docs/MATCHING_RELIABILITY_REPORT.md](docs/MATCHING_RELIABILITY_REPORT.md)). Held-out denial recall
  is 74%, confirmed precision 67%.
* Step 4.2 done, precision and recall targets missed: confirmation needs positive evidence
  ([docs/POSITIVE_EVIDENCE_REPORT.md](docs/POSITIVE_EVIDENCE_REPORT.md)). Provisional confirmed precision on new
  cases is 79%, recall 91%.
* Step 6 done: all-mpnet-base-v2 installed, pinned and checked ([docs/MODELS.md](docs/MODELS.md)).
* Step 7 done: MiniLM, MPNet and TF-IDF compared ([docs/MODEL_COMPARISON.md](docs/MODEL_COMPARISON.md)).
  MiniLM stays the provisional choice; the cases are synthetic and not reviewed.
* Step 8 done: Cross-Encoder installed and tested for reranking, **not adopted**
  ([docs/CROSS_ENCODER_EVALUATION.md](docs/CROSS_ENCODER_EVALUATION.md)). It did not improve MiniLM's order.
* Step 8.1 done: NLI model installed and tested for checking confirmations, **not adopted**
  ([docs/NLI_EVALUATION.md](docs/NLI_EVALUATION.md)). It stopped 2 of 10 false confirmations on new cases.
* Step 9 done: MiniLM retrieval integrated as an optional, advisory step
  ([docs/HYBRID_INTEGRATION_REPORT.md](docs/HYBRID_INTEGRATION_REPORT.md)). Rule decisions are unchanged; the
  experimental hybrid status shows no benefit.
* Step 10 done: final evaluation ([docs/PHASE5_FINAL_REPORT.md](docs/PHASE5_FINAL_REPORT.md)), review guide and tool,
  [handover to Phase 6](docs/PHASE6_HANDOVER.md). 
* Open: a human review of `confirmation_challenge_v1/human_review.csv` and `nli_v1/human_review.csv`, and human-labelled retrieval cases.

## Phase 6: Document compatibility (engineering complete; accuracy targets missed)

* 48 rules with evidence, issues by cause, advice, coverage and `POST /api/v1/compatibility/analyze`. No score.
* Dataset compatibility_v1: 70 synthetic files. Single held-out run: concrete precision / recall / F1 88.9 / 80.0 / 84.2
  (targets 95 / 90 / 92). Report: [docs/PHASE6_REPORT.md](docs/PHASE6_REPORT.md).
* Phase 6.1 done: chart pages are `unknown`, overlap by letters, scoring eligibility, shared causes. New held-out run on 29
  files: concrete 100 / 80.0 / 88.9, recall and F1 below target. Report:
  [docs/PHASE6_1_RELIABILITY_REPORT.md](docs/PHASE6_1_RELIABILITY_REPORT.md).
* Open: columns stored line by line, letters lost without a trace, human review (280 blank rows), real CVs.
* Next: Phase 7, the scores ([handover](docs/PHASE7_HANDOVER.md)).

## Later: validating semantic matching

* Semantic evidence stays advisory until people have labelled independent cases.

## Phase 7: Scoring and recommendations

* Step 7.1 done: policy `config/scoring/v2.0.0.yaml` (uncalibrated), shared arithmetic with coverage and bounds, eligibility,
  units of requirements, summary of mandatory requirements ([architecture](docs/SCORING_ARCHITECTURE.md), ADR-0017).
* Step 7.2 done: `CompatibilityScorer` with policy `config/scoring/v2.1.0.yaml` (uncalibrated), 19 criteria by root cause, no number
  without its prerequisites ([description](docs/ATS_COMPATIBILITY_SCORING.md), [report](docs/PHASE7_2_REPORT.md), ADR-0018). No endpoint.
* Step 7.3 done: `JobMatchScorer` with policy `config/scoring/v2.2.0.yaml` (uncalibrated), binary credit, one unit per wish, open
  instead of guessed ([description](docs/JOB_MATCH_SCORING.md), [report](docs/PHASE7_3_REPORT.md), ADR-0019). No endpoint. Precision
  of confirmations (73 to 80 % on harder cases) still blocks a release.
* Step 7.4 done: `POST /api/v1/scoring/compatibility`, `/job-match`, `/analyze` with policy 2.2.0 (uncalibrated, experimental),
  one parse and one CV extraction per request, advisory isolated from the scores ([API](docs/SCORING_API.md),
  [report](docs/PHASE7_4_REPORT.md), ADR-0020). Authentication, rate limits and deployment stay in Phase 10.
* Step 7.5 done: final verification, no change to any policy ([final report](docs/PHASE7_FINAL_REPORT.md),
  [validation](docs/SCORING_VALIDATION.md), [error analysis](docs/SCORING_ERROR_ANALYSIS.md)). Arithmetic, availability,
  determinism, semantic isolation and fairness checks pass. Keyword lists, hidden text and false confirmations raise the job
  match score; all labels are the author's. Phase 8 starts with independent labels
  ([protocol](docs/PHASE8_EVALUATION_PROTOCOL.md), [handover](docs/PHASE8_HANDOVER.md)).
* Not done in Phase 7 and moved on: recommendations, `POST /api/v1/analyze` with an `AnalysisReport`.
* `RecommendationGenerator`, built from deductions and missing requirements (not started).
* `POST /api/v1/analyze`, which takes a CV plus an optional JD and returns an `AnalysisReport` (not started).
* Determinism tests: repeated runs give identical scores (done in 7.4 and 7.5).
* Keyword-stuffing adversarial tests (done in 7.5: stuffing earns nothing beyond one listing, but one listing earns full credit).

## Phase 8: Independent evaluation

* Step 8.1 done: rubrics ([annotation](docs/HUMAN_ANNOTATION_RUBRIC.md), [scores](docs/HUMAN_SCORING_RUBRIC.md)),
  [protocol](docs/INDEPENDENT_EVALUATION_PROTOCOL.md), [acquisition plan](docs/DATASET_ACQUISITION_PLAN.md),
  [reviewer instructions](docs/HUMAN_REVIEW_INSTRUCTIONS.md), blank reviewer copies of the 512 rows in
  `evaluation/review_kits/phase8_1/`, `evaluation/tools/review_kit.py` ([report](docs/PHASE8_1_REPORT.md)). No engine change,
  no label, no measurement.
* Step 8.2A done: a 30-case matching pilot of the rubric ([protocol](docs/PILOT_PROTOCOL.md),
  [reviewer guide](docs/PILOT_REVIEWER_GUIDE.md), [first collection](docs/PILOT_DATA_COLLECTION_PLAN.md),
  [report](docs/PHASE8_2A_REPORT.md)): blank Excel workbooks and ZIP packages for reviewers A and B in
  `evaluation/review_kits/pilot_8_2a/`, `evaluation/tools/pilot.py`. No answers, no agreement, no engine change.
* Step 8.2B (human review of the pilot and the full kit) is postponed: no reviewer answers exist, and none are simulated.
* Step 8.3 done: score manipulation protection and evidence eligibility ([report](docs/PHASE8_3_REPORT.md),
  [rules](docs/EVIDENCE_ELIGIBILITY.md), [protection](docs/SCORE_MANIPULATION_PROTECTION.md),
  [evaluation](docs/MANIPULATION_EVALUATION.md)). Matching policy 1.2.0 and scoring policy 2.3.0 (weights and formulas of
  2.2.0) are active in `.env`: hidden text, copied job-description text and keyword collections earn nothing, text of unknown
  visibility stays open, "experience with" needs more than a list and "professional" more than a project. Synthetic,
  author-labelled regression sets only.
* Step 8.4 done: evidence interpretation and requirement matching accuracy ([report](docs/PHASE8_4_REPORT.md),
  [rules](docs/EVIDENCE_INTERPRETATION.md), [evaluation](docs/MATCHING_ACCURACY_EVALUATION.md)). Matching policy 1.3.0 and
  scoring policy 2.4.0 (weights and formulas of 2.2.0) are active in `.env`: passive contact, other people's work, learning,
  plans, stated levels, lapsed or planned certificates and indirect denials are read per sentence. The frozen synthetic test
  split **missed every accuracy target** (accuracy 64.8%, confirmed precision 80.5%); kept as recorded.
* Step 8.5 done: job description extraction accuracy and CV extraction corrections ([report](docs/PHASE8_5_REPORT.md),
  [job rules](docs/JD_EXTRACTION_ACCURACY.md), [CV rules](docs/CV_EXTRACTION_CORRECTIONS.md),
  [evaluation](docs/EXTRACTION_EVALUATION_V2.md)). Extraction configuration 1.1.0 is active in `.env`; matching, scoring,
  weights and formulas are unchanged. On the frozen synthetic test split requirement F1 rose from 72.9% to 95.6%; the targets
  for priority, conditions (recall 40%), groups, sections, education and certificates were **missed**.
* Step 8.6 done: experience analysis ([report](docs/PHASE8_6_REPORT.md), [calculation](docs/EXPERIENCE_CALCULATION.md),
  [policy](docs/EXPERIENCE_MATCHING_POLICY.md), [evaluation](docs/EXPERIENCE_EVALUATION.md)). Extraction 1.2.0, matching 1.4.0
  and scoring 2.5.0 are active in `.env`; weights and formulas are unchanged. On the frozen synthetic test
  split correct durations rose from 40.4% to 93.9% with no false confirmation; the targets for dates, all durations, exact roles
  and skills were **missed**.
* Next, not started: Step 8.7 ([handover](docs/PHASE8_7_HANDOVER.md)): layout and parser problems.
* Step 8.7A, not started: the extraction problems left from step 8.5 (conditions first, then headings, paragraphs, compound
  lists, grouping, education, certificates, position-based applicability ids).
* Step 8.8, not started: scoring denominator, coverage and abstention.
* Human review (8.2B) moves behind Phase 9.1 (see "Human validation and calibration").

## Phase 9.1: Resume Strength engine (proposed, not started)

A third score next to ATS Compatibility and Job Match, never merged with them. The proposal, its provisional weights and
its rules: [docs/RESUME_STRENGTH_ARCHITECTURE.md](docs/RESUME_STRENGTH_ARCHITECTURE.md).

* 9.1A: definitions, rubric, category policy and labelled examples.
* 9.1B: statement analysis (own contribution, results, vague and repeated wording).
* 9.1C: language, clarity and completeness by career stage.
* 9.1D: scoring policy, explanations, suggestions without invented content, API.
* 9.1E: evaluation, fairness and robustness of all three scores; preparation for calibration.

## Later: Human validation and calibration (after all three scoring engines exist)

Moved here from Phase 8 in step 8.6, so that people review the finished set of scores once. The reviewer kits of steps
8.1 and 8.2A stay unchanged and start this work ([8.2 handover](docs/PHASE8_2_HANDOVER.md)).

* A labelled dataset with ≥2 annotators per item, split by source into
  validation and a held-out test set.
* An evaluation CLI producing MAE, RMSE, Spearman ρ against human scores, consistency,
  and false-positive/false-negative listings.
* Weight calibration on validation, released as a new scoring config with
  `calibration.status: calibrated`.
* A single test-set evaluation per release, published with version provenance.

## Later (optional): Local LLM assistance

* Qwen3 through Ollama, for requirement extraction only. Its output is validated into
  `JobRequirement` with evidence spans, gated behind a setting, and benchmarked against
  the rule-based extractor. It has no role in scoring.

## Later: Integration hardening (planned as Phase 8 before Step 8.1; Phase 8 is now independent evaluation)

* API contract for the NestJS backend (OpenAPI), authentication, request size limits at
  the edge, concurrency and worker model, observability.

## Phase 9.2 and later: Packaging and deployment (after the engine is complete)

Deployment comes **after** the engine works end to end and is evaluated. Until then there is
no Docker requirement, no Docker Compose, no VPS, Kubernetes or cloud deployment.

* Build and verify the existing Dockerfile (Python 3.11, optional Tesseract layer,
  non-root user, read-only filesystem), and verify Python 3.11 compatibility in CI.
* Verify the POSIX resource limits (`RLIMIT_AS`/`RLIMIT_CPU`) inside the container.
* Choose a deployment target and its secrets, TLS and log handling.

## Acceptance criteria applying to every phase

* `pytest`, `ruff check`, `ruff format --check` and `mypy` (strict) pass.
* No accuracy claim without a reproducible measurement on the held-out test split.
* No new paid or external AI service dependency.
