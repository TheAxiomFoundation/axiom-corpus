# 26 U.S.C. 32 in the rows that rulespec-us uses (December 29, 2026)

`us_usc_26_24_32_152` stored sections 24, 32 and 152 part by part, and `us_usc_26_151_642` took the older rows of section 32 out of the scope that held them. A signed rule file on the earned income credit still rests on those older rows. It is written anew together with the newer rows in a later release. Until then this run puts the older rows of section 32 back.

**No word of the law changes, and no row is written by hand.** `python -m scripts.repro.us_usc_26_32_as_stored` copies the rows of locked scopes and compares them. It asks no website.

| Scope | Rows | What it holds | Takes the place of |
| --- | ---: | --- | --- |
| `us/statute/2026-12-29-usc-119-162-sections-24-152-title-26` | 220 | sections 24 (98 rows) and 152 (122 rows), unchanged | `2026-12-26-usc-119-162-sections-24-32-152-title-26` |
| `us/statute/2026-07-13-recovery-...-r2026-12-29-without-26-usc-1-2-24-25b-55-62-67-151-152-6013-7703-changes-of-2027` | 2,151 | the 2,109 rows of the older scope, unchanged, and the 42 rows of section 32 | the scope with the same name and `-r2026-12-27-without-26-usc-1-2-24-25b-32-55-...` |

## Section 32 in its older rows

- **The letters are the same** as in the newer rows, in the texts and in the headings. Only the repealed subsections (g) and (h) are printed otherwise. The older row of the whole section has the House's bracketed note for each, with the act that repealed it, where the newer one has "Repealed."; the two older rows (g) and (h) have that note as their heading and no text.
- **The script compares** the text and the heading of each of the 42 older rows with the newer row, letter by letter, and stops at another letter. For (g) and (h) it asks that both print them as repealed.
- **What the older rows don't have:** a line of its own for each numbered part, and rows below the paragraphs. The newer rows have 119 parts, 77 of them not among the older ones. They also lack the first day: 117 of the newer rows have `effective_date` 2021-01-01, because the amendments of 2021 (Public Law 117-2, sections 9621(c), 9622(b), 9623(c) and 9624(c)) count for taxable years beginning after December 31, 2020.
- **Source:** the older rows were read from a cut of section 32 from the House's file of title 26, release point 119-100, saved with the older scope. The newer rows were read at release point 119-162 without Public Law 119-155.

## What changes in each row

Only `version` and the folder in `source_path`, which name the scope. The ids stay. The order is that of the older scopes. The tests compare every row and every inventory item with the scope that it comes from.

## Again

    uv run python -m scripts.repro.us_usc_26_32_as_stored

The script needs two locked scopes that are on main and the scope that `us_usc_26_changes_2027` leaves.
