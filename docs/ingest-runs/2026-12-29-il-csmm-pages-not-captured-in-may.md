# Illinois: 466 pages of the cash, SNAP and medical manual that no scope held

Date: 2026-12-29. Scope: `us-il/manual/2026-12-29-il-csmm-pages-not-captured-in-may` (466 documents, 1,248 rows, 782 blocks). New documents only: no citation path of the scope is in release `us-rulespec-2026-12-26-fourteen-states`.

## Why

`us-il/manual/2026-05-27-il-cash-snap-medical-manual-r2026-07-15-self-contained` followed the links of the State's contents pages. The contents page of Policy Manual chapter 03 (item 13090) lists only its main sections, and the pages of Workers' Action Guide chapter 27 were not followed. Other pages are newer than the capture of May 27, 2026.

| Group | Pages | Without text |
| --- | --: | --: |
| Policy Manual chapter 03 | 184 | 0 |
| Other chapters | 66 | 12 |
| Workers' Action Guide chapter 27 (codes of Form 552) | 216 | 13 |

PM 03-03-01 (item 13251) is not here: `us-il/manual/2026-10-12-w7-state-benefits-manual-il` holds it.

## How the list was made

On December 28, 2026 the contents pages of all chapters were read, then the side lists of the sections of PM 03 and WAG 27, and each page of chapters 01 to 24 that has only a Policy Manual page or only a Workers' Action Guide page. Every manual page linked there was looked at. A page that nothing there links to would not show. Pages that answered "Page Not Found" or "Page Inactive" are not taken.

## Download

curl with its default client name and with the certificate verified, one request at a time, 1.5 seconds between requests (robots.txt asks for 1). 2026-12-29 09:20:56 to 09:42:44 UTC, HTTP 200 for each page, no refusal. The time and the SHA-256 of each page are in its row metadata (`fetched_at`, `source_sha256`). The stored files are the bytes as served; the recipe reads them by `local_path`, because Python's requests cannot verify the certificate chain that the site sends.

## Dates

- `expression_date` is the day of the capture, with `expression_date_kind: capture`. It is not a start day.
- The page's own description field prints an edition, such as "07/24/2026 MR #26.19". It is kept as printed in `edition`. No page text calls it an effective or a revision day, so it is in no date field. 22 pages have none.
- One exception: item 180594 (WAG 25-03-09) prints "Effective: 10/01/2026" under its heading. Its two rows have that day in `expression_date` and `effective_start`.

## Comparison with the pages

A second HTML reader (Python's own parser) compared all letters and digits, in order, with the rows: 454 of 466 pages are equal. The other 12:

- 11 pages print a heading directly above another heading. The reader drops such a heading (12 in all). `metadata.caveat` names each one.
- Item 21425 has a link "BACK TO TOP" that is not in the rows.

Two pages (21248, 21446) print text outside every paragraph tag; `html_text_selector` keeps it.

## Limits

- Each table is one line of text. Where a page has empty table cells, the place in the line does not always tie a value to its column. `metadata.caveat` says so.
- The site marks new, revised and deleted text with small pictures. The rows hold no pictures. Three pages (21234, 21353, 48612) have a picture "Stop, the following policy is not active" at code 29, disaster SNAP. Their `caveat` says so.
- Item 180594 links to a PDF with the benefits by net income. The PDF is not held.
- PM 03-04-04 and PM 03-01-04-c print "HBIA Program Obsoleted July 1, 2025".
- 25 pages are titles without text, most of them "Reserved".

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-29-il-csmm-pages-not-captured-in-may \
  --manifest manifests/us-il-csmm-pages-not-captured-in-may.yaml
```

Provisions sha256 `06f8a5eaba5072bfff40ca8ad909578045cc148e5441bab0f58e30921c0f027e`, inventory `f834011bbe1ea02f79997f7041db2b288105c218caf6e236a069e015beef6be6`, coverage `957c5790f6ed11aaa3e51fa3a419b5f681459d4ed1b7021f4e2f2445490d5758`.
