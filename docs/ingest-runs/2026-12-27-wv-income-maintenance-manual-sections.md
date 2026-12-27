# 2026-12-27: West Virginia Income Maintenance Manual cut by section

Scope `us-wv/manual/2026-12-27-wv-income-maintenance-manual-sections`, manifest
`manifests/us-wv-income-maintenance-manual-sections-2026-12-27.yaml`. It is to succeed
`2026-07-21-wv-income-maintenance-manual`; that version is not changed.

## Why

The 2026-07-21 scope cut the manual (edition of 07/01/2026, 2,275 PDF pages) into one unit per
page. A page holds up to nine numbered sections and names none of them, so a unit can't cite
the section that states its rule.

## What changed

- One document per chapter, `.../income-maintenance-manual/chapter-N`, with a unit per printed
  number: `.../chapter-4/4.4.2`, `.../chapter-4/appendix-b`, `.../chapter-10/A.3`. Every
  chapter has its own appendices A, B and so on, so the chapter is part of the path.
- The contents pages and change history logs are apart, one unit per chapter
  (`.../contents-and-change-logs/chapter-N`). The contents, acronyms, forms and glossary at the
  end are one unit each.
- Chapter 24 has eight parts with a heading without a number, such as "NURSING FACILITY
  SERVICES". Each opens a unit named after it (`.../chapter-24/nursing-facility-services`).
  Without that, the text under such a heading falls into the last section before it.
- 3,652 rows: 35 documents and 3,617 units, of which 3,583 are sections of the manual.
- The PDF is kept once for all 35 documents (`source_file_id`).

No fetch. The PDF is the retained file of the 2026-07-21 scope (sha256
`551ed2bcc677262e9bcbc2b28d1474d27b6734d89ad07b1cb5da829dc2c4bb3f`, 24,621,268 bytes).

## New reader options

All are described in `docs/corpus-pipeline.md`.

- **Numbers in pictures.** 130 headings of chapters 4, 5, 13, 18 and 25 have their number as a
  picture, and 92 of them (chapters 18 and 25) have the title as a picture too. The text layer
  lacks these. The numbers were read from the pictures. The titles of the 92 come from the
  chapter's printed contents and were compared with the pictures. Each row says
  `section_number_from_picture`. One title is typed by hand: 18.21.2, whose line in the
  contents can't be read.
- **Notes drawn last.** The file draws boxed notes, examples and exceptions after the other text
  of a page. A cut in that order puts them into the last section of the page. They now stand
  under the heading above them, between two paragraphs (`lines_under_printed_heading`).
- **Headings at the foot of a page.** 74 sections have their heading on one page and their text
  from the next one on. They carry `heading_page`.
- **Pages not read whole.** 35 sections carry `pages_not_read_whole`: see below.

## Checks

- Every page belongs to exactly one document. 7 pages print the running header only: 230, 244,
  265, 277, 1810, 2119 and 2185.
- The printed contents list 3,426 numbers, with their chapter. All 3,426 open a section. 157
  sections aren't found in that list by the comparison: numbers that the contents print as
  pictures too, the eight parts of chapter 24, and entries whose number or title the comparison can't read.
- Words: the pages hold 589,968 words. 42,975 are the running header (dropped by position, not
  by pattern alone). Of the other 546,993 words, 62 aren't in the rows as printed: the colon
  after `APPENDIX A` and the like, three dashes before a title, and one number that the manual
  prints twice.
- That number is 1.4.1.F on page 80. The manual gives it to two topics: "Late Redetermination
  Submission" and "Reinstating from the Date the Household Provides the Information". They are
  one unit; the second title stands in its text.
- Sentences that run over a page end: with the notes after the other text of the page, a note or
  a table cut 33 of them. Two are still cut, by a small table: 5.5.7.B.2 (page 756) and 5.5.35.C
  (770). On page 286 (2.2.3.B.1) the page prints a note across two addresses, and it stands inside
  the second one.
- A few notes stand near their place, not at it: 3.4.1.B (page 350), 10.4.2.B.2 (1009, the note on
  SSI/RSDI payees belongs to Example 1) and 13.7.1.A.3 (1169).
- No path opens twice.

## Sections whose text lacks something

`metadata.pages_not_read_whole` has the pages and the reason. Don't encode these from the text
alone.

| Section | Pages | What is missing |
|---|---|---|
| chapter-4/appendix-d | 412-447 | the SNAP and WV WORKS proration table, a picture; amounts on grey cells are 0 for SNAP |
| chapter-4/appendix-g | 453 | a flow chart, a picture |
| chapter-11/appendix-a, -b | 1123-1125 | referral forms, pictures |
| 25 sections of chapter-15/15.2.3 | 1274-1294 | immigration forms and cards, pictures |
| chapter-4/4.3.1 | 486-519 | chart 1: which of the four program columns a cell stands in |
| chapter-4/appendix-a | 407 | the columns of the income limits |
| chapter-4/appendix-b | 409-411 | the columns of the yearly SNAP amounts, with empty cells |
| chapter-5/5.4 | 747 | the columns of the asset limits |
| chapter-12/A.1, A.2 | 1145-1147 | the columns of the SNAP and WV WORKS replacement guides |

Other tables of the manual can have the same defect: the reader finds a ruled table with an
empty cell on 383 pages, many of them only by its spacing. They aren't judged here. Take care with the tables of 3.3.2 (page 344),
5.5.48.C (787), 10.4.2 (1004), 12/A.3 (1147) and 15.7.1.A (1311-1314): their cells are all in the
text, row by row, but nothing says where a cell ends.

Not marked, because the text has every word, but known:

- The manual prints 4.1.1.A.1 on page 662, in a run of 4.14 numbers. That is a misprint of the
  manual; the path is as printed.
- The contents pages 456-467, 1149-1151, 1251 and 2113 have section numbers in pictures too. The
  contents units lack those numbers; the sections have them.
- In 1/appendix-d (page 270) and 18/appendix-e (page 1605), two forms, the lines stand in the
  order in which the file draws them.

## Size against the encode limits

Floor 150 characters, manual limit 3,000. The 3,583 sections:

| Class | Sections |
|---|---|
| 150 to 3,000 | 2,465 |
| under 150 | 598 |
| no text of its own (a title over its subsections, or a picture) | 368 |
| over 3,000 | 152 (longest: 4.3.1, 45,986) |

## Former page paths

`data/corpus/migrations/us-wv/income-maintenance-manual-pages-to-sections-2026-12-27-wv-income-maintenance-manual-sections.json`
maps each of the 2,275 page paths to the units that have their heading or text on it (1 to 8 per
page, none for the 7 pages above), built by
`scripts/build_wv_manual_page_section_migration.py` (`--check` verifies it). RuleSpec-US main
(9826a1167) cites no page of this manual.

## Not done here

- No upload and no release selector change. The release that swaps the 2026-07-21 scope for this
  one also updates `manifests/state-snap-manual-agent-queue.yaml`.
- The metadata keys `current_snap_asset_section` and `superseded_snap_asset_section` of the old
  scope aren't carried: section 5.4 now has its own path.
