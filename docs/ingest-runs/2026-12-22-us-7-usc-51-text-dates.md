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

Also read: the nine laws that entered a source credit of the chapter after
2018-01-12, as <https://www.govinfo.gov/content/pkg/PLAW-119publ21/html/PLAW-119publ21.htm>
and the same address for the others.

## Rules

1. **Editions.** A row's date is the current-through day of the oldest edition in the
   unbroken run of editions with the row's text in the row's place. A year between
   two editions is unbroken only if the text is equal at both ends and the source
   credit gained at most one law, read with its date. It is also broken if the
   edition's amendment notes say that the new law amended this place, but the text is
   equal: the editors had printed words that were not yet law. That applies to the
   place, and to what is above and below it.
2. **Enactment day, a weaker basis.** If the text is new in the 2025 edition and the
   credit gained exactly one law since the 2024 edition, the date is that law's
   enactment day. These rows have their own `compared` value
   (`uscode_edition_…_and_enactment_day_of_its_only_new_law`), the hash of the credit
   and the law's number. If the credit gained no law, two or more, or cannot be read,
   or if rule 5 is not settled, the row gets the edition's day.
3. **After the last edition.** From 2026-01-23 to 2026-06-26 the proof is the credit:
   the row's own source file has the same text and the same credit as the 2025
   edition, so no law was added.
4. **Left out:** footnotes and their marks, by the publisher's own markup, and soft
   hyphens. Everything else counts, captions and punctuation included.
5. **Does a law apply later?** The Code prints an amendment from its enactment, also
   when it applies later. `effective_date_check` says whether a law or a note states a
   later day for the section: `none_later`, or `stated` with the day and its place.
   For the laws it covers each section that the credit names and every provision on
   when the law, or the title or division around that section, takes effect. For
   older laws it covers the effective-date notes that the edition prints. If a
   statement has no recorded finding, or if the page of a law is cut off before its
   end, the row has no check.

## Result

| First day of the unchanged text | Rows | Basis |
| --- | ---: | --- |
| 2018-01-12 (oldest edition read) | 596 | editions |
| 2019-01-14 | 161 | editions |
| 2023-01-05 | 14 | editions |
| 2024-01-03 | 2 | editions |
| 2025-01-06 | 9 | editions |
| 2025-07-04 | 28 | enactment day of Public Law 119-21 |
| Not proved | 13 | |

`effective_date_check` is `none_later` on 807 of the 810 dated rows. 2020, 2020(o) and
2020(o)(1) have none: the page of Public Law 117-286 stops inside its section 4.

So 810 of the 823 rows with text (781 of 791 subsections and paragraphs, 29 of 32
sections) are proved for January 2026.

- **Not proved:** the 2025 edition prints a caption or a parenthesis that our source
  does not have, or the reverse: 2012(u) and (u)(1) to (4), 2014(k) and (k)(4),
  2015(f), (f)(1) and (f)(2), and the section rows 2012, 2014 and 2015 that hold them.
- **The text above counts,** as in 7 CFR part 273. 2012(u)(2) and (3) are
  equal themselves, but the caption of 2012(u) above them is not. 2012(u)(1) also has
  another caption mark.
- **2019-01-14** is the first edition after the Agriculture Improvement Act of 2018.
  It holds new and changed paragraphs in 18 sections and paragraphs that moved to
  another label. A moved paragraph starts again, also where its words are equal.
- **Words printed before their law:** 2024(e) and 2035(b), with the section rows 2024 and
  2035. The 2017 edition has the words that the Agriculture Improvement Act of 2018
  enacted, because the editors carried out a defective amendment of 2008 as it was
  meant. These rows count from 2019-01-14. No other amended place, of 183, has this.
- No credit gained more than one law in a year, and every change of a credit could
  be read.

## The effective-date statements

`sources/uscode-text-history/title-7-chapter-51-effective-date-review.json` has one
finding for each of the 81 statements. **Claude Opus 5.6 read them, not a person.** A
second reader, also a model, read all 81 without sight of the first findings
(`…-effective-date-second-reading.json`) and searched the laws for statements that the
scan missed. It found none.

- **Public Law 119-21:** sections 10101 to 10108 state no effective date outside the
  text they put into the Act. Their later days are in that text and so in the rows,
  for example "for fiscal year 2027" in 2025(a) and "beginning in fiscal year 2028" in
  2013(a)(2).
- **Public Law 118-5:** section 311(b) applies the change of 2015(o)(3) to applications
  from 2023-09-01, before the first edition with that text (2024-01-03). It ends on
  2030-10-01. Section 305 delays "this title" to 2024 and 2025; that title is on TANF.
- **The other seven laws** state no later day for a section of the chapter. For Public Law
  117-286 this holds only up to the place in its section 4 where the page is cut off.
- **Notes for older laws:** the last day any of them states is 2015-07-01. In some
  notes the day depends on regulations or on the Secretary. The readers gave the latest
  possible day, which assumes that regulations came out by their deadline.

The readers agree on 73 statements and differ on these 8:

| Place | Statement | First reader | Second reader |
| --- | --- | --- | --- |
| Public Law 117-328, section 501 | `cc6918d55be2` | no day, covers no section | 2022-10-01 |
| note under section 2012 | `211c402041fb` | no day | 1992-02-01 (latest possible) |
| note under section 2012 | `bf97a50d379c` | 1990-01-01 | 1989-10-01 |
| note under section 2012 | `a8b62e53c4ab` | 1982-10-01 | 1982-09-08 |
| note under section 2016 | `c7b3dcf890f1` | 1990-01-01 | 1989-01-01 |
| note under section 2025 | `0db0b1d5ef17` | 1997-01-01 | 1994-09-01 |
| note under section 2025 | `e154b96a5c92` | no day | 1992-02-01 (latest possible) |
| note under section 2028 | `7780fda63e73` | 1984-07-01 | 1984-01-01 |

The note under section 2028 supports the second reader: it leaves out three months of
fiscal year 1984, not nine. Both findings stay as they were read.

Where the second reader found no fixed day but a latest possible one, that day counts. In
the other notes with such a day it is also the day of the first reader.

A row keeps its check only if every statement is later than the row's date for both
readers or for neither. That holds for all rows: the days above are before the dates of
the rows they touch.

## Scope

| Successor | Rows | Dated |
| --- | ---: | ---: |
| `us/statute/2026-07-22-rulespec-title-7-consolidated-r2026-12-22-text-dates` | 862 | 810 |

It adds `-r2026-12-22-text-dates` to its predecessor. Bodies, headings, citation
paths, `expression_date` and `source_as_of` do not change. A release takes the
successor in place of its predecessor, never both. The 35 rows of sections 1928 and
1929 are not in chapter 51 and are only copied.

The lineage is in the coverage report (`successor_of_version`), not in the rows: a new key
in a row would refuse the signed units of each encoded rule that cites it.

## Checks

- The 2025 edition and our source, read by two parsers, give the same units in the
  same order in all 32 sections, and the same text in 29.
- Second check, not a source of any date: the Act itself as amended through Public
  Law 119-21 (COMPS-10331, a House compilation that is not official). In the eight
  sections with rule 2 rows, every difference in words is a
  citation, a name of an act, a caption or a footnote.
- The tests plant a changed word, a moved caption, a text that left and came back,
  two laws in one year, a law without its date, a credit that was rewritten, a
  missing section, a missing year, an unknown label, a later effective day, a
  statement without a finding, readers who disagree, a law page that is cut off and
  words that an edition printed before their law.
- An independent review recomputed the dates with its own parser and got the same date
  for all 823 rows, before the rule on words printed before their law. That rule and
  the reading of open-ended notes come from its findings.

## Limits

- The field proves that the text stood. It is not an effective date. Where the text
  states its own later date, as the cost shares in 2013(a)(2) and 2025(a) do, that date
  is for the encoder to read.
- `none_later` covers what the laws and notes say about the whole amendment. It does not
  cover a day inside the row's own text. For laws from before 2018 it rests on the
  notes that the editors of the Code chose to print.
- The scan for statements on effect knows a list of phrases. In a section that no credit
  names, it misses a rule on a whole title in a rare form, such as "After September 30,
  2027, the amendments made by this title govern", and it misses "shall be delayed for 1
  year" everywhere. A reviewer searched the nine laws and found no such statement on
  chapter 51. Read each new law again when an edition adds one.
- The editions prove single days. A temporary amendment that began and ended between
  two editions would not show, but the credit would list its law.
- Text older than 2018-01-12 has that date, because no older edition was read.
