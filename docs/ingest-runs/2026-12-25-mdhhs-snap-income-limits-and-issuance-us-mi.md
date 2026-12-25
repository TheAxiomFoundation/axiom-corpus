# Michigan: SNAP income limits and issuance table, October 2026

Date: 2026-12-25. Scope: `us-mi/manual/2026-12-25-mdhhs-snap-income-limits-and-issuance` (88 rows). New documents only; they stand beside the held editions of October 2025, which stay.

## Sources

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| RFT 250, SNAP income limits | <https://mdhhs-pres-prod.michigan.gov/OLMWeb/ex/RF/Public/RFT/250.pdf> | RFB 2026-007, 10-1-2026; "Effective October 1, 2026" | 2026-10-01 | 2026-10-01 | 110582 | `b28f5a190d760dd8f1706b43c5729fc18f7e03d6397af9a5abacf0856f065fa0` |
| RFT 260, SNAP issuance table | <https://mdhhs-pres-prod.michigan.gov/OLMWeb/ex/RF/Public/RFT/260.pdf> | RFB 2026-007, 10-1-2026; "Effective October 1, 2026 - September 30, 2027" | 2026-10-01 | 2026-10-01 | 2627658 | `21e33388eb421bc202eaef32277baaa399e3d5f9a9fc7a28b90b678f7f61278b` |

Downloaded 2026-12-25, 02:55 UTC, with a plain client named axiom-corpus, one request each. HTTP 200. Refused or failed: none.

## Paths

| Document | Path | Rows | Held edition |
| --- | --- | --- | --- |
| RFT 250 | `us-mi/manual/mdhhs/rft/250--edition-2026-10`, `/page-1` | 2 | RFB 2025-006, 10-1-2025, 1 page |
| RFT 260 | `us-mi/manual/mdhhs/rft/260--edition-2026-10`, `/page-1` to `/page-85` | 86 | RFB 2025-006, 10-1-2025, 82 pages |

The department renamed both documents: "FAP" and "Food Assistance" became "SNAP". The titles follow the print. No rule file cites the held documents.

## Comparison with the documents

- Words, file and rows, page by page, by a second program (pdftotext): RFT 250 214 and 214; RFT 260 18,690 and 18,696. The difference is on page 1, where the row writes "0 - 0", "1 - 3" and "4 - 6" with spaces. No page is missing.
- RFT 260: each of the 1,841 lines of the table was read by its position on the page. In the rows they stand in the same order with the same amounts. Each amount equals the highest allotment less 30 percent of the first dollar of the range, rounded up, and at least $25 for one and two persons.
- Against the federal memo of August 21, 2026: the 130, 100 and 165 percent limits, the highest allotments and the smallest allotment are the same.

## Differences and doubts

- **Empty cells aren't marked in the rows.** The table leaves a cell empty where it gives no benefit. From a net income of 2197 (page 31) the amounts of a line belong to the last columns, so read them backwards from "Eight Persons". In the lines from 2691 to 2976 (pages 37 to 41) the $25 is the amount for two persons, and three persons have none. The manifest's `caveat` says so. The held edition has the same gap.
- **Three misprints of the department**, kept as printed: "4864 - 4686" for 4684 - 4686 (page 65), "4870 - 4810" for 4807 - 4810 (page 66) and "5774 - 5766" for 5774 - 5776 (page 79).
- RFT 250 gives column D, 200 percent, as the limit for categorical eligibility, and $1,729 as the limit for simplified reporting of one person.
- Page 85 adds $225 for each person above eight without an upper end. The federal memo stops at $3,887 for 18 or more persons.

## Not taken

Nothing.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-25-mdhhs-snap-income-limits-and-issuance \
  --manifest manifests/us-mi-mdhhs-snap-income-limits-and-issuance.yaml
```

Provisions sha256 `217279aa14e8df9e058c2048523ba9f8c64b9367e1061b0a6209110554ed79ed`, inventory `405e9af2c6eaca80b3613e964bd144ff9cbcfe676ac874f05c31f9f76d075983`, coverage `165828be87ae0eb319b03d5169e0e407781001f63108979d6a2325bee5b7dd5c`.
