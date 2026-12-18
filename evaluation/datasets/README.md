# Datasets

`validation/` and `test/` hold `*.jsonl` label files plus a `docs/` folder of
**anonymised or synthetic** documents. `raw/` is git-ignored.

No labelled CV/JD scoring data exists yet. Building the first labelled set is part of Phase 6.

## `compatibility_v1/`: files with technical problems (Phase 6)

See [compatibility_v1.md](compatibility_v1.md). The test split was run once and is exposed.

## `compatibility_v2/`: diagnostic files for pictures, scans and overlaps (Phase 6.1)

See [compatibility_v2.md](compatibility_v2.md). The held-out part was run once and is exposed.

## `parsing_v2/`: synthetic parsing dataset (Phase 2.1)

See [parsing_v2/README.md](parsing_v2/README.md). The test split was generated after the
code freeze and evaluated once (`../benchmarks/results/heldout_first_run_parsing-v2.0.0.json`).
It must not be used for tuning. If it ever is, mark it exposed in docs/EVALUATION.md.

## `parsing_v1/`: synthetic parsing dataset (Phase 2)

* **40 documents**: 28 PDF and 12 DOCX, from 20 templates × 2 fictional personas.
  `validation/` has 22 documents from 11 templates; `test/` has 18 documents from
  **9 different templates** (held out).
* Each split has `docs/` (the files) and `ground_truth/<doc_id>.json`: the expected text
  segments in reading order, critical fields, technical terms, hyperlinks, layout labels,
  page classes, OCR-required pages and the expected status without OCR. `manifest.json`
  lists every document with its SHA-256, template, domain and categories.
* **All people, organisations and contact details are fictional.** Emails and links use
  reserved `example.com/.org/.net` domains, and phone numbers use the fictional 555-01xx and
  +44 20 7946 0xxx ranges. No real personal information is included.
* Ground truth is **generated from the rendering specification**, not from any parser
  output, and every record is marked `review_status: unreviewed`. **Every fixture needs
  human review** (check that the rendered page matches the expected segments and order)
  before figures from it are used outside this project.
* Regenerate with `python evaluation/tools/generate_parsing_dataset.py`. Generation is
  deterministic: the output is byte-identical, and the SHA-256s in the manifest must not change.
* **Never edit `test/` ground truth to improve results.** After the first held-out run
  (frozen in `../benchmarks/results/heldout_first_run_parsing-v1.0.0.json`), failures
  were reproduced with new *validation* templates only. See
  [docs/EVALUATION.md](../../docs/EVALUATION.md).
