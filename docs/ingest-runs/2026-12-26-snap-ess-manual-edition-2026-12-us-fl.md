# Florida: two pages of the ESS Program Policy Manual, edition of December 2026

Date: 2026-12-26. Scope: `us-fl/manual/2026-12-26-snap-ess-manual-edition-2026-12` (4 rows: 2 documents, 2 pages with text). No held row changes and no rows are carried. The chapters as read on May 27, 2026 stay in `us-fl/manual/2026-05-27-fl-ess-manual-r2026-07-15-self-contained`.

## Sources

| File | Address | Fetched | Server's last change | Bytes | SHA-256 |
| --- | --- | --- | --- | --: | --- |
| `fl-dcf-ess-600-600-application-processing--edition-2026-12.pdf` | <https://ffic.myflfamilies.com/manual/600.pdf> | 2026-12-26T20:37:09Z | Tue, 01 Dec 2026 21:57:04 GMT | 360,742 | `234c5c5afe24eef1808f234449487f18c9f8f16ca3f6357687e3fddec513a78b` |
| `fl-dcf-ess-2000-2000-coverage-groups--edition-2026-12.pdf` | <https://ffic.myflfamilies.com/manual/2000.pdf> | 2026-12-26T20:37:33Z | Tue, 01 Dec 2026 21:57:04 GMT | 371,504 | `61f493099c40cf6bf6135b7de78f034c94044a71dbf45a5ae54f98899d07e448` |

One request each, HTTP 200. The files are stored whole (36 pages each). Their data say that they were made on December 1, 2026, 11:46 and 15:16 Eastern time.

## Rows and day

Paths start with `us-fl/manual/dcf/ess-program-policy-manual/`. The page in the path is the page of the file; the printed number is lower.

| Path | Printed page | Holds | Days in the text | Characters | SHA-256 of the text |
| --- | --: | --- | --- | --: | --- |
| `600-application-processing--edition-2026-12/page-9` | 6 | the end of 0610.0401, 0610.0500, and the first part of 0610.0501, categorical eligibility | 8/22/1996 and February 7, 2014: days of a crime | 3,180 | `045ffdd235ce6dfa7d504e9939e31a24e23fbaad823a48f4d659e3a701c55663` |
| `2000-coverage-groups--edition-2026-12/page-5` | 1 | 2010.0000 to 2010.0202, who is categorically eligible | 8/22/1996: day of a crime; "2000" is the chapter | 3,231 | `410971f7dc17082839fe0453d7d6b0fa053126d860ec945f71cea48522d48831` |

**Every row starts on December 26, 2026, and that day is not printed.** No page prints a start day, and no State document that we have read gives one for a page as a whole. So the rows take the first day on which our own copy proves the words of this edition. December 1, 2026 is the day of the file and not of a rule: `expression_date_note` names it in words, and no date field has it. The rules may be older: the asset limit of $4,750 applies from October 1, 2026, by Appendix A-1 (`us-fl/manual/2026-12-25-snap-fy2027-state-documents`), under "Asset Limit" on the line "AG'S With an Elderly or Disabled Member".

## Changes since May 27, 2026

| Page | May | December |
| --- | --- | --- |
| `600-application-processing/page-9`, 0610.0501 | asset limit of $4,500 | $4,750 |
| `2000-coverage-groups/page-5`, 2010.0201 | asset limit of $4,500 | $4,750 |
| 600 page 10, 1610 page 15, 2000 page 6 | | no word |

**The three pages without a changed word aren't in this scope.** Their words apply from May 27, 2026, so they stand in the May edition (`us-fl/manual/2026-12-26-snap-manual-start-days`): `600-application-processing--edition-2026-05/page-10`, `1600-assets-fs-tca--edition-2026-05/page-15` and `2000-coverage-groups--edition-2026-05/page-6`.

In the other pages of the three files `600.pdf`, `1610.pdf` and `2000.pdf`, the text differs from May on five: 600 page 33 and 2000 pages 34 and 35 (refugee aid: 12 months, not four), 2000 page 3 (contents) and 1610 page 4 (the same asset limit).

## Cut

- One row for each page named, the whole page. The other pages of the files are not taken; those of May stand at the plain paths.
- **The page's printed head is the row's heading**, with the page number of the foot at its end: "Chapter: 0600 Application Processing Program: FS 6". The reader can't tell two pages of one chapter apart by their head, only by that number. In the held rows of May the head and the number open the text.
- The text keeps the page's paragraphs, headings and list items, each as a paragraph of its own (`paragraph_start_pattern`). A passage number and its title are one line, as printed.

## Path

`<chapter>--edition-2026-12/page-N`: the edition step stands at the chapter, the highest held document (`schema/citation-path.v1.md`, section 4.0), as for Appendix A-1. An edition here holds only the pages named, not the whole chapter; its title and `caveat` say so.

## Comparison

pdftotext of Poppler, a second program, gives the same words in the same order on both pages, 1,015 in all, and the same paragraphs wherever the page has a blank line. The two rows were read beside pictures of the pages. $4,750 equals the signed Appendix A-1.

## Kept as printed

- **The asset limit on pages 9 and 5 is an amount of its year.** Appendix A-1 gives it from October 1, 2026.
- Page 9 begins inside the list of the page before. 0610.0501 runs over to page 10, which stands in the May edition.
- Page 9: "when TCA/RAP benefits approved"; "5. a member who committed certain crimes under federal or similar state law, after February 7, 2014, and who is not in compliance with their sentence term" after "if:".
- Page 5: "does not meet the 200% of the federal poverty income limit".
- Pages 9 and 5: "to commit the act committed on or after 8/22/1996".
- The last sentence of page 5 goes on in page 6, which stands in the May edition: "These" / "assistance groups are referred to as noncategorical assistance groups (NA)."

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-26-snap-ess-manual-edition-2026-12 \
  --manifest manifests/us-fl-manual-snap-ess-manual-edition-2026-12.yaml
```

Provisions sha256 `40422436181deeba1f9edd134e43e4cd4c46f10d065b91509d6e6f71e68bf5a7`, inventory `399681586f8fb150169de1aa4450ea6476a1b91e8378b96fe7dc57e1bb556f2e`, coverage `d11d39fe159aab8df796403e3516c827db48794d10c30da75fcd9db430f9a98a`. They and some texts of the rows stand in `tests/fixtures/new_editions/us-fl-manual-snap-ess-manual-edition-2026-12.json`.
