# The effective day of each section of New Mexico's and New Jersey's SNAP rules

Date: 2026-12-28.

## Why

The rows of these two scopes had one day each for the whole compilation: 2026-07-01 (New Mexico,
`nmac_current_through`) and 2025-10-06 (New Jersey, `compiled_through_date`). Up to that day the publisher had
updated the text. It starts no rule, but an encoder accepts it as a start.

Each section prints its own history:

- New Mexico ends a section with a note, "[8.139.110.8 NMAC - Rp 8.139.110.8 NMAC, 7/16/2024]". Section 5 of
  a part gives the part's effective date, mostly with the words "unless a later date is cited at the end of a section".
- New Jersey ends a section with "HISTORY: ... Amended by R.2012 d.031, effective February 6, 2012 (operative
  March 7, 2012)."

## Source

Nothing was downloaded. The days come from the rows of the locked scopes.

## Scopes

Made by `scripts/repro/us_nm_nj_section_history_dates.py`. Texts, ids by path and source files are those of the
predecessors.

| Scope | Rows | Dated rows |
| --- | ---: | ---: |
| `us-nm/regulation/2026-07-17-nm-snap-regulations-r2026-12-28-section-dates` | 388 | 313 |
| `us-nj/regulation/2026-07-17-nj-snap-rules-r2026-12-28-section-dates` | 266 | 123 |

A dated row has the newest day of its history in `expression_date` and `metadata.rule_effective_date` (kind
`section-effective`). In New Jersey that is the operative day, where one is printed. `metadata.section_date_text`
holds the printed words. The day of the compilation moves to `metadata.compilation_current_through`; the field
that held it is gone from the dated rows.

The other rows stay as they are, with the day of the compilation. **A run has to hold them**, because an encoder
still accepts that day on them. The rows without a text are 33 in New Mexico and 3 in New Jersey. The rest:

| State | Rows with a text | Why there is no day |
| --- | ---: | --- |
| New Mexico | 11 | reserved |
| New Mexico | 13 | part 8.139.503, a pilot program that "sunsetted effective May 2014" (one of its sections is reserved) |
| New Mexico | 12 | part 8.139.504, the Extra Help pilot, which ended on April 30, 2013 (one of its sections is reserved) |
| New Mexico | 4 | 8.139.501.8, .9, .10 and .13: the newest change is an emergency amendment of 10/15/2008, and no permanent one follows |
| New Mexico | 2 | 8.100.640.18 and 8.139.410.14: the note has the number of the section before it |
| New Jersey | 65 | an "Administrative change" or "correction" without a day follows the newest day |
| New Jersey | 34 | reserved sections; the word HISTORY stands in the heading, the history in the text |
| New Jersey | 25 | no history: 23 sections, and two rows that hold the notes of the chapter and of subchapter 12 |
| New Jersey | 6 | 10:87-6.20, 9.5, 10.1, 10.15, 10.16 and 10.20: "Modified by Executive Order No. 103(2020), effective April 2, 2020". The text doesn't say what the order changed or for how long |
| New Jersey | 9 | landed rulespec-us modules; new fields would refuse their signatures. The rows above them have no text and no new fields either |
| New Jersey | 1 | 10:87-12.7 ends with a public notice without a day |

## Limits

- The day is the last change of the whole section. A rule in it can be older.
- Section 5 of New Mexico's part 8.139.100 prints July 1, 2024, and the notes of its sections July 16. The rows have the
  day of the note.
- 8.139.410.14 holds the time limit for adults without dependents. Its note says 11/1/2023; a reader can decide
  that the number in it is a misprint.
- New Jersey's text is the agency's courtesy copy, and the official Code controls.
- Seven of the nine landed New Jersey rows print a day, from 1983 to 2007. They get it when their modules are
  encoded again.

## Empty parts

New Mexico's parts 8.139.640 and 8.139.650 are repealed, and their pages hold a repeal notice without a rule. The
predecessor lists them in `manifests/reviewed-empty-nodes.yaml`; this scope has the same two entries, because it has
the same text.

## What a release has to do

A release takes each scope in place of its predecessor, never both.
