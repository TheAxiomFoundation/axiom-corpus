# Days from the annual CFR editions for 20 sections of 7 CFR part 273

Built 2026-12-30. Takes the place of axiom-corpus#1249, which took its days from pages of eCFR's renderer.

## Why

The rows of 273.1, 273.11 to 273.18, 273.20, 273.21, 273.23 and 273.25 to 273.32 carry one date, the day of the capture
(2026-07-13). No rule encoded from a paragraph that prints no date could start before it.

## Source

govinfo's annual CFR editions, title 7, volume 4, 2016 to 2026, one XML file per section: 220 pages, read on 2026-12-30 with
`python -m scripts.read_cfr_annual_editions`. govinfo's robots.txt doesn't close these paths; its digest is in the file.
`sources/cfr-annual-editions/title-7-part-273.json` keeps each page's URL, size and digest and each row's first year, no text.

## Method

A row gets January 1 of the first edition since which every edition up to 2026 prints

- the row's words, letters and digits compared, and
- the text of each paragraph above the row, so that a changed lead-in starts the run again.

Each of these texts must start and end where the edition starts a paragraph or prints a label. Without that rule, words struck
from the end of a paragraph don't show: 273.11(f)(4) lost its last sentence between the editions of 2019 and 2020.

A text shorter than 60 letters, the row's or one above it, must also stand after the same letters as in the row's section. In 11
rows of 273.12, 273.14, 273.18 and 273.23 that gives a later year than the words alone would.

The source citation (`CITA`) and the editorial note (`EDNOTE`) are taken out first. The script would also take out a note on a
later effective day (`EFFDNOT`, `EFFDNOTP`), which prints words before they count; none of the 220 pages has one.

## Result

2,168 rows, 1,112 of them with `effective_date` and `effective_basis`; nothing else changes.

| First edition | Rows with text |
| --- | ---: |
| 2016-01-01 (oldest edition read) | 782 |
| 2018-01-01 | 220 |
| 2019-01-01 | 3 |
| 2020-01-01 | 74 |
| 2022-01-01 | 13 |
| 2023-01-01 | 23 |

Three rows with text get no field, because landed rules cite them: 273.1, 273.11 and 273.11(c).

## Why not the exact days

The day on which eCFR changed its text isn't always the legal day. 84 FR 4677 took effect on April 22, 2019, and eCFR shows April
23. 82 FR 11131 moved the amendments to 273.11(e) and (f) to June 5, 2017, and eCFR shows May 8. January 1 of a later edition is
after both. The day can be too late; a rule that printed its words before they counted would make it too early, and the review
found none.

## Limits

- The day proves that the words stood, not that they were the law: Public Law 119-21 changed SNAP on 2025-07-04 without a change
  of this part.
- Letters and digits are compared. A change of punctuation alone doesn't start a new run (273.12(a)(1)(ii), (a)(1)(iii) and some
  paragraphs of (a)(5)(iii) had one), and a corrected spelling does (273.23, (h) and (h)(1): 2019).
- 273.1, 273.11, 273.12, 273.13, 273.21, 273.23 and 273.28 print no list of amendments, so these pages don't prove the
  legal day of a change.
- The script doesn't see a struck last item, or a struck paragraph or table cell without a label. A separate review listed
  what follows each row in every edition of its run and found no such case. For lead-ins it read the older pages of
  273.12, 273.13, 273.16 and 273.21 again. It didn't do so for the lead-ins above rows dated 2016 in 273.1, 273.11,
  273.14, 273.15, 273.18 and 273.25.
- An edition can't show a change that was made and taken back between two January firsts.
- The misplaced rows of axiom-corpus#1130 (parts 246, 247 and 435) are in this scope and stay as they are.
