# extraction_v2: job descriptions and CVs for step 8.5

Synthetic. Written and labelled by the author of the extraction rules (an AI assistant); no
other person has reviewed the labels. Results on this set say whether the rules do what they
were built to do on wording of this kind. They are not a measurement of real job descriptions.

| Split | Job descriptions | CVs | Use |
|---|---|---|---|
| dev | 10 | 4 | read and tuned against |
| val | 10 | 4 | read and tuned against; so not held out either |
| test | 20 | 10 | run once, after `phase8.5-before-test-split` was recorded |

Domains: software engineering, full-stack, devops/cloud, data analytics, quality assurance,
accounting, administration, sales, civil engineering, healthcare. Formats: text, PDF, DOCX (PDF
and DOCX are drawn from the case and read back with the normal parser).

## Format

`@@ id | domain | format` opens a case. The lines below it are the document. A line that starts
with `=` is a label of the text line above it:

| Label | Meaning |
|---|---|
| `=S type` | the line is a heading (or an inline label) of this section type |
| `=> category \| name \| priority \| key=value …` | a requirement; keys: `min`, `max` (months), `type`, `cond` (condition as written), `depth`, `level`, `field` |
| `=G ALL(A, ANY(B, C)) \| priority` | a logical group; `ANY2` = at least two |
| `=L skill \| wording \| status` | the skill level that a CV states |
| `=E level \| field \| institution \| status` | a degree |
| `=C name \| status` | a certificate |

## Conventions

* `A and B` is one ALL group of two skills. A soft skill joined to a technical one is not.
* `Bachelor's or master's degree` is one requirement; its level is the one named first.
* A skill named inside a stated length ("3 years of Java") is part of that length. The extra
  skill requirement that the engine lists beside it is counted as `companions`, neither right
  nor wrong. The same holds for a skill named inside a duty.
* A requirement that is only true under a condition keeps the priority of its statement and gets
  `cond`.
* Labels that were wrong when first compared were corrected before the test split was run: V08,
  V10, D07, and the section labels of D01, V02 and T04. T04 was corrected from its own text,
  without running an extractor on it.
