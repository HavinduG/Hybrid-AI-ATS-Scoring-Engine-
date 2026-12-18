# ATS compatibility analysis

Answers one question: **can software read this file?** It looks at the document, never at the candidate, and needs no
job description. There is no score; that is Phase 7.

| System | Question | Needs a job description |
|---|---|---|
| **Compatibility** (this document) | Can the text, order, sections, contact details and dates be read? | no |
| **Job match** ([MATCHING.md](MATCHING.md)) | Does the CV show what the job asks for? | yes |

Neither reads the other's results. A missing skill is never a compatibility problem, and a table is never a missing skill.

> No commercial applicant tracking system was tested. "Pass" means that this engine saw no problem. It does not mean that
> system X accepts the file.

## How it works

```
upload ─► validation ─► [isolated process: parse once ─► probe] ─► CV extraction ─► 48 rules
       ─► findings with evidence ─► issues (one per cause) ─► recommendations + coverage
```

* **Parse** is the unchanged Phase 2 parser. The document is parsed once.
* **Probe** (`compatibility/probe.py`) reads what the parser does not report: invisible or pale text, drawn shapes, copy
  permission, footnotes, SmartArt, charts and WordArt. For pages with hardly any
  text, it draws the page small and counts rows that look like lines of text; nothing is recognised or stored. It also
  compares the outlines of letters. It opens the same file in the same isolated process and never runs
  or loads anything. If it fails, the rules that need it become `not_evaluated`.
* **Rules** (`compatibility/rules/`) are plain functions. Severity, formats, thresholds and advice are in
  [`config/compatibility/v1.1.0.yaml`](../config/compatibility/v1.1.0.yaml) (1.0.0 is kept and still loads). All rules: [COMPATIBILITY_RULES.md](COMPATIBILITY_RULES.md).
* No language model, no embedding model, no network. PyTorch is never loaded (tested).

## Outcomes

| Outcome | Meaning |
|---|---|
| `pass` | Checked, no problem seen |
| `warning` | A risk: this engine coped, other software may not; or the sign is not certain |
| `fail` | An observed problem: text is lost, changed, mixed or unreadable |
| `unknown` | Checked, but the evidence does not decide. Often `blocked_by` another problem, such as a scan |
| `not_applicable` | The document has nothing of this kind, for example no table |
| `not_evaluated` | Not run: no extraction, time limit, disabled rule or unreadable document |

`unknown` and `not_evaluated` are never counted as good or bad.

## Severity

| Level | Used when |
|---|---|
| `critical` | The document as a whole cannot be read |
| `high` | Large parts are lost, mixed or wrong |
| `medium` | Important details are lost, or likely to be lost in other software |
| `low` | A small or occasional risk |
| `informational` | Worth knowing, nothing to repair |

Severities and thresholds are **provisional choices of this project** (`calibration: uncalibrated`), not an industry
standard. They carry no points.

**Never a failure by themselves:** columns, tables, pictures, colours, photos, icons, page count, another language, years
without months, employment gaps, missing sections.

## Evidence, issues and advice

* Every warning and failure has evidence: an observation plus a page, block, table, position or text span where one
  exists. Quotes are short. Text with contact details or the name is withheld (`snippet_withheld: true`).
* Findings with the same cause form one entry in `issues`. A scanned CV gives one issue, not ten.
* Each issue has one recommendation: finding, impact, action. Advice is only about the file. It never suggests adding a
  qualification.
* Every rule result has a `kind`, and every issue a `kind`, a `scoring_eligibility` and, if another issue may have caused it,
  `possible_consequence_of`. There is still no score. See [COMPATIBILITY_RULES.md](COMPATIBILITY_RULES.md).
* `coverage` lists how many rules ran, what was left open, and the checks that this engine cannot do. `coverage.unsupported`
  says for each of those whether it matters for this file: `unknown`, `not_evaluated` or `not_applicable`, never pass or fail.
* A `pass` with entries in `open_checks` is limited: the named checks are outside what the rule can see.
* `characteristics.page_kinds` describes every PDF page: text, text and picture, scan, scan with text layer, picture, drawing,
  outlined text, little text or empty. Photos and charts are not told apart.

## API

`POST /api/v1/compatibility/analyze` (multipart form; **local development only, no authentication**)

| Field | Required | Meaning |
|---|---|---|
| `file` | yes | PDF or DOCX |
| `config_version` | no | Default: `ATS_COMPATIBILITY_CONFIG_VERSION` (1.1.0) |

```powershell
curl.exe -F "file=@C:\path\to\cv.pdf" http://127.0.0.1:8000/api/v1/compatibility/analyze
```

| Status | When |
|---|---|
| 200 | A report, also for damaged, protected or unsupported files. These have `analysis_status: unavailable` and make no statement about compatibility |
| 413 | Upload above the size limit |
| 422 | No file, or an unknown configuration version |

Shortened answer for a CV whose e-mail address is spelled out ("name at example dot org"):

```json
{
  "document_state": "valid",
  "analysis_status": "complete",
  "contains_score": false,
  "issues": [
    {"root_cause_id": "contact_details", "rule_ids": ["CON-001"], "outcome": "fail", "severity": "medium"}
  ],
  "rules": [
    {"rule_id": "CON-001", "outcome": "fail", "severity": "medium", "basis": "observed",
     "evidence": [{"observation": "Looks like an e-mail address that software cannot use.",
                   "snippet": null, "snippet_withheld": true, "page_number": 1, "block_id": "p1-b0001",
                   "span": {"start": 17, "end": 45}, "source": "extraction:contact"}]}
  ],
  "recommendations": [
    {"root_cause_id": "contact_details",
     "finding": "An e-mail address is written in a form that cannot be read.",
     "impact": "Software cannot fill in a way to contact the candidate.",
     "action": "Write an e-mail address or a phone number as normal text, without spaces or replacements inside."}
  ],
  "coverage": {"rules_total": 48, "performed": 37,
               "outcomes": {"pass": 36, "warning": 0, "fail": 1, "unknown": 0, "not_applicable": 11, "not_evaluated": 0}}
}
```

From Python: `CompatibilityAnalyzer(settings, extraction).analyze_upload(filename, data)`. With an already parsed document,
use `analyze_document(document, probe)`; nothing is parsed again.

## What can and cannot be checked

| Check | Supported | Partly | Unsupported | Reason |
|---|---|---|---|---|
| File type, damage, password, limits | ✔ | | | |
| Scanned pages of text | ✔ | | | by rows that look like lines of text. Handwriting and sideways scans stay `unknown` |
| Pages with only a photo, chart or drawing | | ✔ | | reported as `unknown`: what they show is not read |
| Text as drawn outlines | | ✔ | | by rows of shapes; other drawings are `unknown` |
| Quality of OCR text | | | ✔ | Tesseract is not installed; OCR was never measured |
| PDF columns, reading order | | ✔ | | mixed columns are found only if the file stores them apart; large slanted background text can cause a false warning |
| DOCX columns, order, tables, nesting | ✔ | | | from the file structure |
| DOCX pages, overlaps, page edges | | | ✔ | a DOCX has no pages until it is rendered |
| Overlapping text in PDF | | ✔ | | if letters cover each other by a tenth or more; whether the text is garbled is not known |
| Headers and footers | ✔ | | | in a PDF they are recognised by position and repetition |
| Text in text boxes, SmartArt, charts, WordArt, notes (DOCX) | ✔ | | | |
| Text inside pictures | | | ✔ | needs OCR; pictures from a quarter of the page are reported as `unknown`; smaller ones only in `coverage.unsupported` |
| Lost or wrongly decoded characters | | ✔ | | not if the result is still valid letters, such as "fi" lost in "files" |
| Invisible, off-page, tiny, pale text | | ✔ | | solid fills only; over pictures, gradients or styled tables it is `unknown` |
| Skill bars, dots, stars | | | ✔ | levels are never guessed |
| Sections, contact details, dates | | ✔ | | English only; other languages give `unknown` |
| Behaviour of commercial systems | | | ✔ | none was tested |

## Security and privacy

* Files are untrusted. Validation, size limits, the isolated process and its time limit are those of the parser. The probe
  has its own limits for objects, areas and items; the rules stop after 10 s; at most 5 pieces of evidence per rule are
  returned.
* Macros, scripts and embedded objects are never run, and links and external files are never opened.
* Nothing is stored. Logs have a fingerprint and times, no text from the CV (tested).
* No statement about protected characteristics, employers or institutions.
* **Windows has no memory limit for the worker process**, only the time limit. This needs a Job Object and is still open.
* There is no authentication and no rate limit. Do not expose the API.

## Results

All files are synthetic, made by the author of the engine, and not human-reviewed.

* Phase 6, held-out: 8 of 10 concrete problems found, one false failure.
* Phase 6.1, 29 new held-out files: 8 of 10 found, no false failure. The two misses are unsupported checks.

**The targets for recall and F1 were missed both times.** See [COMPATIBILITY_EVALUATION.md](COMPATIBILITY_EVALUATION.md)
and [PHASE6_1_RELIABILITY_REPORT.md](PHASE6_1_RELIABILITY_REPORT.md).
