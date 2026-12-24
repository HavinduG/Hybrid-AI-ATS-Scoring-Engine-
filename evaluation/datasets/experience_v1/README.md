# experience_v1

Synthetic CVs, requirements and date texts for step 8.6 (experience analysis).

**Labels were written by the AI assistant that also wrote the engine. No human reviewed them.** All
people and companies are invented. Results on this set measure agreement with the written
conventions below. They are not commercial or human-validated accuracy.

| Split | Date texts | CVs | Use |
|---|---|---|---|
| `dev.yaml` | 16 | 12 | read, run and tuned against |
| `val.yaml` | 12 | 7 | run during development, errors read |
| `test.yaml` | 30 | 30 | written before the engine was first run on it, frozen, run once |

Each split has its own CV layouts and wording. The PDF and DOCX files are rendered by the
evaluation tool, so no binary file is stored.

## Format

- `dates`: `[text, start, end]`; `now` is an ongoing period and `null` an unknown side.
- `cases[].work`: the dated records of the CV as `type start..end`.
- `cases[].ask[]`: one requirement. `need` is `[minimum, maximum]` in months, `counts` the periods
  that are documented for it, `may` those that are only possible, `status` the expected decision.
- Months are not written down: the tool lists every calendar month of `counts` as a set and counts
  the set, so the expected number does not come from the engine's interval code.

## Conventions

- The reference date is 2026-06-30. Both the first and the last month count.
- A year alone is a range: `2020..2022` is 14 to 36 months (Dec 2020 to Jan 2022 at least).
- A skill gets a length only from its own dates, its own dated project, or wording that it was used
  for the whole job. A job that merely mentions it is `may`.
- Academic projects and volunteer work are `may` unless the requirement asks for them.
- A related title is not the requested one; the requirement stays open (`partial`).
- `ambiguous` means that the limit lies between the lower and the upper bound, or that two
  statements of the CV disagree about it.
