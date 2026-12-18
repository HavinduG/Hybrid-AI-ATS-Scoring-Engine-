# Benchmarks

Each benchmark run must record: engine version, scoring config version, component
versions (names + versions from the report), model identifiers, hardware, dataset split
and dataset hash. Results go in `results/` (git-ignored); summaries worth keeping are
committed as dated Markdown files here.

Planned benchmarks (Phase 6): parser comparison (pdfplumber vs. alternatives), embedding
model comparison for semantic matching, cross-encoder on/off ablation, latency per page.
