# The printed effective dates of Vermont's 3SquaresVT chapter 2100

Date: 2026-12-27.

## Why

Chapter 2100, Special Household Situations, prints a date for each of its sections. The date stands
in the last row of the section, "Last Update", for example "Effective Date: 07/08/2025". The rules
stand in the rows before it, so an encoder that reads one rule had no start date for it.

All rows of the manual have `expression_date` 2026-07-01. That is the newest entry of the "Manual
Updates" page. It starts no section of this chapter: no entry of that page names one.

## Source

Nothing was downloaded. The dates come from the rows of the locked scope, and a test compares each
with the retained page.

## Scope

`us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates`, made by
`scripts/repro/us_vt_3squaresvt_section_dates.py`. It has the same 911 rows, texts and ids as
`2026-07-21-vt-3squaresvt-manual`. 67 rows get the printed day of their section:

| Section | Blocks | Effective | Rows with a new date |
| --- | --- | --- | ---: |
| 2100.1 | 2 to 10 | 2017-12-01 | 9 |
| 2100.2 | 11 to 18 | 2025-07-08 | 7 |
| 2100.3 | 19 to 24 | 2017-12-01 | 5 |
| 2100.4 | 25 to 34 | 2024-10-01 | 10 |
| 2100.5 | 35 to 43 | 2017-12-01 | 8 |
| 2100.6 | 44 to 49 | 2024-04-15 | 5 |
| 2100.7 | 50 to 64 | 2017-12-01 | 14 |
| 2100.8 | 65 to 69 | 2017-12-01 | 4 |
| 2100.9.3 | 72 to 76 | 2024-04-15 | 5 |

Each of these rows gets:

- `expression_date` and `metadata.manual_effective_date`: the printed day;
- `metadata.expression_date_kind`: `section-effective`;
- `metadata.section_date_text`: the printed line;
- `metadata.section_date_citation_path`: the row that prints it.

Not dated:

- Blocks 14, 19, 39, 44, 54 and 68. Each is the source of a landed rulespec-us module, and a new
  date on the row would refuse the module's signature. They keep 2026-07-01.
- Blocks 70 and 71 (2100.9.1 and 2100.9.2). The last section numbers its update row 2100.9.3.4, so
  its date is taken for 2100.9.3 only. It can also be the date of all of 2100.9, whose only update row it
  is. The two rows keep 2026-07-01, and an encoder can still take that day as a start. It is not the start
  of these rules, so hold them until a reader has settled their day.
- Block 1, the document row of the chapter, and the rows of all other chapters. They keep 2026-07-01.

## Limits

- The date is the start of the section's latest change. The manual doesn't say which rules the change
  touched, so a rule can be older than its section's date.
- `expression_date_kind` and the two `section_date` fields are new names. No code reads them by name.
- The texts are those of the capture of 2026-07-21. No later page was compared.

## What a release has to do

A release takes this scope in place of its predecessor, never both.
