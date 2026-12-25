# Unemployment insurance statutes of Alabama, Delaware, Idaho and Kansas: tables

Date: 2026-12-23 (America/New_York). Branch `claude/state-code-rate-tables`, cut from `main` 9f42147c0.

Six sections print tables that their rows did not have in the body, or had only as loose cells. Most of them set contribution rates.

## Cause

- The Alabama, Idaho and Kansas readers took paragraphs only and left out the tables. In Idaho 72-1367 the cells are set
  in the font of the paragraphs, so the old row had them, one cell per line, without rows and without the first header
  lines.
- The Delaware reader put each table in the `source_history` metadata, as one line of text without columns. A table that
  repeats an earlier one was dropped there.

The four readers now write a table in its printed place in the body: one line per row, ` | ` between the cells. An empty
cell stays, and a cell that spans columns or rows leaves empty ones, so a value keeps its column. The text of a table inside a
cell stays in that cell as one run of text, without rows of its own (Alabama 40-12-53 has such tables). The shared code is
`axiom_corpus.corpus.html_tables`. The Alabama reader also keeps text that stands beside the paragraphs.

The Kansas reader writes the prose of a section as one line. That does not change, except that a table now starts and
ends a line.

## Scopes

Each scope has the name of its predecessor plus `-r2026-12-23-tables`.

| predecessor | rows | changed section | table rows |
| --- | ---: | --- | ---: |
| `us-al/statute/2026-10-06-w6-benefits-ui-statute-us-al-title-25` | 659 | 25-4-54 | 95 |
| `us-de/statute/2026-11-24-ui-benefits-statute-us-de-title-19-chapter-33` | 81 | 19/3350 | 2,352 |
| | | 19/3350D | 18 |
| `us-id/statute/2026-11-24-ui-benefits-statute-us-id-title-72-chapter-13` | 115 | 72-1350 | 29 |
| | | 72-1367 (weeks of benefits) | 24 |
| `us-ks/statute/2026-11-24-ui-benefits-statute-us-ks-chapter-44-article-7` | 85 | 44-710a | 134 |

`python -m scripts.repro.state_code_rate_tables_successors --state us-al` (or `us-de`, `us-id`, `us-ks`) builds a scope
from the retained files of its predecessor. Nothing was downloaded.

## Checks

- Every section row of the four scopes was read again with the corrected reader. All but the six are equal to the stored
  row in body and history.
- In the six rows only the body changes, and in Delaware also `source_history`, which loses the tables. Every old word
  of a body stays, in order.
- An Idaho or Kansas row whose heading, body and history together have more letters than the page is an error. The
  room that is left is 13 letters in 44-710a and 103 in each Idaho row. The tables have 85 to 790 letters, so of the
  eight only the smallest, in 72-1350, could stand in its row twice without this error. It does not.
- A separate parser, which uses only the standard library, gives the same table rows in the same order, with spaces.
- No rule file on rulespec-us `main` 5a61bc42e names one of the six sections.

## Limits

- 19 Del. C. § 3350 is now 184,117 characters long, because the law prints 77 tables.
- Other scopes from these four readers were not built again. At their next extraction 30 sections of Alabama title 40, 22
  of title 16 and K.S.A. 79-32,143a gain tables or text. The corrected Alabama reader holds every letter of all 5,149
  section texts of titles 16, 25, 38 and 40 on this machine.
- No release selector uses the new scopes yet. 17 selectors use the Alabama predecessor and 4 use each of the others.
