# `compatibility_v1` and `compatibility_review_v1` (Phase 6)

70 synthetic CV files with known technical problems; all people, organisations and contact details are fictional. Each split
has the files and `labels.json`. Meaning of the labels, protocol and results:
[docs/COMPATIBILITY_EVALUATION.md](../../docs/COMPATIBILITY_EVALUATION.md). This note lies outside the folder because the
folder is frozen.

* `concrete`: text is lost, changed, mixed or unreadable. Otherwise the problem is a risk.
* `consequences`: findings that follow from the same defect; counted neither as right nor as wrong.
* `same_as`: only facts about the candidate differ, so all outcomes must be equal.
* `controls`: things that must not be reported.

**`test/` is exposed.** It was run once after the freeze and its errors were then examined.

Known errors in the labels, left as they are:

* `support-soft-hyphens` has no soft hyphens, although its label says so.
* `arch-running-header` has a page number in the footer; its label says there is no footer.

`compatibility_review_v1/` has copies under neutral names and a blank sheet for reviewers.
