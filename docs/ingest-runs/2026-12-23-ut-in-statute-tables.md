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

- An empty cell stays. Both publishers use empty columns for spacing, so many rows start with "| ", and a dollar sign can
  stand in a cell of its own (§ 6-6-11-10).
- A printed line can be a row. In §§ 6-1.1-3-24, 6-4.1-5-1, 6-6-6.5-13 and 6-6-14-4 one entry runs over two or more rows.
- A heading over several columns stands over the first of them, so it can be left of its values: §§ 59-8-104, 6-1.1-3-23,
  6-6-11-10 ("AT LEAST") and 6-6-14-4 ("Annual Fee").
- In Utah a subsection that is only a table has its label, for example "(3)(a)", on the line before the table.
- Forms such as the tax deed in § 6-1.1-25-5 and the oath in § 6-1.1-28-2 are tables on the page and are now rows too.
- §§ 59-2-214, 59-22-304 and 59-22-307 have no table. A form or notice text in them now starts on a line of its own.

## Not changed

- § 59-2-1335(1)(b), a list of abbreviations with dot leaders and no table markup, is still one run of text.
- Ten sections of other Indiana scopes have the same fault and no successor yet: §§ 22-4-11-3, -3.3, -3.5 and -3.7 (the
  contribution rate schedules of unemployment insurance), 22-11-14-13, 12-17.2-6-6, 12-24-11-2, 4-32.3-6-7, 4-32.3-6-7.5
  and 4-36-5-6. The row of § 6-3-3-9 (credit for the elderly) in the recovery scope has it too.
