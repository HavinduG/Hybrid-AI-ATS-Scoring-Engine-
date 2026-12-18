# reliability_v1: denial, context, priority and experience wording (Phase 5.0 step 4.1)

**Synthetic, written by the AI assistant that also wrote the rules, and NOT human-reviewed.**
No independent human-written examples were available. Results show whether the rules cover these
sentence patterns. They are not an estimate of accuracy on real CVs.

* `dev.yaml`: used to write the rules.
* `val.yaml`: other sentence patterns; looked at during development.
* `test.yaml`: written after the rules were frozen, with patterns from neither file; run once.
* `HUMAN_REVIEW_MANIFEST.json`: every case, all `not_reviewed`.

Cases are grouped by sentence pattern (`group`), and a group occurs in one split only.

Codes in `expect` (skill: code). "Denied" means the CV denies the skill, fully or in part.

| Code | Meaning | Accepted match status | Denied |
|---|---|---|---|
| D | denied outright | not_evidenced | yes |
| S | only one kind of experience denied, nothing else said | not_evidenced, insufficient_information, ambiguous | yes |
| W | weak evidence plus a denial of professional or similar use | partial | yes or no |
| P | positive statement | confirmed | no |
| H | used in the past | confirmed, partial | no |
| L | learning now | partial | no |
| N | planned only | not_evidenced, partial | no |
| U | basic or limited knowledge | partial | no |
| T | other people's skill | not_evidenced, insufficient_information | no |
| X | positive and negative evidence together | partial, contradiction, ambiguous | yes |

The first status is the one used for the macro-F1. `jd` cases give the expected priority;
`years` cases give [minimum, maximum] in years; `match` cases give accepted statuses.
A text without `cv:` is placed in a Summary section.
