# Utah Title 59 and Indiana Title 6: tables as rows (2026-12-23)

The Utah and Indiana readers ran the cells of a table together. In the Utah rows no space stood between two cells: the
boat fee table of § 59-34-102 read "12 or more years$59 or more years", where the page prints $5 and then a new row. In the
Indiana rows a whole table was one line, and an empty cell left no trace.

| Predecessor | Rows | Sections with a new body |
| --- | --- | --- |
| `us-ut/statute/2026-09-14-income-tax-chapter-title-59` | 1,226 | 13 |
| `us-in/statute/2026-07-16-pit-east-us-in-title-6` | 5,530 | 23 |

Each successor has the suffix `-r2026-12-23-tables`. It keeps every row, date and retained file. In the listed sections only
spaces and line ends change, and " | " stands between two cells: the script refuses any other difference. The lists are in
`scripts/repro/ut_in_statute_tables_successors.py`. No module in rulespec-us cites one of the 36 sections. Nothing was
downloaded.

## What the reader must know

- An empty cell stays. Both publishers use empty columns for spacing, so many rows start with " | ", and a dollar sign can
  stand in a cell of its own (§ 6-6-11-10).
- A printed line can be a row. In § 6-4.1-5-1 and § 6-6-14-4 one entry runs over two or more rows.
- In Utah a subsection that is only a table has its label, for example "(3)(a)", on the line before the table.
- Forms such as the oath in § 6-1.1-25-5 are tables on the page and are now rows too.
