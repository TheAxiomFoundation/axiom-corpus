# Kansas Citizens' Utility Ratepayer Board: sheet on the Lifeline Program

Date: 2026-12-25. Scope: `us-ks/guidance/2026-12-25-curb-lifeline` (2 rows). New document only.

## Source

[Lifeline Program/Affordable Connectivity Program](https://www.curb.kansas.gov/Lifeline_Program_Affordable%20Connectivity%20Program%202023_02232023.pdf),
one page, 138,302 bytes, SHA-256 `ec47ff38b85f64b390c2a4ac42dc12458e25a7292ea56bc0e1533cbeb980e857`, Last-Modified 2026-01-20.
Path: `us-ks/guidance/curb/lifeline-program-affordable-connectivity-program`. Downloaded 2026-12-25 with a plain client named
axiom-corpus. HTTP 200.

The sheet prints no date and no issuer. Both tables are headed 2022, and the file says that it was made on 2023-02-23.
`expression_date` is the day of the capture, with a note.

## What it is good for

It is an old summary. It prints the state discount for voice service ($7.77 a month), the federal one ($5.25) and both together
($17.02 with $9.25). The order of the Kansas Corporation Commission that sets $7.77 is still to be found; a rule should cite that
order. The income table is that of 2022 (135% of the poverty line: 1 person $18,347).

## Reading

One page row, 463 words, the same as in two other readings of the file. The board's own slip, kept as printed: the 200% limit for 5
persons is $69,940, where its other lines lead to $64,940.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-25-curb-lifeline --manifest manifests/us-ks-guidance-curb-lifeline.yaml
```
