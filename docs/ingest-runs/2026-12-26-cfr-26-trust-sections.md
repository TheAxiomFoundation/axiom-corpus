# 2026-12-26: 81 trust sections and the first days of the trust regulations in 26 CFR part 1

The successor `us/regulation/2026-07-24-1401-coordination-repair-title-26-part-1-...-r2026-12-22-trust-income-tax-consolidated-r2026-12-26-trust-sections`
has 503 rows: the 422 rows of the scope that it replaces, and 81 sections.

## The 81 sections

They are 1.641(a)-0 to 1.663(c)-6, 1.67-3 and 1.67-4, stored on December 23, 2026 in `us/regulation/2026-12-23-trust-income-tax-title-26-part-1`
([run note](./2026-12-23-trust-income-tax-sections.md)). That note asks the next cut of the pin line to merge them.

- **Text and heading** are the same as there. The metadata got a first day and its basis. Otherwise only the version, the ids and the source path changed,
  because they name the scope.
- **No new source file.** The sections were read from eCFR's file of December 17, 2026. The replaced scope already holds the same file (SHA-256
  `2c8e1a5e7fc7bb7592d41b9dbca2b15ba4ee5624106d57e1fff21a84ab7ef630`), so the 81 rows point there.
- **The row of part 1** stood in both scopes, without text. The one of the replaced scope stays.

## The first day of 89 sections

The 81 sections and the eight on trusts that the scope held before (1.643(a)-3, 1.652(b)-3, 1.652(c)-4, 1.661(b)-1, 1.661(b)-2, 1.661(c)-1, 1.661(c)-2 and
1.662(b)-1) get `effective_date`, and what says so in `effective_basis`. The day is the latest of two:

1. **The start sentences that the regulations print.** "Beginning after" and "made after" a day give the next day. "Ending after" a day gives January 1 of
   the calendar year that ends after it. A choice of earlier years is quoted, but it doesn't move the day.
2. **The last day in eCFR's source line**, unless a sentence covers the whole section.

| What gives the day | Sections |
| --- | ---: |
| a start sentence | 15 |
| the section's own source line | 37 |
| the line over the group: December 31, 1960 | 37 |

- **Sections without a source line:** eCFR's file prints the lines over all groups at the head of part 1. The one for estates and trusts is "T.D. 6500, 25 FR
  11814, Nov. 26, 1960; 25 FR 14021, Dec. 31, 1960, unless otherwise noted". The sections beside these cite the same page in lines of their own.
- **1.643(d)-2:** its line prints January 1, 1969 for 34 FR 732. The line of 1.643(d)-1 prints January 17, 1969 for the same page. The row has January 17.
- **A sentence on what the Code provides** doesn't cover the regulation's own rules. So 1.641(a)-1 and 1.642(i)-1 have the day of their source lines. So
  does 1.663(b)-1: its first sentence is on taxable years beginning after December 31, 1968, and its paragraph (b) on earlier ones.
- **1.642(c)-7: August 1, 1969.** By 1.642(c)-0 it applies to transfers in trust made after July 31, 1969. The last document in its source line, Treasury
  Decision 8540, changed only a reference: it struck out "paragraph (b)(2) of" before "§ 1.642(c)-6" in the first and second sentences of paragraph (d)(2). It
  was read at <https://www.govinfo.gov/content/pkg/FR-1994-06-10/html/94-12294.htm> on December 26, 2026 (SHA-256
  `cfe0fb031fd38cbeb4fccf1d109d34e1830da23b29407bc1d5076d40471f6951`).
- **A condition that the text prints itself** doesn't move the day. In 1.663(b)-1 one limit counts for "distributions made after May 8, 1972".
- **A source-line day** is the day on which the words were published. The rule can be older. The other Treasury
  decisions weren't read.
- **Paragraphs:** none of the 89 sections has paragraph rows, and eCFR prints one source line for a section.

## The first day of 1.1411-3

26 CFR 1.1411-3 says how the net investment income tax applies to estates and trusts. Its row and its 35 paragraph rows get `effective_date`
January 1, 2014, and paragraph (f)'s words in `effective_basis`.

- **Why that day:** paragraph (f) says "This section applies to taxable years beginning after December 31, 2013". Taxpayers other than charitable
  remainder trusts may apply it a year earlier.
- **Paragraph (d)**, on charitable remainder trusts, applies to taxable years that begin after December 31, 2012. It has no row of its own. Paragraphs (c)
  and (d) hold tables, and the rules for paragraph rows (`docs/ecfr-paragraph-units.md`) refuse those. Their text is in the section's row.
- **The amendment of April 1, 2014** in the source line is a correction: Federal Register document 2014-07160, 79 FR 18159 to 18161, "effective April 1, 2014
  and applicable December 2, 2013". In this section it changes the second sentence of (c)(3)(ii)(A) and the first of (c)(3)(iii)(B), both in one example. It was
  read at <https://www.federalregister.gov/documents/full_text/xml/2014/04/01/2014-07160.xml> on December 26, 2026 (SHA-256
  `40b07fa52234c2fde8f377cd980a1b9ebd582f2c8640e79ee60e4104805c1ac3`).
- **The same text on all 36 rows:** a paragraph row carries its section's metadata, and the builder of paragraph rows checks that.

## What stays

The 422 rows of the older scope are here with the same text. Apart from the days of 1.1411-3 and the eight trust sections, their other fields are the same too. Their ids and source paths move with the version. The 13 stored
files are copied unchanged.

```
python -m scripts.repro.us_cfr_26_1_trust_sections
```

`tests/test_us_cfr_26_1_trust_sections.py` has the day of every trust section written out, derives it again from the sentence or the source line, compares every
row with the scope that it comes from, and makes the rows again to the same bytes.
