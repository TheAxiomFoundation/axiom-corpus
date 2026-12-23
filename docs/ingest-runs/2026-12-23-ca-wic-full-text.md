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
| rows | 7,979 | 8,069 |
| section rows | 7,129 | 7,219 |

- 112 sections keep their path and get a corrected body: about 10,200 more words. The largest is § 14105.98.
- 89 sections with more than one version lose the plain path. Each version has its own path, 179 in all, for example
  `…/wic/11004--inoperative-2022-07-01` and `…/wic/11004--operative-2022-07-01`.
- All other rows keep their text. Their ids change, because the id holds the version.
- The successor leaves out the same sections as the predecessor, because other scopes of the release hold them: 11450,
  11450.12, 11451.5, 11452, 11452.018, 12200, 18901.3 and 18901.5.

## Checks

- A separate script removed the tags from each of the 7,219 section files in the archive and compared the letters and
  digits with the row, in order. All are equal.
- All 190 rows of the hold list `hold-us-ca-wic.tsv` are corrected.
- No module in rulespec-us cites a section of this scope.

## What to know when you use these rows

- **The path of a version does not say which version is in force.** "Conditionally operative on or after July 1, 2026"
  depends on an event outside the code. Read `metadata.history` and check the condition before you encode a section.
- In 11495.15 the released plain row was the version that starts in 2028 or later.
- `source_as_of` stays 2026-10-06, as in the predecessor.
