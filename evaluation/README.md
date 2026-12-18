# Evaluation

Accuracy work for the ATS engine. **No accuracy figure may be published unless it was
measured here, on the held-out test split, with the exact engine + scoring-config versions recorded.**

```
evaluation/
├── datasets/
│   ├── validation/   # empty placeholder: future human-labelled validation split
│   ├── test/         # empty placeholder: future human-labelled, HELD OUT test split
│   └── raw/          # unlabelled source documents (git-ignored)
├── datasets/parsing_v1/  # synthetic parsing dataset (Phase 2), see datasets/README.md
├── datasets/parsing_v2/  # Phase 2.1 dataset: 3 producers, drawing-order variants, review kit
├── datasets/extraction_v1/  # Phase 3 synthetic CV/JD extraction dataset (dev/val/test), review manifest
├── datasets/matching_v1/    # Phase 4 synthetic CV/job pairs (dev/val/test), review manifest
├── baselines/extraction_baselines.py  # Phase 3 Baseline A (regex/dictionary) and B (spaCy)
├── baselines/phase2/     # frozen Phase 2 engine, used only as a benchmark baseline
├── tools/            # generators, benchmark runners (v1, v2), freeze, review kit, equivalence check
├── review_kits/phase8_1/  # Step 8.1 blank reviewer copies (A and B) of the 512 review rows, score sheet
├── review_kits/pilot_8_2a/  # Step 8.2A 30-case matching pilot: blank workbooks, reviewer ZIPs, manifest (internal)
├── benchmarks/       # benchmark definitions; results/ is git-ignored except the frozen held-out run
└── metrics_reports/  # generated metric reports (git-ignored except README)
```

## Data format

One JSON Lines record per CV/JD pair, validated by
`ats_engine.evaluation.datasets.LabelledExample`:

```json
{"example_id": "val-0001", "split": "validation",
 "cv_file": "validation/docs/val-0001.pdf",
 "job_description_file": "validation/docs/val-0001.jd.txt",
 "gold_extracted_text_file": "validation/docs/val-0001.gold.txt",
 "gold_skills": ["python", "sql"],
 "gold_requirements": [{"requirement_text": "3+ years Python", "priority": "required",
                        "status": "confirmed", "cv_evidence_snippets": ["Python developer 2019-2024"]}],
 "human_scores": [{"annotator_id": "ann-01", "ats_compatibility": 78, "job_match": 64}]}
```

## Rules

* Documents must be **synthetic or fully anonymised**; never commit real CVs.
* Use pseudonymous annotator ids. Collect ≥2 annotators per example to measure
  inter-annotator agreement (the realistic ceiling for any score correlation).
* Split by *source* (e.g. by job posting), not by row, to avoid leakage.
* Calibrate only on `validation/`. Evaluate once per release on `test/`.

## Metrics (implemented in `ats_engine.evaluation.metrics`)

| Target | Metric |
|---|---|
| Text extraction | CER, WER, character accuracy, completeness, duplicate rate, reading order, layout PRF (`ats_engine.evaluation.parsing_metrics`, Phase 2; results in [docs/EVALUATION.md](../docs/EVALUATION.md)) |
| Skill extraction | precision, recall, F1 (`set_prf`, `micro_prf`) |
| Requirement matching | precision, recall, F1 per match status, confusion matrix (Phase 4; results in [docs/MATCHING_EVALUATION.md](../docs/MATCHING_EVALUATION.md)) |
| Score vs. human | MAE, RMSE, Spearman ρ |
| Determinism | `score_consistency` across repeated runs |
| Error analysis | false-positive / false-negative listings (Phase 6) |
