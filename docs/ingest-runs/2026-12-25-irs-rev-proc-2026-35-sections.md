# 2026-12-25: Rev. Proc. 2026-35, one row for each section

Rev. Proc. 2026-35 gives the inflation-adjusted tax items for 2027. This run stores it again, cut by
section, and replaces the scope `us/guidance/2026-12-19-irs-rev-proc-2026-35`, which has one row for each
of the 32 pages.

## Why the page scope is replaced

- Sentences and tables run over the page ends. The earned income credit (section 3.06) stands on three
  pages and the tax rate tables (3.01) on three, so a rule file for one page can't be complete.
- The tables have lost their lines there: a page is one paragraph, with labels and amounts run together.

Take the page scope out of a release selector when this one goes in. Both have the root
`us/guidance/irs/rev-proc-2026-35`. The rows `page-1` to `page-32` have no successor of the same name.

## Source

<https://www.irs.gov/pub/irs-drop/rp-26-35.pdf>, 216,025 bytes, SHA-256
`87b383c6ce6e616fd006a61f5eed46fe67099b9c23fb1e1c42ff5359474513b8`. It is the file that the page scope
keeps; nothing was downloaded. `source_as_of` (November 5, 2026) and `expression_date` (January 1, 2027) are
those of the page scope. The PDF itself still says "[Release Date, 2026]" twice in section 1.

## Rows

The scope `us/guidance/2026-12-25-irs-rev-proc-2026-35-sections` has 74 rows: the document, sections 1, 2, 4
and 5, sections 3.01 to 3.68, and section 3, which is only a heading ("SECTION 3. 2027 ADJUSTED ITEMS") and
has no text.

- **Paths** are `us/guidance/irs/rev-proc-2026-35/section-3.05`, `.../section-4` and so on. `section-N` is the
  form that the corpus has for documents cut into sections (Kentucky's income tax regulations, New York's SNAP
  source book). `3.05` is how the document cites its own sections.
- **Headings** are as printed: `.05 Child Tax Credit.` Number and title aren't in the text of the row.
- **Paragraphs** `(1)`, `(2)` ... inside a section, and `.01` and `.02` of sections 2 and 4, stay in the text of
  their section, each as a paragraph of its own.
- **Tables** have one line for each table row, with the words of a cell joined.
- **Left out:** page 1 to the middle of page 4 (title, list of Code sections and table of contents). The PDF
  prints no page numbers and no running heads.

Three titles stand otherwise in the table of contents than above the section. The rows have the one above
the section: `.03` (with the Code sections), `.45` ("in Value" for "in the Value") and `.64` ("Failure to Comply
with Information Reporting Requirements Relating to Qualified Opportunity Funds and Qualified Rural Opportunity
Funds" for "Failure to File Return with Respect to Qualified Opportunity Zones and Rural Opportunity Zones").
Misprints of the source stay, such as "aggerate" in 3.28 and "Maximum15%" in 3.03.

## Check

`scripts/repro/us_irs_rev_proc_2026_35_sections.py` compares the rows with the PDF without the reader's code:

- the 6,462 words from "SECTION 1. PURPOSE" on page 4 to the end are the words of all headings and texts, in the
  same order;
- the 68 numbers and titles of the table of contents are those of the rows, apart from the three titles above;
- the 372 printed amounts in dollars are the 372 of the rows;
- the 122 lines of the 23 tables agree with the ruled lines on the pages.

## Rebuild

```
python -m scripts.repro.us_irs_rev_proc_2026_35_sections
```

It reads the saved PDF of the page scope, needs no network beyond the corpus store, and stops when a check
fails or a file differs from the checked build. The two reader keys that the manifest uses for the first time,
`ruled_table_rows` and `paragraph_start_pattern`, are described in `docs/corpus-pipeline.md`.
