# The printed revision day of each page of Iowa's SNAP manual

Date: 2026-12-28.

## Why

Iowa's Employees' Manual prints a revision date in the head of every page, for example "Revised September 27, 2024".
The rows had the newest of these days per chapter file. On 139 of 431 pages that is a later day than the
page prints, by up to 504 days, and an encoder accepts it as the start of the rule.

## Source

Nothing was downloaded. The days come from the rows of the locked scope. A test compares each of them with
the page of the stored PDF.

## Scope

Made by `scripts/repro/us_ia_snap_manual_page_dates.py`:
`us-ia/manual/2026-07-17-ia-snap-manual-r2026-12-28-page-dates`, 443 rows. Texts, ids by path and source files
are those of the predecessor.

| Rows | Count | What changes |
| --- | ---: | --- |
| Pages with a "Revised" day | 419 | `expression_date` and `metadata.manual_revision_date` are the page's day (another day than before on 139), kind `section-revision` |
| Pages with a landed rulespec-us module | 10 | nothing; they had their own day already, and new metadata would refuse the module's signature |
| Pages without the word "Revised" | 2 | they keep the day of their chapter, kind `document-newest-revision` |
| Chapters (no text) | 12 | nothing |

`metadata.section_date_text` holds the printed words and `metadata.section_date_citation_path` the row
that prints them.

The two pages without the word:

- 7-B, PDF page 36 prints "September 27, 2024" in the place of the revision line.
- 7-J, PDF page 17 prints "June , 2021" there.

They get no start from this change. An encoder that doesn't read `expression_date_kind` still accepts the
day of the chapter on them, so a run has to hold them. On the first page that day (2026-01-30) contradicts the
printed one, which most likely is its revision day: pages 34 and 35 have the same. Without the label it isn't
taken as one.

## Limits

- The day is the last revision of the whole page. The manual doesn't say which rule changed, and a rule can
  be older than its page.
- `printed_date_successor.write_successor` has a new argument, `replaces`: the fields that the rows of the
  predecessor have already. Without it, a dated row is still refused.

## What a release has to do

A release takes this scope in place of its predecessor, never both.
