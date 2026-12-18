# Skills taxonomy: format, alias resolution and ESCO import

## Bundled curated taxonomy

`data/taxonomy/curated/1.1.0/` (the default since Phase 4) contains `skills.psv` and `manifest.yaml`:

* 276 records: 135 technical, 92 domain, 35 tool, 14 soft (hierarchy nodes included);
* 586 aliases across 15 professional domains (software, data, devops, cybersecurity, finance and accounting, banking, HR, marketing, sales and customer service, healthcare, education, engineering, logistics, hospitality, administration).

It was written for this project and contains no third-party content. It is **not** the full ESCO taxonomy: ESCO is not bundled, and is not claimed to be integrated (see below).

**1.1.0 compared with 1.0.0.** Only the activity cues of *Leadership* changed: cues with a count, such as "led 5 staff" or "supervised 4 engineers". Skills, aliases and links are the same. In a cue, `#` stands for a number or number word. 1.0.0 is kept unchanged.

### File format (`skills.psv`)

One record per line, pipe-separated; `#` starts a comment:

```
slug | canonical name | category/subcategory | aliases (;) | flags | parents (;) | related (;) | description
python | Python | technical/programming_language | Python3;Python 3 | | programming_languages | django;flask |
go_lang | Go | technical/programming_language | Golang;Go language | cs amb nofuzzy | programming_languages | |
```

* Skill ids are `skill:<slug>`. Categories are `technical`, `tool`, `domain`, `soft`.
* **Flags** (on the canonical name):
  * `cs`: case-sensitive;
  * `amb`: ambiguous with ordinary words, so it needs technical context;
  * `abstract`: a hierarchy node, never matched;
  * `nofuzzy`: never fuzzy-matched.
* **Alias prefixes** (can be combined): `^` case-sensitive, `?` ambiguous, `~` deprecated (kept for reading old text; reported as `deprecated_alias`).
* **Activity cues**: `=> phrase; phrase` after the description lists verb phrases that *demonstrate* a soft skill ("led a team").
* `parents` builds the hierarchy. `related` lists related skills. **Related skills are never treated as equivalents**: matching "Flask" never confirms "Python".
* The loader validates the file: duplicate slugs, unknown parents or related ids, empty names, and alias collisions between skills are errors. An alias that maps to two skills must be marked ambiguous.

The taxonomy version is recorded in every skill's evidence (`taxonomy_version`) and in the extraction metadata.

## Alias resolution order

1. Exact canonical name or alias, after token normalisation (case-folding unless `cs`/`^`; `C#`, `C++`, `.NET` and `Node.js` stay single tokens). The longest match wins, and overlaps are resolved left to right.
2. Ambiguous names (`amb`/`?`) are kept only with technical context. The contexts are:
   * a skills section or a skill label ("Languages: Go, Rust");
   * a technical neighbour within 6 tokens in a list (two passes, so an accepted ambiguous neighbour can support another);
   * for lists, a domain-skill neighbour also counts.

   They are rejected before words such as "to", "ahead" and "back" ("go to"), as single letters followed by "." or after "grade", "class" or "vitamin", and as company suffixes ("Bank PLC").
3. Fuzzy matching (optional, rapidfuzz) is restricted. It is never applied across the whole taxonomy, and only:
   * to unmatched n-grams of 9 or more characters;
   * against aliases with the same token count and similar length;
   * against aliases that are not ambiguous and allow fuzzy matching;
   * with similarity of at least 92;
   * when no role noun is involved: "Administrator" never matches "administration".

   The similarity is reported as `fuzzy_similarity` and is never used as an accuracy figure.

Out-of-taxonomy terms are not extracted as skills: there is no open-vocabulary skill guessing.

## ESCO import (reproducible, manual download)

ESCO is published by the European Commission. This project does **not** download it. To use it:

1. Download the CSV export of the ESCO classification (English) from the official portal, https://esco.ec.europa.eu/en/use-esco/download. The portal asks you to accept its privacy statement and to enter an email address, then sends a link. Reuse is free with acknowledgement; changed versions must be marked as changed.
2. Run the importer, which is deterministic (sorted output, with the SHA-256 of the input CSV in the manifest):

   ```powershell
   .\.venv\Scripts\python.exe -m ats_engine.extraction.esco_import --skills-csv C:\path\to\skills_en.csv --esco-version 1.2.0 --out data\taxonomy\esco\1.2.0
   ```

   Optional: `--relations-csv` imports skill-to-skill relations, and `--occupations-csv` is only counted. The output folder also gets `collisions.json` (labels shared by several skills) and `import_report.json` (counts, time, memory). The manifest records the source, licence, attribution and file hashes.

3. Enable it next to the curated taxonomy: `ATS_TAXONOMY_EXTRA_SOURCES=["esco/1.2.0"]`.

The importer applies these rules, because ESCO labels are broad and include ordinary words:

* every imported record is `nofuzzy`;
* single-word labels are ambiguous;
* labels longer than 8 words are dropped;
* ids are `esco:<uuid>`;
* curated aliases always take precedence at load time.

`skillType: knowledge` maps to `domain`. Other types map to `technical` unless marked soft.

**Phase 4 status: not imported.** No download was found that avoids the email form, and the form was not submitted on the user's behalf. No ESCO records exist in this project. Occupations are not used by the matcher.

**Verification status.** The importer is tested on a small synthetic CSV in the ESCO column layout (`tests/extraction/test_taxonomy.py`). The real ESCO export has **not** been imported or verified in this project. The engine must not be described as ESCO-integrated until that is done and its output reviewed.
