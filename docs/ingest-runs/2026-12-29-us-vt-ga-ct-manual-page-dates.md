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
| `us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates-r2026-12-29-page-dates` | 911 | 673 |
| `us-ga/manual/2026-05-27-ga-snap-manual-r2026-07-15-self-contained-r2026-12-29-page-dates` | 1,214 | 466 |
| `us-ct/manual/2026-07-17-ct-snap-manual-r2026-12-29-page-dates` | 1,275 | 542 |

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
contents (`metadata.toc_parent`). A row with the day of another file names that file in `metadata.section_date_inherited_from` (443 rows), and
has the words of "Navigation" in `metadata.section_date_basis`, so these rows can be found and taken out.

## A table with another day than its page

Pop-up boxes in Vermont's pages repeat tables of the page "3100 Tables", which prints a date for each table. A row can
have one day only: the page's is wrong for the amounts, the table's for the rule. So the twelve rows whose table has
another day than their page or section get none:

- `500householdcomp` blocks 6 and 18, `1500-resources` block 3, `1800-determining-income-and-deductions` blocks 30
  and 31, `2000-self-employment` block 9, `2200-simplified-reporting` block 4, `2300-change-processing` block 19 and
  `2500-benefits` blocks 12 and 13;
- `2100-special-household-situations` blocks 11 and 13 lose the day that the predecessor gave them, 2025-07-08.
  **It is wrong for their amounts, which started on 2025-10-01.** Until a release takes this scope, hold them.

Two readers judged seven of these rows separately. Both would take the table out of the text of the row, give the rule
the day of its page, and leave the amounts to the row of page 3100, with its own date. That changes texts, so it needs
a scope of its own. Two things to settle there: `500householdcomp` block 18 states a different amount in its text than
in its table, and the box in `2000-self-employment` block 9 has rules in it too.

## Rows without a new date

| Reason | Vermont | Georgia | Connecticut |
| --- | ---: | ---: | ---: |
| The row of a page, without a text | 32 | 100 | 279 |
| A landed rulespec-us module cites the row, or the row of its page | 77 | 55 | 54 |
| An encoded module that waits for its signature cites the row (`ENCODED`) | 6 | 0 | 0 |
| The row repeats a table of another day | 10 | 0 | 0 |
| The page prints a month, and an amount | 0 | 271 | 0 |
| The row prints an effective day of its own | 2 | 11 | 1 |
| A reader found another start, period or old amount in it (`OTHER_START`) | 6 | 5 | 9 |
| The page is in `NO_DATE` | 105 | 306 | 28 |
| No day printed at or above the page | 0 | 0 | 362 |

- Landed modules cite the page rows of Georgia's 3612 to 3618, so all rows of these seven pages stay as they are.
- The six rows of `ENCODED` are `800citnoncit` block 9, `900-students` block 12, `1000-ssn` block 4,
  `13003squvttimelimbene` blocks 8 and 11 and `2800-intentional-program-violation` block 13. Their pages print a day
  that holds for them too; a later scope can add it after the modules landed.
- Georgia's 20 pages with an amount wait for a decision with evidence: most amounts are federal and start on a day
  that federal law gives, not on the first day of the month after the printed one.
- `NO_DATE` names Vermont's change list, chapter 2100 (67 of its rows had a date, two lose it) and page 3100;
  Georgia's income limits, which print "Effective Date: October 2025" over a table "Effective October 1, 2025", and
  four federal tables; and Connecticut's "Desk Aids" and "Tables", which print a date per table.
- Many items of Connecticut print "Effective Date" without a day. The files under them stay without one.

## Limits

- The day is the start of the latest change of a page or item. The manuals don't say which rule changed, so a rule can
  be older than its day.
- `OTHER_START` comes from a search for start words near a date, and from two rounds of review. A row can state
  another start in words that none of them found.
- Georgia's scope holds the source file of page 3000 only, so the other pages can't be compared with a stored file. A
  test compares Vermont's and Connecticut's lines with theirs.
- The search for repeated tables skips single amounts and tables of other pages than Vermont's 3100.
- The texts are those of the captures of May and July 2026. No later page was compared.

## What a release has to do

A release takes each scope in place of its predecessor, never both. Vermont's comes after
`2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates`.
