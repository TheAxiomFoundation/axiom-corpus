# Texas: SNAP allotment charts, October 2026

Date: 2026-12-25. Scope: `us-tx/manual/2026-12-25-hhs-snap-allotment-charts` (40 rows). New documents only. The section page stands beside its held edition of October 2025, which stays. The chart is held for the first time.

## Sources

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| Texas Works Handbook C-1430 | <https://fhb.hhs.texas.gov/handbooks/texas-works-handbook/c-1430-snap-allotment-charts> | C-1431: Revision 26-4; Effective Oct. 1, 2026. C-1432: Revision 19-1; Effective January 1, 2019 | 2026-10-01 | 2026-12-24 | 36378 | `e6d5a75f2937f30d868fa152751820969bffa509e4a8b7d6b74b6a3861114e45` |
| SNAP Allotment Chart, linked in C-1431 | <https://fhb.hhs.texas.gov/sites/default/files/documents/snap-allotment-chart-2027.pdf> | "Effective October 1, 2026", "C-1431" at the foot of each page | 2026-10-01 | 2026-10-26 | 470745 | `f66cf1ebe77069796f86da322dce2e0e8d05676c58d7024e794b4ee6b2ac2870` |

Downloaded 2026-12-25, 02:59 and 03:01 UTC, with a plain client named axiom-corpus, one request each. HTTP 200. Refused or failed: none.

## Paths

| Document | Path | Rows |
| --- | --- | --- |
| C-1430 | `us-tx/manual/hhs/texas-works-handbook/c-1430-snap-allotment-charts--edition-2026-10`, `/block-1` (C-1431), `/block-3` (C-1432) | 3 |
| Chart | `us-tx/manual/hhs/texas-works-handbook/c-1431-snap-allotment-chart/fy2027`, `/page-1` to `/page-36` | 37 |

The chart's path names its fiscal year, so it takes no edition part. It stands beside the section and not below it, because rows below a held document in another scope would block rules that cite the held document. No rule file cites the held section.

## Comparison with the documents

- C-1430: every word of the section is in the rows, but for the two lists "Related Policy", which the held manifest's setting leaves out. Block numbers 2 and 4, which those lists have in the held rows, therefore stay free.
- Chart, page by page, by a second program (pdftotext): 23,317 words in the file, 23,323 in the rows. The difference is on page 1, where the row writes "0 - 0", "1 - 3" and "4 - 6" with spaces. No page is missing.
- Each of the 2,296 lines of the chart was read by its position on the page. In the rows they stand in the same order with the same amounts. Each amount equals the highest allotment less 30 percent of the first dollar of the range, rounded up, and at least $25 for one and two persons.
- Against the federal memo of August 21, 2026: the net income limits, the highest allotments for 1 to 10 persons and the smallest allotment are the same.

## Settings

`sort_text: true` for the chart. Without it the page's labels ("Maximum Net Income Limit", "Household Size", "Monthly Net Income in Dollars") stand behind the numbers that they name.

## Differences and doubts

- **Empty cells aren't marked in the rows.** From a net income of 2197 (page 11) the amounts of a line belong to the last sizes, so read them backwards from size 10. In the lines from 2691 to 2976 (pages 13 and 14) the $25 is the amount for two persons, and three persons have none. The manifest's `caveat` says so.
- **The shading isn't in the rows.** The chart shades the amounts of ranges that begin above the maximum net income limit of a size. C-1431 says that only categorically eligible households get them. Each page prints the limits (1,330 to 5,592 dollars), so nothing is lost.
- The last five lines of page 36 (7634 to 7650) give no amount for any size.

## Not taken

The prorated chart that C-1432 links, `https://fhb.hhs.texas.gov/sites/default/files/documents/c-1432.pdf`. The section dates it to January 1, 2019, and it isn't an amount of this fiscal year.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-25-hhs-snap-allotment-charts --manifest manifests/us-tx-hhs-snap-allotment-charts.yaml
```

Provisions sha256 `9ded3d4c2b8aa4854d8d7032b7fa02569bec49448aa011583091936161f5b837`, inventory `4dd5bc49f4aa1d7e6c45a9480860f08126852eb0fe36a562fc6bf0fceb353a88`, coverage `642112e8e7a67082db7facd99a9febc5cd501599f917183787bc0dfc5402c4a0`.
