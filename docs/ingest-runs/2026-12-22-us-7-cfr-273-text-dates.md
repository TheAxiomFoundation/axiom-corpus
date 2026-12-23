# Since when the text of 7 CFR part 273 stood unchanged

Date: 2026-12-22. Branch `claude/ecfr-text-unchanged-since`, cut from
`claude/pl-119-21-enacted-date` (PR #1108), whose metadata successor writer it uses.

## Why

The rows of 7 CFR part 273 carry one date, the day they were captured (2026-04-29
or 2026-07-13). A rule encoded from a paragraph that states no date could not
start before that day, so SNAP had no value for January 2026.

## Source

- eCFR change list: <https://www.ecfr.gov/api/versioner/v1/versions/title-7.json?part=273>,
  186 section entries on 30 dates, 2016-12-22 to 2025-01-17.
- eCFR renderer page of each section on each `date` and `issue_date` of its
  entries, up to the capture day: 245 pages for 32 sections, read on 2026-12-22.
  2016-12-22 answers 404. Those first versions were issued on 2017-01-01, which is
  served.

`sources/ecfr-text-history/title-7-part-273.json` keeps dates, URLs and digests,
no source text. Each successor holds a copy.

## Result

| First day of the unchanged text | Rows |
| --- | ---: |
| 2017-01-01 (start of eCFR's history) | 873 |
| 2017-05-08 to 2019-06-14 | 765 |
| 2020-07-14 to 2023-09-26 | 680 |
| 2025-01-16 | 22 |
| 2025-01-17 | 86 |
| Not proved | 1 |

So 2,426 of 2,427 rows with text (2,397 paragraphs and 29 of 30 sections) are
proved for January 2026.

- **Not proved:** the section row of 273.4. It holds an older rendering that was kept
  on purpose (`snap-273-2-8-text`), 12 characters shorter than eCFR's text.
- **The text above counts:** the comparison of a paragraph covers the text of each
  paragraph above it. A changed lead-in starts the period again, as in
  273.24(g)(3)(i) and (ii).
- **Same text, other label:** 273.7(c)(17)(vii)(A) to (D) were (viii)(A) to (D) until
  January 2025, so they count from then.
- **Punctuation counts:** many dates are the day on which eCFR replaced a hyphen with
  a dash, for example in the lead-in of 273.7(m) on 2022-06-14, and not the day of
  a new rule. If dashes counted as equal, 657 rows would have an earlier date and
  1,278 rows, not 873, would go back to 2017-01-01. The strict comparison stays: a
  date can be too late, never too early, and January 2026 is covered either way.
- **Notices left out:** eCFR prints a box above a section for a published amendment
  (106 of the 151 boxes in the 245 pages), its delay (42) or a correction (3), with
  the class `fr-cross-reference`. The page parser now skips it, as it skips
  editorial notes. The evidence of the capture days does not change.
- **Section rows** are compared up to their notes. No section row holds the bracketed
  source line that eCFR prints after the text of 27 of the 30 sections. The rule
  text of the 29 dated sections is equal.

## Scopes

| Successor | Rows | Dated |
| --- | ---: | ---: |
| `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-22-text-dates` | 1,318 | 1,311 |
| `us/regulation/2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs-r2026-12-22-text-dates` | 2,168 | 1,115 |

Both add `-r2026-12-22-text-dates` to their predecessor. Bodies, headings, citation
paths, `expression_date` and `source_as_of` do not change. A release takes a
successor in place of its predecessor, never both.

The lineage is in the coverage report (`successor_of_version`), not in the rows: a new key
in a row would refuse the signed units of each encoded rule that cites it.

## Checks

- The dates were compared with eCFR's XML of the part on six days (2017-01-03 to
  2025-10-01), which is another service than the renderer: no paragraph has a date
  on which the XML lacks its text.
- An independent review computed all dates again with its own parsers, from the
  renderer pages and from the XML of 11 days, and found the same dates.
- Every page states the section and the date that were asked for; the fetcher now
  checks this.
- The tests plant a changed word, a moved label, a moved block, a repeated id and a
  text that left and came back.

## Limit

The field proves that the text stood. Public Law 119-21 changed SNAP on 2025-07-04
and eCFR shows no change to part 273 since 2025-01-17, so the text of 273.7, 273.9
or 273.24 can be unchanged and overridden by 7 U.S.C. chapter 51.
