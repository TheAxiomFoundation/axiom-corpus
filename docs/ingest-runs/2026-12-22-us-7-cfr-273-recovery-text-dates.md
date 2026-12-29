# Since when the text of 20 sections of 7 CFR part 273 stood unchanged

Built 2026-12-22. Cut out of axiom-corpus#1115 on 2026-12-29: that pull request holds two scopes, and this is the one with
273.1, 273.11 to 273.18, 273.20, 273.21, 273.23 and 273.25 to 273.32. The 21 files are byte for byte those of #1115.

## Why

These rows carry one date, the day of the capture (2026-07-13). A rule encoded from a paragraph that states no date could not
start before that day, for example from 273.1(b)(7) (ineligible household members) or 273.16(b) (disqualification penalties).

## Source

- eCFR change list: <https://www.ecfr.gov/api/versioner/v1/versions/title-7.json?part=273>, 186 section entries on 30 dates,
  2016-12-22 to 2025-01-17.
- eCFR renderer page of each section on each `date` and `issue_date` of its entries, up to the capture day, read on 2026-12-22.
  2016-12-22 answers 404. Those first versions were issued on 2017-01-01, which is served.

`sources/ecfr-text-history/title-7-part-273.json` keeps dates, URLs and digests of all 32 sections, no source text. The
successor holds a copy.

## Result

`us/regulation/2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs-r2026-12-22-text-dates`:
2,168 rows, 1,115 of them dated. These are all rows of part 273 with text in the scope. The other rows are 273.19, 273.22 and
subparts E, F and H, which have no text, parts 246, 247, 435 and 457, and the older recovery rows; they do not change.

| First day of the unchanged text | Rows |
| --- | ---: |
| 2017-01-01 (start of eCFR's history) | 611 |
| 2017-05-08 | 210 |
| 2019-04-23 | 29 |
| 2019-04-30 | 136 |
| 2019-06-14 | 83 |
| 2021-03-08 | 28 |
| 2022-12-06 | 18 |

- **The text above counts:** the comparison of a paragraph covers the text of each paragraph above it. A changed lead-in starts
  the period again.
- **Punctuation counts:** a day can be the one on which eCFR replaced a hyphen with a dash. It can be too late, never too early.
- Bodies, headings, citation paths, `expression_date` and `source_as_of` do not change. The lineage is in the coverage report
  (`successor_of_version`), not in the rows. A release takes this scope in place of its predecessor, never both.

## Checks

- An independent review of #1115 computed all dates again with its own parsers, from the renderer pages and from eCFR's XML of
  11 days, and found the same dates.
- On 2026-12-29 the script was run again on the code of main: all 21 files equal the lock.
- The stored eCFR files of 2026-04-29 and 2026-07-13 hold the same words in all 32 sections of the part.

- A second reader of this branch computed all 1,115 values again from the history file with own code: no difference.

## Limits

- The field proves that the text stood, not that it was the law. Public Law 119-21 changed SNAP on 2025-07-04, and eCFR shows no
  change of part 273 since 2025-01-17: a statute can override a text that did not change.
- axiom-encode takes no start from the field where the paragraph, its heading or the text above it prints a date. Of
  273.1(b)(7), 273.11(m), 273.11(n) and 273.16(b) these are 273.11(m), 273.16(b)(8) and 273.16(b)(9), and 273.16(b) read as one
  unit.
- The 57 misplaced rows of axiom-corpus#1130 (parts 246, 247 and 435) are in this scope and stay as they are.
