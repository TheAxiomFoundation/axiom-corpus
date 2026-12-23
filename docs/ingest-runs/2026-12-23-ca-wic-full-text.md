# California Welfare and Institutions Code: full text and separate versions

Date: 2026-12-23 (America/New_York). Branch `claude/ca-wic-text`, cut from `claude/ui-followup-adapters` (#1137), which has the
corrected California bulk reader.

## Fault

The released scope
`us-ca/statute/2026-10-06-w6-tanf-ccdf-statutes-ca-us-ca-title-wic-r2026-10-07-without-released-sections-consolidated`
came from an older reader. That reader dropped a paragraph or a table row that repeats an earlier one, printed "1/3" as
"1 3", and kept one of the two or three versions that LegInfo lists for some sections, in no fixed order.

## Successor

`python -m scripts.repro.ca_wic_full_text_successor` reads the retained LegInfo file (`pubinfo_2025.zip`, sha256
2b443092…) again. Nothing was downloaded. The new version has the suffix `-r2026-12-23-full-text`.

| | predecessor | successor |
| --- | ---: | ---: |
| rows | 7,979 | 8,074 |
| section rows | 7,129 | 7,224 |

- 112 sections keep their path and get a corrected body. 84 of them get back words, about 9,500 in all; the
  largest is § 14105.98. In 25 only the marks between table cells, spaces or the slash of a fraction change. Sections 607.1,
  5211 and 11461 lose words that the old row held twice.
- 89 sections have more than one version. Each version has its own path, 179 in all, and 84 of the sections lose the plain
  path; five keep it (see below). For example
  `…/wic/11004--inoperative-2022-07-01` and `…/wic/11004--operative-2022-07-01`.
- All other rows keep their text. Their ids change, because the id holds the version.
- The successor leaves out the same sections as the predecessor, because other scopes of the release hold them: 11450,
  11450.12, 11451.5, 11452, 11452.018, 12200, 18901.3 and 18901.5.

## Checks

- A separate script removed the tags from each of the 7,219 section files in the archive and compared the letters and
  digits with the row, in order. All are equal. An independent review did the same with its own parser, and compared every
  table row cell by cell.
- All 190 rows of the hold list `hold-us-ca-wic.tsv` are corrected.
- No module in rulespec-us cites a section of this scope.

## What to know when you use these rows

- **The path of a version does not say which version is in force.** "Conditionally operative on or after July 1, 2026"
  depends on an event outside the code. Read `metadata.history` and check the condition before you encode a section.
- **"operative" in a path can name a version that has ended.** The path uses the first date of the history. In 5805, 5813.5,
  5840, 5840.7, 5868, 5878.3, 5890, 5891, 5891.5 and 5893 the version `--operative-2025-01-01` stopped on 2026-07-01, and
  `--operative-2026-07-01` is the later one. The opposite occurs too: 2200 `--repealed-2028-01-01` is still in force.
- 45 versions are repealed on 2027-01-01. On that day the version of 5887 changes to `--operative-2027-01-01`.
- **Five sections of `manifests/program-bundles/` keep a plain path, as a copy of one version.** `metadata.plain_path_version`
  names the version and `metadata.source_note` gives the reason. The copy has the `ordinal` of that version.
  - 11323.2 (TANF): the version of July 1, 2026. All County Letter 26-31 of the Department of Social Services (May 1, 2026)
    says that its transportation changes are in force from that date. Subdivision (e) lets the version wait for the
    automation of section 11320.1, and the Department plans pilots of that automation from fall 2026. No notice to the
    Legislature was found, so the section is on the hold list too.
  - 11322.6 (TANF): the version of July 1, 2026. All County Letter 26-32 (May 8, 2026) says so for job search, and the
    Department's table "CalWORKs Reform Provisions" gives the same date for the list of activities. No notice to the Legislature
    about automation was found, and guidance on the list was still to come.
  - 15832, 15840 and 15853 (Medicaid and CHIP): the text that the release holds now. The later version waits for a
    declaration of the Department of Health Care Services, and none was found. It has the status `future_or_conditional`.
- The released plain row was often not the version in force: in 11495.15 and 5887 it is the later version, and in 27 other
  sections it had ended on a fixed date before 2026-10-06, for example 5890 and 9850.
- A section with one version keeps its plain path, also when it has ended (for example 4429 and 5895) or has not started
  (16121.3, 16121.4 and 5892.2). The predecessor is the same.
- `metadata` does not record "superseded" (for example 11323.2), and it marks "on or after …, as prescribed by its own
  provisions" as a date without a condition. The history text is complete.
- Subdivision (l) is printed as "( l )" in 107 rows, because the source sets the letter in italics.
- `source_as_of` stays 2026-10-06, as in the predecessor.
