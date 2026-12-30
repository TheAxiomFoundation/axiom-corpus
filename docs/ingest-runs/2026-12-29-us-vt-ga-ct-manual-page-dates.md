# The printed page dates of the Vermont, Georgia and Connecticut SNAP manuals

Date: 2026-12-29.

## Why

A page of these manuals prints one date for all of it, in a row of its own or in its head. The rules stand in the
other rows, so an encoder that reads one rule had no start date for it. Vermont's rows had the newest day of the
manual's change list, Georgia's the day of the capture and Connecticut's the day of the web server.

## Source

No file was downloaded or stored. The dates come from the rows of the locked scopes. Georgia's public pages were read on
December 29, 2026, to compare their text with the rows.

## Scopes

Made by `scripts/repro/us_vt_ga_ct_manual_page_dates.py`. Texts, paths and source files are those of the
predecessors.

| Scope | Rows | Rows with a new date |
| --- | ---: | ---: |
| `us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates-r2026-12-29-page-dates` | 911 | 668 |
| `us-ga/manual/2026-05-27-ga-snap-manual-r2026-07-15-self-contained-r2026-12-29-page-dates` | 1,214 | 405 |
| `us-ct/manual/2026-07-17-ct-snap-manual-r2026-12-29-page-dates` | 1,275 | 506 |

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
contents (`metadata.toc_parent`). A row with the day of another file names that file in `metadata.section_date_inherited_from` (414 rows), and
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

## Texts that ended

A start day on a row says that its text holds from that day on. A row can't state its end, so a row whose text ended gets
no day, and keeps what its predecessor has (`ENDED`, 73 rows):

- **Vermont, 5 rows.** Sections 1300.4.4, 1300.4.4.3, 1300.7 and 1500.10 (`13003squvttimelimbene` blocks 10, 9 and 16,
  `1500-resources` block 65) changed on October 1, 2026, says the author of the scope
  that brings their new text, `us-vt/manual/2026-12-27-3squaresvt-1300-1500` (not in the repository yet). Section 1500.2 changed too; its row has no
  day because of its table. `1700-deductions` block 49 has the utility allowances of October 1, 2025; those of October 1, 2026, are on the
  stored page `3100-tables--edition-2026-10`.
- **Georgia, 61 rows of 11 pages.** The State's pages now have another text there and print "Effective Date: June 2026", page
  3025 "June 15, 2026". The capture is of May 27, 2026. In 61 more rows the text differs too, but they have no new
  day for another reason. Three rows (3215 block 4, 3225 block 5, 3230 block 4) lack only the labels "Step 1", "Step 2" of
  the page, so they have their day.
- **Connecticut, 7 rows.** Four state the resource limit of $4,500, which is $4,750 since October 1, 2026:
  `mandatoryreportingrequirements` block 1, `periodicreportformprf` block 2, `elderlysimplifiedapplicationproj` block 9
  and an example in `assets2` block 7. Three are the rest of the page
  `replacementofstolensnapbenefits` (blocks 4 to 6), a pilot that the page itself ends on December 20, 2024.

Vermont's site (robots.txt) and Connecticut's (it refuses the request) don't allow a scripted read, so their pages weren't
compared. More of their texts can have ended since July 2026.

## Rows without a new date

| Reason | Vermont | Georgia | Connecticut |
| --- | ---: | ---: | ---: |
| The row of a page, without a text | 32 | 100 | 279 |
| A landed rulespec-us module cites the row, or the row of its page | 77 | 55 | 54 |
| An encoded module that waits for its signature cites the row (`ENCODED`) | 6 | 0 | 0 |
| The text of the row ended (`ENDED`) | 5 | 61 | 7 |
| The row repeats a table of another day | 10 | 0 | 0 |
| The page prints a month, and an amount | 0 | 271 | 0 |
| The row prints an effective day of its own | 2 | 11 | 1 |
| A reader found another start, period or old amount in it (`OTHER_START`) | 6 | 5 | 10 |
| The page is in `NO_DATE` | 105 | 306 | 30 |
| No day printed at or above the page, or only at one in `NO_DATE` | 0 | 0 | 388 |

- Landed modules cite the page rows of Georgia's 3612 to 3618, so all rows of these seven pages stay as they are.
- The six rows of `ENCODED` are `800citnoncit` block 9, `900-students` block 12, `1000-ssn` block 4,
  `13003squvttimelimbene` blocks 8 and 11 and `2800-intentional-program-violation` block 13. Their pages print a day
  that holds for them too; a later scope can add it after the modules landed.
- Georgia's 20 pages with an amount wait for a decision with evidence: most amounts are federal and start on a day
  that federal law gives, not on the first day of the month after the printed one.
- `NO_DATE` names Vermont's change list, chapter 2100 (67 of its rows had a date, two lose it) and page 3100;
  Georgia's income limits, which print "Effective Date: October 2025" over a table "Effective October 1, 2025", and
  four federal tables; Connecticut's "Desk Aids" and "Tables", which print a date per table; and its "Glossary".
- The glossary prints October 1, 2024, for all its letters, but C, I, Q, S and U have terms of the federal law of
  July 4, 2025: the groups of non-citizens who can be eligible, the Indians whom the time limit spares, and the energy
  payment for elderly or disabled members. So the day doesn't follow each change, and none of its 26 letters gets it.
- Many items of Connecticut print "Effective Date" without a day. The files under them stay without one.

## Limits

- The day is the start of the latest change of a page or item. The manuals don't say which rule changed, so a rule can
  be older than its day.
- `OTHER_START` comes from a search for start words near a date, and from two rounds of review. A row can state
  another start in words that none of them found. `shelterexpenses` block 10 of Connecticut is there because
  it states a condition of the federal law of July 4, 2025 (a member who is elderly or disabled) under a day of 2019.
  The glossary and this row show that Connecticut doesn't always change its "Last Update" with the text.
- A manual can lag behind the law. Vermont's and Connecticut's texts on ABLE accounts say that the disability began
  before age 26; the federal limit is 46 since January 1, 2026. Their days are those of the manual's own text.
- Vermont's `1700-deductions` blocks 12 and 24 print 58.5 cents a mile. The manual still printed it in its edition of
  October 2025, whose day the rows have; when that rate started isn't known.
- Georgia's scope holds the source file of page 3000 only, so the other pages can't be compared with a stored file. A
  test compares Vermont's and Connecticut's lines with theirs.
- The search for repeated tables skips single amounts and tables of other pages than Vermont's 3100.
- The texts are those of the captures of May and July 2026. Only Georgia's were compared with later pages.

## What a release has to do

A release takes each scope in place of its predecessor, never both. Vermont's comes after
`2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates`.
