# 2026-12-30: date lines of the Pennsylvania SNAP handbook

One scope, `us-pa/manual/2026-07-21-pa-snap-handbook-r2026-12-30-page-dates`. A release takes it in
place of `us-pa/manual/2026-07-21-pa-snap-handbook`, never beside it.

| Rows | With a date line | With a start day | Cited by signed modules, unchanged |
|---|---|---|---|
| 1,055 | 643 | 33 | 80 |

## Why

A handbook page ends with a line such as "Updated March 11, 2026, replacing March 1, 2012". The
locked scope has that line only in the body of the page's last row. So the other rows of the page
don't show it, and no row had a start day that the encoder reads.

## What changes

Each row of a page with a date line gets the word and the line as printed (`page_date_word`,
`page_date_text`) and a note (`page_date_check_note`). Bodies, headings, citation paths,
`expression_date`, `source_as_of` and all other metadata don't change.

33 rows also get `manual_revision_date`, the day of the revision. **It is not an effective day.**
The handbook doesn't say what "Updated" means. Pavel Makarchuk approved this basis on December 30,
2026: a line that names the older day it replaces can give a start, after a reader has checked the
whole page and the State's later letters.

No start day comes from:

- "Reissued", "Reviewed", "Issued" and "Reserved", or a line without a replaced day;
- a row that prints an amount;
- a row that nobody has read against the later letters. That is most rows; their note says so.

## What was read

34 rows that wait for an encode were read. Their 33 pages were read whole on December 30, 2026. 31 of
them equal the State's live pages in letters and digits. Pages 503-1 and 504-1 differ only in the
list of letters at the top, where a letter has a newer day. The State lists 319 dated letters
(operations memoranda and policy clarifications) for the handbook. 18 of them were opened, chosen by
title: a letter with a title about another subject was not read. Two readers judged each row on its
own; where they differed, the stricter result stands unless the handbook itself settled it.

33 rows got a start day. 535-3 block 1 (employment and training) got none: OPS-24-12-02 and later
letters add duties that it doesn't have.

Read two of the 33 with care in an encode:

- 504-7 block 1: "verification" is proof of eligibility, not proof of a deduction. Missing proof of
  shelter or utility costs removes the deduction and doesn't deny the application (560-1 block 1,
  OPS-26-02-01).
- 504-4 block 6: "categorically eligible" isn't "eligible for SNAP". Noncitizens can still be excluded
  (512-1, 512-2, OPS-25-10-05).

Later letters do change four other rows. None has a start day. 560-8 blocks 6 and 11 and 571-5
block 3 ask for proof of shelter or utility costs only when they are questionable. Since OPS-26-02-01
(February 9, 2026) proof is required at each application and each reported change. 571-4 block 4
sends a second notice for missing proof, also when only shelter proof is missing.

Four rows with a start day are incomplete, though no later letter changed them. OPS-25-06-01 (June 9,
2025) added the National Accuracy Clearinghouse check for SNAP in another state. Their pages are newer
and don't mention it: 504-3 block 1, 506-5 block 1, 506-8 block 1 and 510-2 block 3.

`pdftotext` prints struck words beside new ones. In OPS-18-03-04 it reads "may not be referred" where
the letter strikes the "not". Read these letters as pictures.

## Checks

- The script refuses a start day for a row that a signed module cites, for a row with an amount, for
  days out of order and for days after the capture of July 21, 2026.
- `tests/test_us_pa_snap_page_dates.py` compares every row with its predecessor and rebuilds the scope.

## Limits

- The text is that of July 21, 2026. On December 30, 18 pages of the live handbook differed from it.
  Of the pages with a start day, only 503-1 and 504-1 are among them, for the reason above.
- The State changes pages without a new line and changes rules by letter. A new letter can end a row
  at any time, so compare the letter lists again before an encode.
- The letters were only read. They are not part of the corpus.
