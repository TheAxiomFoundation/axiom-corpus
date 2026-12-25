# Oklahoma: SNAP limits and allotments for declared disasters, October 2026

Date: 2026-12-25. Scope: `us-ok/policy/2026-12-25-okdhs-snap-disaster-limits` (2 rows). One new document. It stands beside the held edition of October 2025, which stays.

## Source

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| OKDHS Appendix C-3-A | <https://oklahoma.gov/content/dam/ok/en/okdhs/documents/searchcenter/okdhsformresults/c-3-a.pdf> | "10/1/2026" at the foot of the page | 2026-10-01 | 2026-11-30 | 209685 | `3f74b59aebc4cff1580311c5f07727fe66afd2b0a0c16018704a49ff4607f4f3` |

Downloaded 2026-12-25, 03:13 UTC, with a plain client named axiom-corpus, one request. HTTP 200. Refused or failed: none.

## Paths

`us-ok/policy/okdhs/snap/appendix-c-3-a--edition-2026-10`, `/page-1`. Held edition: 10/1/2025, 1 page. No rule file cites it.

## Comparison with the document

- Words, by a second program (pdftotext): 92 in the file, 92 in the row. One page of one.
- Each size stands before its own income and allotment. The sentence above the table ("A household's take-home income …") and the foot line stand in another order in the row: the foot line after the title, the sentence at the end. The held row has the same order. The option `sort_text` wasn't used, because it would tear the label "Each additional person add:".
- Against the federal memo of August 21, 2026: the allotments are the same. Each income limit is the net income limit plus the standard deduction and the shelter maximum of the memo, such as $1,330 + $217 + $769 = $2,316 for one person and $2,750 + $229 + $769 = $3,748 for four.

## Differences and doubts

The file was made on November 25, 2026, though it prints 10/1/2026. An earlier October 2026 file may have stood at the same address.

## Not taken

Nothing.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-25-okdhs-snap-disaster-limits --manifest manifests/us-ok-okdhs-snap-disaster-limits.yaml
```

Provisions sha256 `2af4a5f34e50f0b63c27293eac9abf28a60cc50fe5daaca598731da9dd9a59c3`, inventory `fe71cabcb4a168e137b3c8997d89b1c7c8edbcec37c38f857dbd043ac95a77d3`, coverage `00a8bbb327c168b0115a417b8d159e5d3b4167534acfe8cc3f9d6eca5e7736d0`.
