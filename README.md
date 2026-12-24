# ATS Scoring Engine

An independent, explainable, evidence-based engine that analyses CVs (PDF/DOCX) and,
optionally, a job description, producing two independent scores:

* **ATS Compatibility Score (0–100)**: how reliably the CV can be parsed and read. No
  job description needed.
* **Job Match Score (0–100)**: how well the CV's evidence covers the job's
  requirements. A job description is required.

Every matched requirement points to CV evidence, and every deduction cites a rule id and
evidence. If information is missing, the engine reports `insufficient_information`
instead of a number. The scores come from this project's own versioned algorithm. They
do **not** reproduce any commercial ATS.

> **Status: Phase 4 (requirement matching) implemented; its held-out accuracy targets were not all met.**
> `POST /api/v1/matching/analyze` compares a CV with a job description and reports, for every
> requirement, one of eight statuses with evidence, rule ids and an explanation. It is
> rule-based and local, and it gives **no score, ranking or hiring decision**.
>
> On the single held-out run (**synthetic, not human-reviewed, same author as the engine**),
> end-to-end confirmed precision / recall / F1 was **89.3 / 98.3 / 93.6** (targets 97 / 92 / 94),
> and denied skills were missed completely (**0%**) because of one unlisted phrasing. That was
> fixed afterwards; the same data, now exposed, gives 100 / 100 / 100, which is not an
> independent result. See [docs/MATCHING_EVALUATION.md](docs/MATCHING_EVALUATION.md).
>
> **Phase 5.0, step 4.1** corrected how denials, job priorities and years of experience are read. On new
> held-out sentences (synthetic, same author, not human-reviewed), denial recall is **74%** (target 98%)
> and confirmed precision **67%** (target 97%), up from 13% and 42%. See
> [docs/MATCHING_RELIABILITY_REPORT.md](docs/MATCHING_RELIABILITY_REPORT.md).
>
> **Phase 5.0, step 4.2** confirms a requirement only on positive evidence. On 82 new cases (same limits:
> synthetic, same author, not human-reviewed), confirmed precision is **79%** (target 97%), up from 61%
> for the previous engine. See [docs/POSITIVE_EVIDENCE_REPORT.md](docs/POSITIVE_EVIDENCE_REPORT.md).
>
> **Phase 6** checks whether software can read a CV file (`POST /api/v1/compatibility/analyze`): 48 rules with evidence,
> no job description, no model and no score. On held-out files (synthetic, same author, not human-reviewed), it found 8 of 10
> concrete problems with one false failure, below its targets. No commercial ATS was tested. See
> [docs/ATS_COMPATIBILITY.md](docs/ATS_COMPATIBILITY.md).
>
> **Phase 6.1** makes the findings safer to score later: pages with a photo or chart are `unknown` instead of a failure, and each
> problem says whether it may count. On 29 new files (same limits), it found 8 of 10 concrete problems with no false failure;
> recall is below target. See [docs/PHASE6_1_RELIABILITY_REPORT.md](docs/PHASE6_1_RELIABILITY_REPORT.md).
>
> **Phase 7.4** returns the two scores over HTTP (`POST /api/v1/scoring/compatibility`, `/job-match`, `/analyze`): uncalibrated,
> experimental, never combined, each with status, coverage, bounds and contributions. One parse serves both. See
> [docs/SCORING_API.md](docs/SCORING_API.md) and [docs/PHASE7_4_REPORT.md](docs/PHASE7_4_REPORT.md).
>
> **Phase 7.5** verified both scores end to end and closed Phase 7: the arithmetic, availability states, semantic isolation and
> fairness checks pass, but keyword lists, hidden text and false confirmations still raise the job match score, and no case has
> been reviewed by a person. Not production-ready. See [docs/PHASE7_FINAL_REPORT.md](docs/PHASE7_FINAL_REPORT.md).
>
> **Phase 5 is complete as software, but not validated for production**: no case has been reviewed by a person yet.
> See [docs/PHASE5_FINAL_REPORT.md](docs/PHASE5_FINAL_REPORT.md).
>
> **Phase 5.0, step 9** adds optional semantic evidence retrieval: a local model lists CV passages similar to
> each requirement. It is experimental, off by default, and never changes a status. See
> [docs/SEMANTIC_MATCHING.md](docs/SEMANTIC_MATCHING.md).
>
> **Phase 3 (information extraction):** on top of Phase 2/2.1 parsing, a deterministic, rule-based, evidence-linked extractor turns a
> CV into sections, skills with context, employment, education, certifications, projects,
> achievements and languages, with contact details kept separate and redacted by default. It
> also turns a job description into prioritised, grouped requirements
> (`POST /api/v1/documents/extract`, `POST /api/v1/jobs/extract`, local development only).
>
> On a **synthetic, not human-reviewed** held-out split (same author as the engine), every
> target was met except section detection: F1 **93.8 vs ≥ 95**. Skills F1 was 99.4 on oracle text
> and 97.9 end-to-end from PDF; requirements F1 99.6. See
> [docs/EXTRACTION_EVALUATION.md](docs/EXTRACTION_EVALUATION.md). These are not real-world
> accuracy figures. Parsing (Phase 2.1) remains at 3.40% CER on clean synthetic documents
> ([docs/EVALUATION.md](docs/EVALUATION.md)). An **uncalibrated** ATS compatibility score
> ([docs/ATS_COMPATIBILITY_SCORING.md](docs/ATS_COMPATIBILITY_SCORING.md)) and job match score
> ([docs/JOB_MATCH_SCORING.md](docs/JOB_MATCH_SCORING.md)) exist as Python classes. **No endpoint returns a score.** See [PROJECT_PLAN.md](PROJECT_PLAN.md).

## Requirements

* Python 3.11–3.13. The target runtime is 3.11, but development and all measured results
  used **Python 3.13.1 on Windows 11**; 3.11 has not been verified yet.
* Optional: the Tesseract OCR binary, only if you enable OCR (see [docs/PARSING.md §7](docs/PARSING.md)).
  Nothing is downloaded automatically.
* Docker is **not** required. A Dockerfile exists, but it has not been built or verified in Phase 2.

## Install

```powershell
py -3.11 -m venv .venv          # or any 3.11–3.13 interpreter
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
copy .env.example .env          # optional
```

On Linux/macOS: `python3.11 -m venv .venv && source .venv/bin/activate`.

Optional extras (only install what the phase you're on needs; none download models):

| Extra | Contents | Phase |
|---|---|---|
| `parsing` | pdfplumber, python-docx, lxml, pytesseract, Pillow, python-multipart | 2 |
| `nlp` | spaCy (evaluation Baseline B only), RapidFuzz (restricted fuzzy skill matching) | 3 |
| `ml` | PyTorch (CPU), Transformers, Sentence Transformers, scikit-learn (not used yet) | 5+ |
| `eval` | scikit-learn, SciPy, RapidFuzz, reportlab, pypdf (dataset generation and benchmarks) | 2, 6 |
| `all` | all of the above | n/a |

```powershell
pip install -e ".[dev,parsing,eval]"   # what Phase 2 development and benchmarks use
```

### ML dependencies (CPU only, Windows, Python 3.13)

Exact versions are in `requirements/ml-constraints.txt`; `requirements/before-ml.txt` is the
environment before they were added. Neither command downloads a model.

```powershell
pip install --no-cache-dir -c requirements\ml-constraints.txt --index-url https://download.pytorch.org/whl/cpu torch
```

```powershell
pip install --no-cache-dir -c requirements\ml-constraints.txt -e ".[ml]"
```

Models will be stored on D: (about 0.5 GB planned). Set this once, then open a new terminal:

```powershell
[Environment]::SetEnvironmentVariable('HF_HOME', 'D:\ATS-Models', 'User')
```

```powershell
[Environment]::SetEnvironmentVariable('ATS_MODEL_CACHE_DIR', 'D:\ATS-Models\hub', 'User')
```

Then install the pinned embedding model (91 MB; add `--model all-mpnet-base-v2` for the second one, 438 MB); details in [docs/MODELS.md](docs/MODELS.md):

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py install
```

## Run

```powershell
python -m ats_engine                       # uses ATS_HOST / ATS_PORT (default 127.0.0.1:8000)
# or
uvicorn ats_engine.main:app --reload
```

* `GET /health`: liveness
* `GET /health/ready`: scoring policy (2.5.0), matching, compatibility and extraction versions, calibration status, and whether each
  optional component is installed, enabled and implemented
* `POST /api/v1/documents/parse`: parse a PDF/DOCX into a `ParsedDocument` (text in reading
  order, blocks with source references, layout findings). **The response contains the
  CV's personal data and there is no authentication yet. Local development only.**
  Errors and examples: [docs/PARSING.md §11](docs/PARSING.md).
* `POST /api/v1/documents/extract`: parse and extract a CV profile with evidence
  (`?include_contact=false` by default, so contact details are redacted). **Local development only.**
* `POST /api/v1/jobs/extract`: JSON `{"text": "..."}` → JD sections, requirements, priorities,
  groups. The text is treated as untrusted data.
* `POST /api/v1/matching/analyze`: CV file plus job description → a status, evidence and explanation
  for each requirement ([docs/MATCHING.md](docs/MATCHING.md)). **Local development only.**
  `?mode=semantic_advisory` adds similar passages ([docs/SEMANTIC_MATCHING.md](docs/SEMANTIC_MATCHING.md)).
* `POST /api/v1/compatibility/analyze`: CV file → problems that keep software from reading it, with evidence and
  advice ([docs/ATS_COMPATIBILITY.md](docs/ATS_COMPATIBILITY.md)). **Local development only.**
* `POST /api/v1/scoring/compatibility`, `/job-match`, `/analyze`: CV file (plus job description) → the two uncalibrated
  scores with their coverage, bounds and evidence ([docs/SCORING_API.md](docs/SCORING_API.md)). **Local development only.**
* `GET /docs`: OpenAPI UI (disabled when `ATS_ENVIRONMENT=production`)

```powershell
curl.exe -F "file=@C:\path\to\cv.pdf" http://127.0.0.1:8000/api/v1/documents/parse
```

## Test and quality checks

```powershell
.\.venv\Scripts\python.exe -m pytest                         # all tests (1 Tesseract test is skipped without the binary)
.\.venv\Scripts\python.exe -m pytest tests\parsing tests\security tests\regression
.\.venv\Scripts\python.exe -m pytest --cov=ats_engine --cov-report=term
.\.venv\Scripts\python.exe -m ruff check src tests evaluation
.\.venv\Scripts\python.exe -m ruff format --check src tests evaluation
.\.venv\Scripts\python.exe -m mypy                           # strict, on src
```

Extraction benchmark (about 2 minutes per split; add `--skip-baseline-b` without spaCy):

```powershell
$env:PYTHONIOENCODING = "utf-8"; .\.venv\Scripts\python.exe evaluation\tools\run_extraction_benchmark.py --split dev
```

Matching benchmark (under a minute per split):

```powershell
$env:PYTHONIOENCODING = "utf-8"; .\.venv\Scripts\python.exe evaluation\tools\run_matching_benchmark.py --split dev
```

Parsing benchmark (about 6 minutes; details in [docs/EVALUATION.md](docs/EVALUATION.md)):

```powershell
$env:PYTHONIOENCODING = "utf-8"; .\.venv\Scripts\python.exe evaluation\tools\run_parsing_benchmark.py
```

## Docker (not verified)

A Dockerfile is kept for later deployment work. It was **not built or tested** in Phase 2,
and it does not include the Tesseract binary. Docker is not needed for development.

```bash
docker build -t ats-engine .
docker run --rm -p 8000:8000 ats-engine
```

## Configuration

All settings are environment variables prefixed with `ATS_` (see [.env.example](.env.example)).
Scoring weights, thresholds and deduction rules are in versioned files under
[config/scoring/](config/scoring/), and parsing and layout thresholds under
[config/parsing/](config/parsing/), extraction limits and thresholds under
[config/extraction/](config/extraction/), the matching policy under
[config/matching/](config/matching/) (1.2.0 adds evidence eligibility: hidden, copied and keyword text earns nothing; 1.3.0 adds evidence interpretation; 1.4.0 adds experience calculation),
semantic retrieval under
[config/semantic/](config/semantic/), and the skills taxonomy under
[data/taxonomy/](data/taxonomy/). They are immutable once released: to change anything, add a new version.

## Documentation

* [ARCHITECTURE.md](ARCHITECTURE.md): design, layers, invariants, security model
* [PROJECT_PLAN.md](PROJECT_PLAN.md): phased roadmap and acceptance criteria
* [docs/PARSING.md](docs/PARSING.md): PDF/DOCX parsing, layout, reading order, OCR,
  normalisation, output schema, limits, security, API and limitations
* [docs/EVALUATION.md](docs/EVALUATION.md): parsing dataset, method and measured results
* [docs/NLP_EXTRACTION.md](docs/NLP_EXTRACTION.md): CV extraction (sections, skills and context,
  employment, dates, durations, education, certifications, evidence, uncertainty, API)
* [docs/JD_REQUIREMENTS.md](docs/JD_REQUIREMENTS.md): job requirement extraction, priority, groups
* [docs/TAXONOMY.md](docs/TAXONOMY.md): taxonomy format, alias resolution, ambiguity, ESCO import
* [docs/INSTALLATION_NLP.md](docs/INSTALLATION_NLP.md): optional NLP dependencies (manual)
* [docs/EXTRACTION_EVALUATION.md](docs/EXTRACTION_EVALUATION.md): extraction dataset, metrics,
  baselines and measured results
* [docs/PHASE3_REPORT.md](docs/PHASE3_REPORT.md): Phase 3 final report
* [docs/MATCHING.md](docs/MATCHING.md): requirement matching, statuses, policy, API, performance, limits
* [docs/MATCHING_EVALUATION.md](docs/MATCHING_EVALUATION.md): matching dataset, baselines and measured results
* [docs/MATCHING_RELIABILITY_REPORT.md](docs/MATCHING_RELIABILITY_REPORT.md): denial, priority and experience corrections, results and known gaps
* [docs/SEMANTIC_MATCHING.md](docs/SEMANTIC_MATCHING.md): optional semantic evidence retrieval: modes, settings, fallback, limits
* [docs/PHASE5_FINAL_REPORT.md](docs/PHASE5_FINAL_REPORT.md): all Phase 5 results, decisions, scoring contract and release blockers
* [docs/HUMAN_REVIEW_GUIDE.md](docs/HUMAN_REVIEW_GUIDE.md): how to review the prepared cases
* [docs/ATS_COMPATIBILITY.md](docs/ATS_COMPATIBILITY.md): document compatibility: outcomes, API, limits
* [docs/COMPATIBILITY_RULES.md](docs/COMPATIBILITY_RULES.md): all compatibility rules
* [docs/COMPATIBILITY_EVALUATION.md](docs/COMPATIBILITY_EVALUATION.md): its data, results, errors and speed
* [docs/PHASE6_REPORT.md](docs/PHASE6_REPORT.md): Phase 6 final report
* [docs/PHASE6_1_RELIABILITY_REPORT.md](docs/PHASE6_1_RELIABILITY_REPORT.md): corrections, scoring eligibility, new results
* [docs/SCORING_ARCHITECTURE.md](docs/SCORING_ARCHITECTURE.md): the two scores, their parts and states
* [docs/SCORING_MATHEMATICS.md](docs/SCORING_MATHEMATICS.md): formulas, coverage, bounds, missing information
* [docs/SCORING_CONFIGURATION.md](docs/SCORING_CONFIGURATION.md): weights and policies, all uncalibrated
* [docs/ATS_COMPATIBILITY_SCORING.md](docs/ATS_COMPATIBILITY_SCORING.md): the compatibility score, its criteria, examples and limits
* [docs/PHASE7_2_REPORT.md](docs/PHASE7_2_REPORT.md): how the score behaves on known documents
* [docs/JOB_MATCH_SCORING.md](docs/JOB_MATCH_SCORING.md): the job match score, its credit rules, merging, examples and limits
* [docs/PHASE7_3_REPORT.md](docs/PHASE7_3_REPORT.md): how it behaves on known cases, and what false confirmations do to it
* [docs/SCORING_API.md](docs/SCORING_API.md): the scoring endpoints: requests, responses, errors, limits, examples
* [docs/PHASE7_4_REPORT.md](docs/PHASE7_4_REPORT.md): the API step: tests, running server, speed, limits
* [docs/PHASE7_HANDOVER.md](docs/PHASE7_HANDOVER.md): the state of Phase 7 and what step 7.5 can build on
* [docs/PHASE7_FINAL_REPORT.md](docs/PHASE7_FINAL_REPORT.md): Phase 7 final report (step 7.5 verification)
* [docs/SCORING_VALIDATION.md](docs/SCORING_VALIDATION.md): what was verified about both scores, with results
* [docs/SCORING_ERROR_ANALYSIS.md](docs/SCORING_ERROR_ANALYSIS.md): which component causes which score error
* [docs/PHASE8_EVALUATION_PROTOCOL.md](docs/PHASE8_EVALUATION_PROTOCOL.md): how Phase 8 should measure accuracy (proposal)
* [docs/PHASE8_HANDOVER.md](docs/PHASE8_HANDOVER.md): what Phase 8 can rely on and where to start
* [docs/PHASE8_1_REPORT.md](docs/PHASE8_1_REPORT.md): Step 8.1, evaluation rubrics and reviewer kit
* [docs/HUMAN_ANNOTATION_RUBRIC.md](docs/HUMAN_ANNOTATION_RUBRIC.md) and [docs/HUMAN_SCORING_RUBRIC.md](docs/HUMAN_SCORING_RUBRIC.md): how people label and score
* [docs/HUMAN_REVIEW_INSTRUCTIONS.md](docs/HUMAN_REVIEW_INSTRUCTIONS.md): instructions for reviewers A and B and the adjudicator
* [docs/INDEPENDENT_EVALUATION_PROTOCOL.md](docs/INDEPENDENT_EVALUATION_PROTOCOL.md) and [docs/DATASET_ACQUISITION_PLAN.md](docs/DATASET_ACQUISITION_PLAN.md): how the evaluation will be run and the data obtained
* [docs/PHASE8_2_HANDOVER.md](docs/PHASE8_2_HANDOVER.md): what Step 8.2 starts from
* [docs/PHASE8_3_REPORT.md](docs/PHASE8_3_REPORT.md): Step 8.3, score manipulation protection and evidence eligibility
  ([eligibility rules](docs/EVIDENCE_ELIGIBILITY.md), [protection](docs/SCORE_MANIPULATION_PROTECTION.md),
  [evaluation](docs/MANIPULATION_EVALUATION.md), [handover](docs/PHASE8_4_HANDOVER.md)); Step 8.2B (human review) is postponed
* [docs/PHASE8_6_REPORT.md](docs/PHASE8_6_REPORT.md): Step 8.6, experience analysis ([calculation](docs/EXPERIENCE_CALCULATION.md), [policy](docs/EXPERIENCE_MATCHING_POLICY.md), [evaluation](docs/EXPERIENCE_EVALUATION.md), [handover](docs/PHASE8_7_HANDOVER.md))
* [docs/RESUME_STRENGTH_ARCHITECTURE.md](docs/RESUME_STRENGTH_ARCHITECTURE.md): proposal for a third score, Resume Strength (Phase 9.1, not implemented)
* [docs/PHASE8_5_REPORT.md](docs/PHASE8_5_REPORT.md): Step 8.5, job description and CV extraction ([job rules](docs/JD_EXTRACTION_ACCURACY.md), [CV rules](docs/CV_EXTRACTION_CORRECTIONS.md), [evaluation](docs/EXTRACTION_EVALUATION_V2.md), [handover](docs/PHASE8_6_HANDOVER.md))
* [docs/PHASE8_4_REPORT.md](docs/PHASE8_4_REPORT.md): Step 8.4, evidence interpretation ([rules](docs/EVIDENCE_INTERPRETATION.md), [evaluation](docs/MATCHING_ACCURACY_EVALUATION.md))
* [docs/PHASE8_2A_REPORT.md](docs/PHASE8_2A_REPORT.md): Step 8.2A, the 30-case matching pilot ([protocol](docs/PILOT_PROTOCOL.md), [reviewer guide](docs/PILOT_REVIEWER_GUIDE.md), [first data collection](docs/PILOT_DATA_COLLECTION_PLAN.md))
* [docs/PHASE6_HANDOVER.md](docs/PHASE6_HANDOVER.md): what ATS compatibility analysis can build on
* [docs/HYBRID_INTEGRATION_REPORT.md](docs/HYBRID_INTEGRATION_REPORT.md): step 9 results
* [docs/SEMANTIC_EVALUATION.md](docs/SEMANTIC_EVALUATION.md): what the MiniLM embedding model can and cannot do (experiment)
* [docs/MODEL_COMPARISON.md](docs/MODEL_COMPARISON.md): MiniLM, MPNet and TF-IDF compared (experiment; not used by the app)
* [docs/CROSS_ENCODER_EVALUATION.md](docs/CROSS_ENCODER_EVALUATION.md): reranking with a Cross-Encoder, tested and not adopted
* [docs/NLI_EVALUATION.md](docs/NLI_EVALUATION.md): checking confirmations with an NLI model, tested and not adopted
* [docs/PHASE4_REPORT.md](docs/PHASE4_REPORT.md): Phase 4 final report
* [docs/adr/](docs/adr/): architecture decision records
* [evaluation/README.md](evaluation/README.md): evaluation layout and rules
#   H y b r i d - A I - A T S - S c o r i n g - E n g i n e -  
 