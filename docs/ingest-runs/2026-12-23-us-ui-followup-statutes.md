# Unemployment insurance: the statute scopes that were held back

Date: 2026-12-23 (America/New_York). Branch `claude/ui-followup-adapters`, cut from `main` 39bf2481e.

Three state statute scopes of the November runs could not be signed because of adapter defects
([wave 1](2026-11-24-ui-benefits-wave1.md), [wave 1b](2026-11-24-ui-benefits-wave1b.md)). This run corrects the
adapters and builds the scopes again from the retained source files. It also cuts the sections of 42 U.S.C. on the
federal unemployment accounts from a file that the corpus holds. Nothing was downloaded.

| scope | rows | sections | source | source date |
| --- | ---: | ---: | --- | --- |
| `us-sd/statute/2026-12-23-ui-followup-statute-title-61` | 453 | 443 | 10 JSON files of the statutes API and 2 lists | 2026-11-24 |
| `us-tx/statute/2026-12-23-ui-followup-statute-us-tx-title-la` | 2,132 | 1,796 | the Labor Code pages, code tree and list | 2026-11-24 |
| `us-ca/statute/2026-12-23-ui-followup-statute-us-ca-title-uic` | 1,271 | 1,120 | `pubinfo_2025.zip`, sha256 2b443092… | 2026-10-04 |
| `us/statute/2026-12-23-ui-followup-usc-title-42` | 286 | 11 | `xml_usc42@119-154.zip`, sha256 0727cf35… | 2026-12-18 |

`python -m scripts.repro.us_ui_followup_statutes` builds all four. It checks the hash of each source first.

## What was wrong

- **South Dakota.** The API prints several sections in one entry ("61-6-1.2, 61-6-1.3. Transferred") and, in the
  contents list, prints a decimal number without a period after it ("61-6-1.10 Transferred"). The adapter read both
  as section 61-6-1. The November rows had no text for 61-6-1 and seven more sections in force (61-1-10, 61-5-18,
  61-5-24, 61-5-32, 61-6-15, 61-6-23, 61-6-38), and 78 sections had no row. Now each number is read to its end, and
  each section of a printed group or range has a row. A section with text has no status; before, the word
  "transferred" in the text of a section in force gave it one.
- **Texas and California.** The run of one code wrote the code in capitals into the scope name (`…-title-LA`), which
  a lock refuses. The name is in lower case now.
- **California, found in this run.** The bulk file marks two versions of a section as active when one starts later:
  UIC 1089, 1279.5, 3301, 3302 and 3303. The adapter kept the version that stands first. For 3303 that is the text
  that starts on 2028-07-01. Each version now has its own path, as in the scope
  `2026-09-26-ca-leginfo-concurrent-versions`, and the plain path has no row.
- **California, found in review.** The bulk adapter dropped every paragraph and table cell whose text stood earlier in
  the section, and every table cell without a paragraph. In seven UIC sections that removed law: 828, 977, 1030,
  1088.5, 1280 (the wage tables of the later periods, with the current one), 2655 and 4003. The adapter now keeps
  every block, and prints a table row as `cell | cell`.
- **Texas, found in review.** Labor Code 204.042 is a rate table. The adapter read paragraphs only, so the row had
  one line of it. Now it has the table.
- **South Dakota 61-5-25.1.** The source prints the minus sign of 28 rates as a symbol-font character (U+F021). The
  row has "-", as the same table in 61-5-25.2 prints it.

The November rows had these losses too, so a comparison with them could not show them.

## Checks

- South Dakota: in all 9 chapters, every printed paragraph is in exactly one section, every section number at the
  start of a paragraph has a row, and every section has a text or a status.
- Texas: against the November rows, only `version` and `source_path` differ (2,132 rows), and the text of 204.042.
- California: the text of all 1,120 UIC rows equals the text of the source file (spaces and cell marks ignored). The
  same check passes for all active rows of the Labor, Welfare and Institutions, and Revenue and Taxation Codes. There
  it also ignores the slash that the adapter puts into a fraction.
- An independent reviewer compared every section of the four scopes with the sources by separate parsers.
- The four scopes share no citation path with the 61 statute scopes for us, us-ca, us-sd and us-tx in the releases of
  2026-12-20, 2026-12-23 and 2026-12-24.

## Limits

- The source dates are the dates of the retained files. No later change to these laws was looked for.
- The California file is older than the one of the November run, which is not retained.
- The Texas site's note on how current the text is was kept only in the November rows. The build script repeats it.
- UIC 828: one header cell spans three columns in the source; the row shows it as one cell.
- The released Texas scope with Human Resources Code 42.078 lacks both penalty tables of that section, from the same
  reader defect. It is not changed here.
- South Dakota tables stand with one cell on each line, as before.
- 42 U.S.C. 1101, 1103 and 1107 have the publisher's footnotes inside the sentence ("So in original").
- UIC 3301 has the names of its acts as version names, because its note says "on or before July 1, 2028".
- The released California scope `2026-10-06-w6-tanf-ccdf-statutes-ca-…-consolidated` came from the old reader: 92 of
  its 7,126 sections differ from the source text, and 89 have one row where the file has two versions. It is not
  changed here.
- 42 U.S.C. 503 is not in this scope: `2026-11-24-ui-benefits-usc-title-42` has it.
- All four scopes are signed. They are not in R2 and in no release.
