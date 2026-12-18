# Compatibility rules

All 48 rules of compatibility configuration 1.1.0. What a rule observes is in
`src/ats_engine/compatibility/rules/`; severity, formats and advice are in
[`config/compatibility/v1.1.0.yaml`](../config/compatibility/v1.1.0.yaml). A test fails when a
rule is missing here. Background: [ATS_COMPATIBILITY.md](ATS_COMPATIBILITY.md).

**How to read the tables.** "Can give" lists the problem outcomes with their severity. Every rule
can also give `pass`, `unknown`, `not_applicable` or `not_evaluated`. "None" means that the rule
only describes or stays `unknown`. "Root cause" is the issue that a finding belongs to. Rules have
version 1.0.0, except TEXT-001, TEXT-002, TEXT-003, LYT-003, GRA-001, HID-001 and HID-004, which Phase 6.1 changed to 1.1.0.
Severities and thresholds are provisional choices of this project, not an
industry standard.

**"Kind" says what a problem means for a later score.** It is set in the configuration; whether a kind may be scored is
fixed in the code. No kind is a number of points.

| Kind | Meaning | For a later score |
|---|---|---|
| `demonstrated_failure` | text was lost, changed, mixed or not read; observed, outcome `fail` | eligible, once per root cause |
| `compatibility_warning` | a supported sign whose effect is not certain | only with its own validated policy |
| `portability_risk` | read correctly here, other software may not | only with its own validated policy |
| `practical_advice` | for people or about content | excluded |
| `descriptive` | a property, or a limit of this engine | excluded |
| `no_problem_seen`, `unknown`, `not_applicable`, `not_evaluated` | no problem was reported | excluded; not a success either |


## File

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| FILE-001 | **File type is supported and matches the content.** Extension, file signature and, for DOCX, the main parts of the package. | PDF, DOCX | fail (critical) | demonstrated failure | `file_type` | Only PDF and DOCX are read. Other types may be fine for other systems. |
| FILE-002 | **File is intact.** The file has content and can be opened by the document reader. | PDF, DOCX | fail (critical) | demonstrated failure | `file_damaged` | – |
| FILE-003 | **File opens without a password.** PDF passwords and encrypted Word packages. | PDF, DOCX | fail (critical) | demonstrated failure | `password_protected` | – |
| FILE-004 | **File is within the processing limits.** Pages, package size, nesting and processing time. | PDF, DOCX | fail (critical) | descriptive | `engine_limit` | These are limits of this engine. They say nothing about other systems. |
| FILE-005 | **Text may be copied.** The permission flags of an encrypted PDF that opens without a password. | PDF | warning (medium) | portability risk | `copy_restricted` | Whether other software respects the restriction is not known. |
| FILE-006 | **No active or linked content.** Macros, ActiveX controls and links to external files. | DOCX | warning (low) | portability risk | `active_content` | Nothing is run or loaded, so its effect is not known. |
| FILE-007 | **Every page was processed.** Pages on which the document reader failed. | PDF | fail (high) | demonstrated failure | `page_failed` | – |

## Text

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| TEXT-001 | **Document has machine-readable text.** Whether the document as a whole yields text. | PDF, DOCX | fail (critical) | demonstrated failure | `no_text` | Uses the parser's minimum of characters for the whole document. |
| TEXT-002 | **No page is a picture of text.** Pages without text whose picture shows lines of text. Other pictures stay unknown. | PDF | fail (high) | demonstrated failure | `scanned_pages` | Rows of marks are counted, nothing is recognised. Handwriting, sideways pages and scans with very few lines stay unknown. |
| TEXT-003 | **Text is not stored as drawings.** Pages without text whose drawn shapes stand in rows like lines of text. | PDF | warning (high) | compatibility warning | `text_as_outlines` | Rows of shapes are counted, nothing is recognised. |

## OCR

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| OCR-001 | **Text does not depend on OCR.** The state of text recognition for pages that need it. | PDF | warning (medium) | compatibility warning | `scanned_pages` | The accuracy of OCR text was never measured in this project. |

## Layout

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| LYT-001 | **Columns were separated.** The number of columns. Several columns are not a problem in themselves. | PDF, DOCX | none | descriptive | – | Descriptive: the order inside the columns is judged by ORD-001 and ORD-003. |
| LYT-002 | **Text lies inside the page.** Lines that cross the page edge. | PDF | warning (medium) | compatibility warning | `page_edge` | Text hidden by a clipping path inside the page is not detected. |
| LYT-003 | **Text does not overlap.** Letters of different texts that cover each other. Normal typography is not counted: kerning, accents, bold text drawn twice, raised numbers, slanted or very large background text and the invisible layer of a scan. | PDF | warning (medium) | compatibility warning | `overlapping_text` | Letter outlines are compared as boxes. Whether the text is garbled depends on the software, and text under a later shape or picture is not seen. |

## Reading order

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| ORD-001 | **Reading order is clear.** Long passages read alternately from both sides, and regions without a clear gutter. | PDF | warning (medium), fail (high) | compatibility warning, demonstrated failure | `column_order` | Without a reference text the order is checked for consistency, not measured. |
| ORD-002 | **File stores the text in reading order.** The sequence in the file against the sequence on the page. | PDF | warning (medium) | portability risk | `stored_order` | Compared with the order that this engine derived, which is not a reference. |
| ORD-003 | **Lines of different columns are separate.** Extracted lines whose two halves are stored far apart in the file. | PDF | warning (medium), fail (high) | compatibility warning, demonstrated failure | `column_order` | Not detected when the file itself stores both columns line by line. |

## Tables

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| TAB-001 | **Table text is readable.** Whether the text of every cell is part of the extracted text. | PDF, DOCX | fail (high) | demonstrated failure | `table_text` | PDF: only tables with ruling lines are recognised as tables. |
| TAB-002 | **No tables inside tables.** Tables within table cells that hold text. | DOCX | warning (low) | portability risk | `nested_tables` | – |

## Header footer

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| HDR-001 | **Contact details are in the main body.** E-mail addresses and phone numbers that appear only in headers or footers. | PDF, DOCX | warning (medium) | portability risk | `content_in_header` | PDF: a header is only recognised when it repeats on several pages. |
| HDR-002 | **Headers and footers hold no CV content.** Section headings or longer text in headers and footers. | DOCX | warning (medium) | portability risk | `content_in_header` | – |

## Graphics

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| GRA-001 | **No large picture that may hold text.** Pictures that are large enough to replace text. Photos and logos are below the limit. | PDF, DOCX | none | descriptive | – | Text in small pictures, such as logos, is not read either. |
| GRA-002 | **Important text is outside text boxes.** Section headings, contact details or much of the text inside text boxes. | DOCX | warning (low) | portability risk | `text_boxes` | The position of a text box on the page is not known. |
| GRA-003 | **Diagrams hold no unread text.** Text stored in SmartArt, charts or WordArt, which the document reader does not return. | DOCX | fail (medium) | demonstrated failure | `text_in_graphics` | Whether the same information also stands in the text is not checked. |
| GRA-004 | **No embedded objects.** Embedded files and imported parts. They are never opened. | DOCX | none | descriptive | – | – |

## Typography

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| TYP-001 | **Every letter has a character code.** Replacement and private-use characters in place of letters. Icons are ignored. | PDF, DOCX | fail (high) | demonstrated failure | `unmapped_text` | A wrong but valid character cannot be recognised. |
| TYP-002 | **Characters were decoded correctly.** Sequences that are typical for text stored in the wrong encoding. | PDF, DOCX | fail (medium) | demonstrated failure | `wrong_encoding` | – |
| TYP-003 | **Words are not spaced out.** Words that are read as single letters, such as "S K I L L S". | PDF, DOCX | fail (medium) | demonstrated failure | `letter_spacing` | – |
| TYP-004 | **Words are separated.** Several very long letter sequences that are no address or link. | PDF, DOCX | fail (high) | demonstrated failure | `missing_spaces` | Latin script only. Some languages have very long words. |
| TYP-005 | **No joined or invisible characters in words.** Ligature characters, zero-width characters and optional hyphens inside words. | PDF, DOCX | warning (low) | portability risk | `special_characters` | This engine replaces them; other software may not. |
| TYP-006 | **Words are not broken into pieces.** A high share of single letters outside spaced-out words. | PDF, DOCX | fail (high) | demonstrated failure | `broken_words` | Pieces of two or more letters are not recognised. |

## Hidden text

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| HID-001 | **No invisible text.** Text that is marked invisible or has the colour of its background. The invisible text layer of a scanned page is normal and passes. | PDF, DOCX | warning (medium) | portability risk | `hidden_text` | Solid fills only. Text over pictures, inside shapes or nested forms is not judged. |
| HID-002 | **No text outside the page.** Text that lies completely outside the visible page. | PDF | warning (medium) | portability risk | `hidden_text` | – |
| HID-003 | **No extremely small text.** Text below the configured size. | PDF, DOCX | warning (low) | portability risk | `hidden_text` | DOCX: run and style settings, without inheritance between styles. |
| HID-004 | **Text stands out from its background.** Very pale text. This concerns people, printing and OCR, not text extraction. | PDF, DOCX | warning (low) | practical advice | `low_contrast` | Solid fills only. Text over pictures, inside shapes or nested forms is not judged. |

## Integrity

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| INT-001 | **Text is stored once.** A second copy of the text at the same place. | PDF | warning (medium), fail (high) | portability risk, demonstrated failure | `duplicate_text` | – |
| INT-002 | **No repeated passages.** Long passages that occur more than once, for example a copied page. | PDF, DOCX | warning (low) | practical advice | `repeated_content` | Only exact repeats. Repeated headers and footers are normal and ignored. |
| INT-003 | **Notes hold no unread text.** Footnotes and endnotes, which the document reader does not return. | DOCX | fail (medium) | demonstrated failure | `text_in_notes` | – |

## Structure

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| STR-001 | **Section headings are recognised.** At least one common heading. Which sections a CV has is not judged. | PDF, DOCX | warning (medium) | compatibility warning | `section_headings` | Compared with a list of common English headings. |
| STR-002 | **Headings have common names.** Lines formatted like the recognised section headings that have no known meaning. | PDF, DOCX | warning (low) | compatibility warning | `section_headings` | Headings are told from job titles by style or size, which can be wrong. |
| STR-003 | **Headings are followed by content.** Recognised headings with no text before the next heading. | PDF, DOCX | warning (medium) | compatibility warning | `section_headings` | – |
| STR-004 | **Language is supported.** Another language is not a defect. It only limits what this engine can say. | PDF, DOCX | none | descriptive | – | Judged by the share of common English words. |

## Contact

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| CON-001 | **Contact details are readable.** An e-mail address or a phone number. No other personal detail is expected. | PDF, DOCX | warning (informational), fail (medium) | practical advice, demonstrated failure | `contact_details` | A phone number is only looked for near the top and next to a label. |
| CON-002 | **Contact links are visible as text.** Addresses that exist only behind a word such as "LinkedIn". | PDF, DOCX | warning (low) | portability risk | `contact_links` | Only e-mail, phone, LinkedIn and GitHub links. No link is opened. |

## Dates

| Rule | Checks | Formats | Can give | Kind | Root cause | Known limits |
|---|---|---|---|---|---|---|
| DAT-001 | **Periods can be read.** Periods in a form that the date reader does not understand. Years alone are fine. | PDF, DOCX | warning (low) | compatibility warning | `date_format` | Looks for shortened years such as '19 - '21 in experience and education. |
| DAT-002 | **Dates have one meaning.** Numeric dates such as 03/04/2023. They are not wrong, only unclear. | PDF, DOCX | warning (low) | practical advice | `date_format` | – |
| DAT-003 | **Periods run forward.** Periods whose end was read as earlier than the start. Gaps are not judged. | PDF, DOCX | warning (low) | practical advice | `date_order` | – |
| DAT-004 | **Dates stand with their entries.** Several periods directly below each other while entries have none. | PDF, DOCX | fail (medium) | demonstrated failure | `detached_dates` | Needs several periods in a row. A single lost period is not reported. |

## Findings that share a root cause

A finding can name a more specific cause than the default in the table:

| Situation | Findings | Issue |
|---|---|---|
| Scanned document | TEXT-001, TEXT-002 | `scanned_pages`; rules about text become `unknown` with `blocked_by: scanned_pages` |
| Photo, chart or unclear scan without text | none; TEXT-002 is `unknown` | no issue; `analysis_status` is `incomplete` |
| Letters converted to shapes | TEXT-001, TEXT-003 | `text_as_outlines` |
| Columns read across | ORD-001, ORD-003, and STR-003 or DAT-004 if they follow from it | `column_order` |
| Text drawn twice | INT-001, LYT-003 when the overlapping words are equal | `duplicate_text` |
| One problem causes another on the same page | for example headings lost in letter-by-letter text | two issues; the second names the first in `possible_consequence_of` and is not eligible |
| White, tiny or off-page text | HID-001, HID-002, HID-003 | `hidden_text` |

## Changing or adding a rule

1. Write a function in `rules/` with the `@rule` decorator. It gets a `Context` and returns a
   `Finding`. The docstring is the description in this document.
2. Add its policy to the YAML file. Loading fails when a rule, a severity or a recommendation is
   missing, so code and configuration cannot drift apart.
   The policy also names the `kind` of every problem.
3. Add a document with the problem and a clean counterpart to `tests/compatibility/cases.py`.
4. After a release, values change only in a new file such as `v1.2.0.yaml`.

A rule must not contain points or weights, must not read the candidate's qualifications, and must
return `unknown` when the evidence does not decide.
