# 2026-12-26: Rev. Proc. 2025-32, one row for each section

Rev. Proc. 2025-32 gives the inflation-adjusted tax items for 2026. This run stores it cut by section, beside
the scope `us/guidance/2026-05-02-irs-rev-proc-2025-32-r2026-07-15-self-contained`, which has one row for each
page. Eleven RuleSpec modules cite those pages, so **both scopes stay in a release**.

## Source

<https://www.irs.gov/pub/irs-drop/rp-25-32.pdf>, 260,406 bytes, SHA-256
`e9ada115fb43a4af5ea326ca91edd40ab0bf29b9be01d2c13d7b8fa96214635b`. It is the file that the page scope keeps;
nothing was downloaded for the rows. `source_as_of` (October 17, 2025) is that of the page scope.

The document is printed in Internal Revenue Bulletin 2025-45 too. Every character but white space was compared, with
all kinds of quotation marks and dashes taken as equal. The text there differs in two places: section 2 has ".13" for
"13" before "Section 70115", and section 7 has "toll-free number" for "toll-free call". The amounts for 2026 are
section 4 in both; section 3 changes amounts for 2025.

## Rows

The scope has 70 rows: sections 1 to 7 and sections 4.01 to 4.63. Section 4 is only a heading and has no text.

- **The document has no row here,** because the page scope has it and a path may stand once in a release. The
  sections have no parent row for the same reason (`scripts/self_contain_usc_scope.py`).
  Cite a section or a page, never the document itself: its text would be put together from both and stand twice. No
  RuleSpec module cites it.
- **Paths** are `us/guidance/irs/rev-proc-2025-32/section-4.05` and so on, as for Rev. Proc. 2026-35.
- **Labels** have the printed number: "Rev. Proc. 2025-32, section 4.05". The reader would give the running number of
  the row; the script replaces it.
- **Paragraphs** `(1)`, `(2)` ..., the numbers `.01` ... of sections 2, 3 and 5 and the captions of the five tax
  tables are paragraphs of their own.
- **Tables** have one line for each table row.
- **Left out:** page 1 to page 4, where section 1 begins (title, footnote, table of contents), and the page numbers.
- **Years:** section 3 is about taxable years beginning in 2025 (5.01), so its row has `tax_year` 2025 and
  `expression_date` 2025-01-01. All other rows have 2026 and 2026-01-01, the year of the document. Section 5 speaks
  of both years.

Three titles stand otherwise in the table of contents than above the section (4.03, 4.41, 4.59), and so does that
of section 3. The rows have the one above the section.

## What a reader of the rows has to know

The rows have the printed text. Four of them have a `text_note` with what another official text says, or with two
passages of the row that don't fit together:

- **4.11:** it puts a limit on the exemption of a child under "§§ 55(d) and 59(j)". By 26 U.S.C. 55(d)(4)(A)(iii),
  "subsection (j) of section 59 shall not apply" for taxable years beginning after December 31, 2017.
- **4.45:** it prints $0.27 a barrel. Announcement 2026-2 says $0.18 for 2026, because 26 U.S.C. 4611(f)(2) ended one
  of the two rates on December 31, 2025. The announcement is the scope
  `us/guidance/2026-12-26-irs-announcement-2026-2`.
- **4.57 and 4.58:** both print "August 1, 2026" for returns and statements due in 2027. By 26 U.S.C. 6721(b)(2) and
  6722(b)(2) it is August 1 of the year in which the due date falls.

**No note in the row, but a question for whoever writes a rule: 4.14, heads of households, $24,150.** 26 U.S.C. 63(c)(7)
raises $23,625 and rounds the increase down to a multiple of $50. The printed increase is $525. The top brackets in
Rev. Proc. 2024-40 and in 4.01 put the increase before rounding at $536 to $539, which gives $500 and $24,125. So $525
can't be right by the law's words; $24,125 follows if the index for 2024 wasn't revised between the two papers, because
26 U.S.C. 1(f)(6)(A) takes the latest published values. The paper for 2027 (Rev. Proc. 2026-35, section 3.15) prints
$24,925, an increase of $1,300.

Other misprints of the source stay: 4.34, "instead of instead of the amount under provided in section"; 5.03, "4.443";
section 2, "13" without its point.

## The reader

On pages 10 to 12 the PDF draws the text first and the tables after it. Without a remedy the tables of 4.01 stand
behind the last line of the page, away from their captions, and on page 12 in the wrong section. The new key
`place_ruled_tables` gives the two lines between which each of the seven tables or parts of tables goes
(`docs/corpus-pipeline.md`). They were checked against pictures of the three pages.

## Check

`scripts/repro/us_irs_rev_proc_2025_32_sections.py` compares the rows with the PDF without the reader's code: the
7,619 words from "SECTION 1. PURPOSE" on, in the same order; the numbers and titles of the table of contents; the 395
amounts in dollars; and the ruled lines of the 24 tables. It also compares the label and the year of each row with the
printed headings, and the notes with the script and, for 4.57 and 4.58, with the row. The test compares the quotations
of 4.11 and 4.45 with the stored rows of 26 U.S.C. 55(d) and of the announcement. All tables were also compared with
pictures of the pages, but for the one on page 9, which was compared in its text.

## Rebuild

```
python -m scripts.repro.us_irs_rev_proc_2025_32_sections
```

It reads the saved PDF of the page scope and stops when a check fails or a file differs from the checked build.
