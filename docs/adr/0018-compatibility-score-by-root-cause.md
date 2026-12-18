# ADR-0018: The compatibility score has one fixed criterion per root cause

**Status:** accepted (Phase 7.2).

## Context

Phase 6 returns 48 rule results and groups problems into 36 root causes. A score needs a denominator that does not depend on what was
found. Nothing has been calibrated, so any number per severity would be invented.

## Decision

1. The policy (2.1.0) lists 19 criteria, each a root cause with its rules. The other causes are prerequisites or not scored, each with a
   reason. The schema refuses a rule or cause without exactly one role.
2. Credit is 1 or 0. Only an eligible failure gives 0. Only rules that all ran and passed give 1. Everything else is open.
3. Criteria share the weight of their category equally.
4. Conditions without which a number would mislead come first: the file opens, it has text, at least 60 words, at most half of the pages
   with unread text. If one is missing there is no value, whatever the coverage is.
5. Unread pages or other open points without a criterion remove the bounds.
6. The scorer takes the complete report. The projection `scoring_input` lacks the messages, page kinds and advice that an
   explanation needs. Eligibility still comes only from the projection.
7. GRA-004 (text in embedded objects) moves to text accessibility: it belongs to the cause `text_in_graphics`. Version 2.0.0 stays as it is.

## Rejected

* **One criterion per rule.** One cause would cost up to three times.
* **Deductions per finding.** They have no limit, and long documents would lose more.
* **Deductions per page.** More honest for long documents, but it needs a scale that nobody has calibrated.
* **Warnings at half credit.** An invented number; some known warnings are false.
* **0 for a scan.** Nobody read the document. The failure and the advice are shown without a number.
* **Treating unsupported checks of Word files as not applicable.** It would hide that they matter.

## Consequences

Equal parts make the price of a criterion depend on how many neighbours it has. A failure that becomes unknown raises the value; the
coverage, the bounds and the status show it. Word files are always `incomplete`.
