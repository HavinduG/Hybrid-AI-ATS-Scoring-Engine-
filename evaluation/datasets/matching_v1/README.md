# matching_v1: synthetic CV and job pairs (Phase 4)

**Synthetic, machine-labelled, NOT human-reviewed, and written by the author of the engine (an AI assistant).** No real person's data. Not evidence of real-world accuracy.

225 pairs, 3,528 requirement decisions, 337 group decisions, 15 domains. Splits: dev (seed 41001), val (42002), test (43003; generated after the freeze, run once, now **exposed**). Reference date: 2026-06-30.

* `pairs/*.json`: CV and job text, the correct structured extraction, expected statuses and groups.
* `pdf/`, `docx/`: the CV as a document. CVs tagged `incomplete_cv` have an image-only page and no DOCX version.
* `manifest.json`: counts and hashes.
* `HUMAN_REVIEW_MANIFEST.json`: the review queue; every pair is `not_reviewed`.

Pair tags: `confusable_skill`, `incomplete_cv`, `internship_only`, `irrelevant_role`, `keyword_stuffing`, `overlapping_roles`, `related_skill`, `year_only_dates`. Each requirement also has facets for the skill context, for example denied, learning or third-party.

Labels come from the facts used to write each pair, never from the engine. Biases and results: [docs/MATCHING_EVALUATION.md](../../../docs/MATCHING_EVALUATION.md). A corrected label needs a new dataset version.
