# `compatibility_v2`: diagnostic set of Phase 6.1

36 synthetic files of fictional people, made by `evaluation/tools/generate_compatibility_diagnostic.py`. The author of the engine
also wrote the files and labels, and nobody has reviewed them (`author: agent`, `human_reviewed: false`).

| Folder | Files | Use |
|---|---|---|
| `development` | 6 | while working |
| `heldout` | 29 | one run after the freeze `phase6_1`; exposed since then |
| `corrected` | 1 | the repaired soft-hyphen file of `compatibility_v1`; an exposed case, never counted as held-out |

* All files of one candidate are in one split. No picture, font or person of `heldout` is in `development`.
* Labels were written before the run and describe what was put into a file. No label was made with the engine. The held-out
  pages were looked at as pictures before the run; one defect of the generator (misplaced raised figures) was repaired then.
* Extra labels: honest outcomes for single rules (`expect`), state of unsupported checks (`checks`), page kinds, root causes that
  may be scored (`eligible`), and problems that the engine says it cannot see (`unsupported`).

## Corrected soft-hyphen file

| | `compatibility_v1/test/support-soft-hyphens.docx` | `corrected/support-soft-hyphens-corrected-1.docx` |
|---|---|---|
| Status | unchanged: file, label and result | new |
| U+00AD in the file | **0** | 7 |
| Why | the change looked for "ment" and "tion", which the text does not contain | a soft hyphen in the middle of every word with more than 8 letters |
| Result | miss, stays counted in the Phase 6 numbers | found by TYP-005, also by the Phase 6 engine |
