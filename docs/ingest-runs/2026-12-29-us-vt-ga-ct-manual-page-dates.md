# The printed page dates of the Vermont, Georgia and Connecticut SNAP manuals

Date: 2026-12-29.

## Why

A page of these manuals prints one date for all of it, in a row of its own or in its head. The rules stand in the
other rows, so an encoder that reads one rule had no start date for it. Vermont's rows had the newest day of the
manual's change list, Georgia's the day of the capture and Connecticut's the day of the web server.

## Source

Nothing was downloaded. The dates come from the rows of the locked scopes.

## Scopes

Made by `scripts/repro/us_vt_ga_ct_manual_page_dates.py`. Texts, paths and source files are those of the
predecessors.

| Scope | Rows | Rows with a new date |
| --- | ---: | ---: |
| `us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates-r2026-12-29-page-dates` | 911 | 697 |
| `us-ga/manual/2026-05-27-ga-snap-manual-r2026-07-15-self-contained-r2026-12-29-page-dates` | 1,214 | 733 |
| `us-ct/manual/2026-07-17-ct-snap-manual-r2026-12-29-page-dates` | 1,275 | 551 |

A dated row has the day in `expression_date` and in `metadata.manual_effective_date`, with the kind
`section-effective`. `metadata.section_date_text` holds the printed line and `metadata.section_date_citation_path`
the row that prints it.

## What the manuals print

**Vermont.** A page ends with a "Last Update" row, for example "Effective Date: 07/08/2025". Chapters 1700 and 2400
print "Date: 10/01/2025" and "Release Date: 12/15/2025". That is the day of an edition, so it goes to
`metadata.manual_revision_date`, kind `section-revision`.

**Georgia.** The head of a page prints "Effective Date: July 2024". Two pages print a full day. A month becomes the
first day of the next month, here 2024-08-01, and `manual_effective_date_month_only` and `expression_date_month_only`
hold the printed month, 2024-07.

**Connecticut.** The manual has items, sections and sub-sections, one file each. Its page "Navigation" says: "Last
Update contains the most recent Source # and Effective Date of the update to the Item." So the day of an item goes to
the files under it too, down to a file with a "Last Update" of its own. The tree is the one of the site's table of
contents (`metadata.toc_parent`). On a row that has the day of another file, `section_date_citation_path` names that
file. No text of a dated row names a year after its day.

## A table with another day than its page

Boxes in Vermont's pages repeat tables of the page "3100 Tables", which prints a date for each table. Seven rows
repeat a table of October 1, 2025 on a page or in a section with an older day. They get the day of the table:

- `500householdcomp` blocks 6 and 18, `1800-determining-income-and-deductions` blocks 30 and 31, and
  `2000-self-employment` block 9;
- `2100-special-household-situations` blocks 11 and 13. **The predecessor has 2025-07-08 on these two, which is wrong
  for their amounts.** Until a release takes this scope, hold them.

The build finds only tables with seven or more amounts, whole and in the same order. Of the smaller tables, no
dated row has a known federal amount of the fiscal years 2024 to 2026 under a day before its year.

## Rows without a new date

| Reason | Vermont | Georgia | Connecticut |
| --- | ---: | ---: | ---: |
| The row of a page, without a text | 32 | 100 | 279 |
| A landed rulespec-us module cites the row, or the row of its page | 77 | 55 | 54 |
| The row prints an effective day of its own | 2 | 19 | 1 |
| The row prints a day in the month of its page | 0 | 1 | 0 |
| The page is in `NO_DATE` | 103 | 306 | 28 |
| No day printed at or above the page | 0 | 0 | 362 |

- Landed modules cite the page rows of Georgia's 3612 to 3618, so all rows of these seven pages stay as they are.
- `NO_DATE` names Vermont's change list, chapter 2100 (dated already, but for the two rows above) and page 3100;
  Georgia's income limits, which print "Effective Date: October 2025" over a table "Effective October 1, 2025", and
  four federal tables; and Connecticut's "Desk Aids" and "Tables", which print a date per table.
- Many items of Connecticut print "Effective Date" without a day. The files under them stay without one.

## Limits

- The day is the start of the latest change of a page or item. The manuals don't say which rule changed, so a rule can
  be older than its day.
- A month as the first day of the next one is late on purpose. An amount that started on October 1, 2024 has
  2024-11-01 here where its page prints "October 2024". Georgia's 3210, 3400, 3405, 3715, 3720 and 3810 print amounts
  under such a date: read them before you sign a start.
- Georgia's scope holds the source file of page 3000 only, so the other pages can't be compared with a stored file. A
  test compares Vermont's and Connecticut's lines with theirs.
- The texts are those of the captures of May and July 2026. No later page was compared.

## What a release has to do

A release takes each scope in place of its predecessor, never both. Vermont's comes after
`2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates`.
