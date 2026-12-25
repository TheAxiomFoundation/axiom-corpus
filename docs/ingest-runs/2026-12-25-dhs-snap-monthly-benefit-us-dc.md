# District of Columbia: SNAP monthly benefit, October 2026

Date: 2026-12-25. Scope: `us-dc/guidance/2026-12-25-dhs-snap-monthly-benefit` (4 rows). One new document. The page of the year before is held at `…/fy2026` in `2026-09-14-snap-fy2026-state-transmittal` and stays; that scope isn't in the current release.

## Source

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| SNAP Monthly Benefit | <https://dhs.dc.gov/service/snap-monthly-benefit> | "Effective October 1, 2026 – September 30, 2027", over the allotment table; the page itself prints no date | 2026-10-01 | 2026-12-25 | 160343 | `02afe18e9839ec4b9a06342df0fef0cc1cf43edce5cc6e2953b3f87c60642df4` |

Downloaded 2026-12-25, 03:12 UTC, with a plain client named axiom-corpus, one request. HTTP 200. Refused or failed: none.

## Paths

`us-dc/guidance/dhs/snap-monthly-benefit/fy2027`, `/block-1` (general), `/block-2` (allotments), `/block-3` (day of payment). The path names the fiscal year, as the held page's does. No rule file cites the held page.

## Comparison with the page

- Words and marks in order: 372 in the page's article, 366 in the rows. Only the page has "Attachment(s):" and "Contact TTY: 711". Only the rows have the title, which the page prints above the article.
- The blocks and their headings are those of the held page. Only the amounts and their dates changed, and "Each Additional Member" became "Each additional person".
- Against the federal memo of August 21, 2026: the highest allotments for 1 to 8 persons, $225 for each further person and the smallest allotment of $25 are the same.

## Differences and doubts

- The page doesn't say that the smallest allotment is for one and two persons only. The federal memo does.
- The page gives no upper end for households of 18 or more persons. The federal memo gives $3,887.
- The reader writes a table as one line. Each size stands right before its own amount.
- `check.py` couldn't compare two selected scopes for double paths, because they aren't in the local cache and their manifests name no documents: `us-dc/guidance/2026-11-24-ui-benefits-guidance-dc` and `us-dc/guidance/2026-12-20-ui-tier1-gaps-guidance-dc`. Both hold unemployment documents.

## Not taken

Nothing.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-25-dhs-snap-monthly-benefit --manifest manifests/us-dc-dhs-snap-monthly-benefit.yaml
```

Provisions sha256 `09da02a45851e7ef8ba1d2acd6b34fa3f5337d4f65600fee8a7704bf65b4f340`, inventory `21e4a9984fe55fb76054d7ce8db9114b1b11a558cf7710496cc17faaaa44b976`, coverage `f95f766cfadf2d537c8b0576b0ff99f62378d11ac48deae0f5e6b561180a5952`.
