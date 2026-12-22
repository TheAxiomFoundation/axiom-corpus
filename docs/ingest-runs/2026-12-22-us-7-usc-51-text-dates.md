# Since when the text of 7 U.S.C. chapter 51 stood unchanged

Date: 2026-12-22. Branch `claude/usc-7-text-unchanged-since`, cut from
`claude/ecfr-text-unchanged-since` (PR #1115), whose field it writes.

## Why

The rows of 7 U.S.C. chapter 51 (the Food and Nutrition Act of 2008) carry one
date, 2026-06-26, the day of the release point they were read from. A rule encoded
from a row that states no date could not start before that day, so SNAP had no
value for January 2026.

## Source

The annual editions of the US Code by the Government Publishing Office, chapter 51
of title 7, as HTML:
<https://www.govinfo.gov/content/pkg/USCODE-2025-title7/html/USCODE-2025-title7-chap51.htm>
and the same address for each year from 2017. Every section states the day it is
current through.

| Edition | Current through | | Edition | Current through |
| --- | --- | --- | --- | --- |
| 2017 | 2018-01-12 | | 2022 | 2023-01-05 |
| 2018 | 2019-01-14 | | 2023 | 2024-01-03 |
| 2019 | 2020-01-24 | | 2024 | 2025-01-06 |
| 2020 | 2021-01-13 | | 2025 | 2026-01-23 |
| 2021 | 2022-01-02 | | | |

`sources/uscode-text-history/title-7-chapter-51.json` keeps dates, URLs, laws and
digests, no source text. The successor holds a copy.

## Rules

1. **Editions.** A row's date is the current-through day of the oldest edition in the
   unbroken run of editions with the row's text in the row's place. A year between
   two editions is unbroken only if the text is equal at both ends and the source
   credit gained at most one law, read with its date.
2. **Enactment day, a weaker basis.** If the text is new in the 2025 edition and the
   credit gained exactly one law since the 2024 edition, the date is that law's
   enactment day. These rows have their own `compared` value
   (`uscode_edition_…_and_enactment_day_of_its_only_new_law`), the hash of the credit
   and the law's number. If the credit gained no law, two or more, or cannot be read,
   or if a note gives that year's amendment its own effective date, the row gets the
   edition's day.
3. **After the last edition.** From 2026-01-23 to 2026-06-26 the proof is the credit:
   the row's own source file has the same text and the same credit as the 2025
   edition, so no law was added.
4. **Left out:** footnotes and their marks, by the publisher's own markup, and soft
   hyphens. Everything else counts, captions and punctuation included.

## Result

| First day of the unchanged text | Rows | Basis |
| --- | ---: | --- |
| 2018-01-12 (oldest edition read) | 600 | editions |
| 2019-01-14 | 157 | editions |
| 2023-01-05 | 14 | editions |
| 2024-01-03 | 2 | editions |
| 2025-01-06 | 9 | editions |
| 2025-07-04 | 28 | enactment day of Public Law 119-21 |
| Not proved | 13 | |

So 810 of the 823 rows with text (781 of 791 subsections and paragraphs, 29 of 32
sections) are proved for January 2026.

- **Not proved:** the 2025 edition prints a caption or a parenthesis that our source
  does not have, or the reverse: 2012(u) and (u)(1) to (4), 2014(k) and (k)(4),
  2015(f), (f)(1) and (f)(2), and the section rows 2012, 2014 and 2015 that hold them.
- **The text above counts,** as in 7 CFR part 273. 2012(u)(1) to (3) are equal
  themselves, but the caption of 2012(u) above them is not.
- **2019-01-14** is the first edition after the Agriculture Improvement Act of 2018.
  It holds new and changed paragraphs in 17 sections and paragraphs that moved to
  another label. A moved paragraph starts again, also where its words are equal.
- No credit gained more than one law in a year, and every change of a credit could
  be read.

## Scope

| Successor | Rows | Dated |
| --- | ---: | ---: |
| `us/statute/2026-07-22-rulespec-title-7-consolidated-r2026-12-22-text-dates` | 862 | 810 |

It adds `-r2026-12-22-text-dates` to its predecessor. Bodies, headings, citation
paths, `expression_date` and `source_as_of` do not change. A release takes the
successor in place of its predecessor, never both. The 35 rows of sections 1928 and
1929 are not in chapter 51 and are only copied.

## Checks

- The 2025 edition and our source, read by two parsers, give the same units in the
  same order in all 32 sections, and the same text in 29.
- Second check, not a source of any date: the Act itself as amended through Public
  Law 119-21 (COMPS-10331, a House compilation that is not official). In the eight
  sections with rule 2 rows, every difference in words is a
  citation, a name of an act, a caption or a footnote.
- The tests plant a changed word, a moved caption, a text that left and came back,
  two laws in one year, a law without its date, a credit that was rewritten, a
  missing section, a missing year and an unknown label.

## Limits

- The field proves that the text stood. It is not an effective date. Where the text
  states its own later date, as the cost shares in 2013(a)(2) and 2025(a) do, that date
  is for the encoder to read.
- The editions prove single days. A temporary amendment that began and ended between
  two editions would not show, but the credit would list its law.
- Text older than 2018-01-12 has that date, because no older edition was read.
