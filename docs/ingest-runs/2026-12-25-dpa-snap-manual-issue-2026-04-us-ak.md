# Alaska: SNAP manual, issue 2026-04

Date: 2026-12-25. Scope: `us-ak/manual/2026-12-25-dpa-snap-manual-issue-2026-04` (4 rows). New documents only. The shelter page stands beside its held edition, issue 2025-03 (11/25), which stays.

## Sources

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| Transmittal 2026-04 | <http://dpaweb.hss.state.ak.us/manuals/fs/transmittals/previous_transmittals/2026-04_(10_26).htm> | "TRANSMITTAL NUMBER: 2026-04", "DATE: October 1, 2026" | 2026-10-01 | 2026-12-01 | 4290 | `309c2b5d767e9096e2f662086e7c5ed265ab5e15d6bee4ac31c9cbb30a83d735` |
| MS 602-4 E, Shelter Deduction | <http://dpaweb.hss.state.ak.us/manuals/fs/602/604-2_e.htm> | 2026-04 (10/26) | 2026-10-01 | 2026-12-01 | 41757 | `23284b576227afda444528a858ac38cb7e35abbaf29b39f3fff8ba78eee98be9` |

Downloaded 2026-12-25, 03:13 and 03:14 UTC, over http, with a plain client named axiom-corpus, one request each. HTTP 200. Refused or failed: none.

## Which pages the issue changed

The transmittal lists two: MS 602-4(E) and Addendum 4. Addendum 4 is in a scope of its own for fiscal year 2027, so it isn't here again.

## Paths

| Document | Path | Rows |
| --- | --- | --- |
| Transmittal | `us-ak/manual/dpa/snap/transmittals-previous-transmittals-2026-04-10-26`, `/block-1` | 2 |
| MS 602-4 E | `us-ak/manual/dpa/snap/602-604-2-e--edition-2026-10`, `/block-1` | 2 |

The transmittal's path is built like those of the held ones (such as `…-2026-01-04-26`) and names its issue, so it takes no edition part. "604-2" in the second path is the State's own file name for section 602-4 E. No rule file cites the held shelter page.

## Changes in MS 602-4 E against the held edition

- The sentence that listed "Home energy costs for home heating and/or electricity paid by the Heating Assistance Program or an energy assistance program administered by a Native organization" among the utility costs always allowed is gone. The State calls this "a correction to remove contradictory language": the held edition already limited these costs, in three other places, to households that include an aged or disabled individual.
- Homeless shelter deduction: $199 -> $206, in three places.
- A reference: "MS 604-3(E)(1)" -> "MS 604-3(E)(a)".

Every other word is the same.

## Comparison with the pages

Words and marks in order: transmittal 205 on the page and 178 in the rows, shelter page 3,206 and 3,165. Only the pages have their frame ("Click here to see this page in full context", "Previous Section", "Next Section", the issue line "2026-04 (10/26)") and the texts that open over abbreviations: LIHEAP, SUD, FNA, SPECAT, ECOS, EIS and DEMH. The held manifest's settings leave these out, and the held rows lack them too. The issue number stands in the manifest's `edition`. No other word is missing, and none stands twice.

## Differences and doubts

- The page gives the homeless shelter deduction as $206. The federal memo of August 21, 2026 gives $205.66.
- The transmittal says that the heating amount (SUD) for South Central went from $611 to $612. Addendum 4 already prints $612.
- The reader writes the table "Acceptable Verification" as one line. Each cost stands right before its own proof.

## Not taken

By the numbering, issues 2026-02 and 2026-03 came out between the last one held (2026-01, April 2026) and this one. The corpus holds neither, nor the pages that they changed. The list of 2026-04 doesn't name the new homeless shelter amount, so it likely came with one of them.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-25-dpa-snap-manual-issue-2026-04 --manifest manifests/us-ak-dpa-snap-manual-issue-2026-04.yaml
```

Provisions sha256 `a786bc3c6a892ec069fbe11099e330dd2227e37194b5f4db292e5e000a208860`, inventory `fab7ef78d793d6c2184782ea8c678d71dc4d7df9823b64a0b2466e2ce2c85a3a`, coverage `8320216734edf86a5fdd1a5f9799a50d49ff8fadd00d1238accee2aab6a464f6`.
