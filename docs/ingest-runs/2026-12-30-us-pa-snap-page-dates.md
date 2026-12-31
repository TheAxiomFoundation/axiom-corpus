# 2026-12-30: date lines of the Pennsylvania SNAP handbook

One scope, `us-pa/manual/2026-07-21-pa-snap-handbook-r2026-12-30-page-dates`. A release takes it in
place of `us-pa/manual/2026-07-21-pa-snap-handbook`, never beside it.

| Rows | With a date line | With a start day | Cited by signed modules, unchanged |
|---|---|---|---|
| 1,055 | 643 | 26 | 80 |

## Why

A handbook page ends with a line such as "Updated March 11, 2026, replacing March 1, 2012". The
locked scope has that line only in the body of the page's last row. So the other rows of the page
don't show it, and no row had the day in a form that the encoder accepts as a start.

## What changes

Each row of a page with a date line gets the word and the line as printed (`page_date_word`,
`page_date_text`) and a note (`page_date_check_note`). Bodies, headings, citation paths,
`expression_date`, `source_as_of` and all other metadata don't change.

26 rows also get `manual_revision_date`, the day of the revision. **It is not an effective day.**
The handbook doesn't say what "Updated" means. Pavel Makarchuk approved this basis on December 30,
2026: a line that names the older day it replaces can give a start, after a reader has checked the
whole page and the State's later letters.

No start day comes from:

- "Reissued", "Reviewed", "Issued" and "Reserved", or a line without a replaced day;
- a row that prints an amount;
- a row that doesn't print the line itself: the encoder wants the day in the row or a citation of the
  row that prints it, and this scope writes no such citation;
- a row that a reader held (`HELD` in the script); its note gives the reason;
- a row that nobody has read against the later letters. That is most rows; their note says so.

## What was read

34 rows that wait for an encode were read. Their 33 pages were read whole on December 30, 2026. 31 of
them equal the State's live pages in letters and digits. Pages 503-1 and 504-1 differ only in the
list of letters at the top, where a letter has a newer day. The State lists 319 dated letters
(operations memoranda and policy clarifications) for the handbook. 32 of them were opened, chosen by
title: a letter with a title about another subject was not read. Two readers judged each row on its
own; where they differed, the stricter result stands unless the handbook itself settled it.

26 rows got a start day. Eight got none:

- 535-3 block 1 (employment and training): OPS-24-12-02 adds duties that it doesn't have.
- 504-4 block 6 (joint application, categorical eligibility): OPS-26-03-01 (March 3, 2026) is newer than
  the page and wasn't read. The row also doesn't name Family Works. 512-2 block 2 and 540-1 block 1
  treat a household whose members all receive it as categorically eligible.
- 504-3 block 1, 506-5 block 1, 506-8 block 1 and 510-2 blocks 3 and 5: OPS-25-06-01 (June 9, 2025) added
  the National Accuracy Clearinghouse check for SNAP in another state. A pending match stops
  expedited SNAP. The pages are newer and don't mention it.
- 523-1 block 1 (residence): PFS-19836-511 gives a person in the Address Confidentiality Program a
  substitute address as the legal residence. The letter prints no day; the State's list says April 3,
  2020. It doesn't say which county office serves such a person.

Three of the 26 need care in an encode, and their notes say so:

- 504-6 block 4 and 504-7 block 1: "needed proof" and "verification" are proof of eligibility, not proof
  of a deduction. Missing proof of shelter or utility costs removes the deduction and doesn't deny the
  application (560-1 block 1, OPS-26-02-01).
- 575-2 block 5: it doesn't say who meets the work requirement or who is exempt. Later letters do.

Later letters also change rows outside the 34. At least these 17 are held, without a start day:

- 523-5 block 2, 560-8 blocks 6 and 11, 571-3 blocks 1 and 3, 571-5 block 3 and 578-3 blocks 3, 5 and
  7 tie proof of shelter or utility costs to doubt. OPS-26-02-01 (February 9, 2026) requires proof at
  application, at a reported change of address and, in a semi-annual report, at a reported change.
  PFS-22591-560 (September 10, 2026) requires it at any reported change.
- 571-4 block 4 and 571-6 block 3 don't say that missing proof of these costs only removes the deduction.
- 514-2 block 1 lets only students of some community colleges go to SNAP KEYS. OPS-18-03-04 (revised
  December 7, 2026) strikes that limit.
- 560-8 blocks 8 and 12 give the heating allowance to any household with LIHEAP. From October 27,
  2025, OPS-25-10-01 limits that to a household with an elderly or disabled member. Blocks 9 and 10
  have the same fault. Signed modules cite them, so their rows don't change here.
- 550-5 block 7 excludes payments to others. OPS-25-10-01 counts energy help from a third party as
  income of a household without an elderly or disabled member.
- 575-2 block 3 uses a geographic waiver of the work rules. OPS-26-09-02 says that the State has none.
- 506-3 block 1 prints "Updated March 12, 2016" beside a rule that began in 2025. The year is probably
  a typing error of the State.

Nobody has searched the whole handbook for such rows. Some letters with a weaker title were not read:
OPS-24-07-06, PFS-22222-578 and PFS-20291-571 for 523-1 block 1, and OPS-26-03-01 for 504-4 block 6.

Letters older than a page's day were not searched for all rows. OPS-25-06-01 shows that a page revised
in 2026 can still lack a rule of an older letter. By title, these unread letters are among those that
come before the day of a page with a start: OPS-25-10-02, OPS-25-10-03, PFS-22328-535, PFS-22329-535 and
PFS-22450-575 (575-2 block 5), PFS-22319-504 (chapter 504), PFS-22218-506 (575-4 block 1), OPS-23-06-01
(514-2 block 3) and OPS-24-09-03 (572-2 block 1). Read PFS-22329-535 before an encode of 575-2 block 5.

`pdftotext` prints struck words beside new ones. In OPS-18-03-04 it reads "may not be referred" where
the letter strikes the "not". Read these letters as pictures.

## Checks

- The script refuses a start day for a row that a signed module cites, for a row with an amount, for
  days out of order, for days after the capture of July 21, 2026 and for a row without the line.
- `tests/test_us_pa_snap_page_dates.py` compares every row with its predecessor and rebuilds the scope.

## Limits

- The text is that of July 21, 2026. On December 30, 18 pages of the live handbook differed from it.
  Of the pages with a start day, only 503-1 and 504-1 are among them, for the reason above.
- Pages 505-6 and 511-3 point to the group living rules (chapter 511). The live page 511-7 has a new
  text of September 30, 2026 in blocks 2 and 9; compare it before an encode of either.
- The State changes pages without a new line and changes rules by letter. A new letter can end a row
  at any time, so compare the letter lists again before an encode.
- The letters were only read. They are not part of the corpus.
