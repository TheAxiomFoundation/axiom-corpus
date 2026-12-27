# 2026-12-25: when the student loan plans of Public Law 119-21 began

`us/statute/2026-12-25-pl-119-21-section-82001-student-loans` holds two subsections of section 82001 of
Public Law 119-21, in the act's own words, and the line that says when the act was approved. It has three
rows:

| Path | What it holds | What it changes | Commencement | Row that prints the day |
| --- | --- | --- | --- | --- |
| `us/statute/public-law/119-21-section-82001/d` | adds the Repayment Assistance Plan | `us/statute/20/1087e/q` | July 1, 2026 | itself |
| `us/statute/public-law/119-21-section-82001/f` | changes income-based repayment | eight parts of `us/statute/20/1098e` | July 4, 2025 | `us/statute/public-law/119-21-approval` |
| `us/statute/public-law/119-21-approval` | "Approved July 4, 2025." | nothing | none | none |

The eight parts are (a)(2), (a)(3), (b)(1), (b)(6), (b)(7)(B)(iv), (b)(8), (c) and (e).

## Why

`2026-12-23-student-loans-title-20` holds the current text of 20 U.S.C. 1087e and 1098e. It is the House's
text through December 12, 2026. Most subdivisions of the two provisions print no day on which they began.
A rule made from such a subdivision could only start on December 12, 2026, although the plan has existed
since July 1, 2026. These rows are the official text that gives the earlier day.

## What the two days mean

- **1087e(q), July 1, 2026.** Section 82001(d) has no effective date of its own, so subsection (q) is law
  since the act was approved on July 4, 2025. The plan that it creates begins on July 1, 2026. The day
  stands in the new text itself, in (q)(1): "beginning on July 1, 2026, the Secretary shall carry out an
  income-based repayment plan". A subdivision of (q) that prints another day, such as (q)(1)(F), still has
  to be read with its own words.
- **1098e, July 4, 2025.** Section 82001(f)(2) says that the changes "take effect on the date of enactment
  of this title". They apply to every borrower in repayment before, on or after that day. The section is
  older than the act, and the act says nothing about its other parts: (a)(1), (b)(2) to (5), (b)(7)(A), the
  other clauses of (b)(7)(B), (b)(9) and (d). They did not begin on July 4, 2025. So the row names the eight
  parts and not the section, and a rule made from one of the others gets no day from it.

Both days stand in the metadata as `commencement_date`. `commencement_citation_path` names the row that
prints the day. Nothing in the set says when another provision of title 20 began.

## The text

Nothing was downloaded. GPO's file of the law was stored before, for the Medicaid provisions of the same
act, in `2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure`.
The script checks its hash and copies it unchanged. `source_as_of` is August 14, 2025, the day on which GPO
made the file.

- A row leaves out its own number and heading. Every paragraph, subparagraph, clause and subclause has a
  line of its own.
- The marks where a page of the Statutes at Large begins, and the margin notes, are not part of the law.
  They stand in the metadata (`statutes_at_large`, `margin_notes`).
- The quotation marks of the new text stay, because the rows hold the act that amends. The amended law is in
  the title 20 set.

## The paths

`2026-10-06-w6-federal-public-laws` holds the whole act page by page, from the PDF. There the subsections run
over several pages, with the margin notes inside the text. Its row `us/statute/public-law/119-21` has no text
of its own: a reader puts the 331 pages below it together, and refuses that when rows of a second scope stand
below it too. So the paths of this set stand beside that row, as `119-21-section-82001/d` and not
`119-21/section-82001/d`, and the act can still be read whole.

A scope may not name a parent that it doesn't hold. So the rows name none, and their metadata keeps the act's
path as `detached_parent_citation_path`.

## Rebuild

```
python -m scripts.repro.us_statute_pl_119_21_section_82001
```

With `--out FOLDER` it writes elsewhere. `tests/test_us_statute_pl_119_21_section_82001.py` compares the text
of both subsections with the official file word for word, checks that the row that is named prints the day,
and builds the set again to the same bytes.
