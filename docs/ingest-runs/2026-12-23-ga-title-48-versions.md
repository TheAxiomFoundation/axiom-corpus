# Georgia Code title 48: the later text of nine sections that are printed twice

Date: 2026-12-23 (America/New_York). Branch `claude/ga-title-48-versions`, cut from `main` 8cb726ce1.

The retained release 86 file of O.C.G.A. title 48 (November 2022) prints nine sections in two versions: first
"[Effective until DATE. See note.]", then "[Effective DATE. See note.]". The `cic-odt` reader kept the first version
and dropped the second without a message.

The reader now puts the later version at a path of its own, `SECTION--effective-YYYY-MM-DD`, as the
[Idaho chapter 30 scope](2026-09-27-id-title-63-chapter-30-concurrent-versions.md) does. It does so only for a pair
with one and the same day. Any other section that is printed again is an error in the run report. Coverage does
not show it, so `extract-cic-state-odt` fails on an error too.

## Scope

| scope | rows | coverage |
| --- | ---: | --- |
| `us-ga/statute/2026-12-23-ga-ocga-title-48-release86-versions-us-ga-title-48` | 1,329 | complete, 1,329 / 1,329 |

It holds the 1,320 rows of `2026-07-21-ga-ocga-title-48-release86-us-ga-title-48` and nine new rows:

| section | variant |
| --- | --- |
| 48-5-311 | `effective-2023-07-01` |
| 48-7-20, 48-7-26, 48-7-27, 48-8-3 | `effective-2024-01-01` |
| 48-7-29.16, 48-7-29.20 | `effective-2023-01-01` |
| 48-13-131, 48-13-141 | `effective-2022-07-01` |

Rebuild: put the retained file (sha256 `bc15945b…`) at `data/statutes/us-ga/release86.2022.11/` and run
`axiom-corpus-ingest extract-state-statutes --base data/corpus --manifest manifests/us-ga-ocga-title-48-release86-versions.yaml`.
Nothing was downloaded.

## Checks

- The 1,320 old rows differ only in `version` and `source_path`. Order, ids, bodies and parents are equal.
- No other scope in the corpus uses a `cic-odt` file. In this file no other section is printed twice.
- The nine new rows have `status: future_or_conditional`, as in the other state readers. This says how the file prints
  them, not whether the day has come since.
- A separate parser gives the same words for each of the nine new bodies, apart from the labels "Text", "History" and "Annotations".

## Limits

This is still the code as printed in November 2022, not the current code. Acts of 2023 and later changed some of these
sections: the "effective January 1, 2024" text of §§ 48-7-26 and 48-7-27 must be read with the session laws.
The plain rows of the nine sections hold text that has ended. Their headings say so.

The reader leaves out the editorial notes that follow a chapter or article heading, as before.

One difference matters for a landed rule: § 48-7-27(a)(5)(E)(i) limits earned income in retirement income to $4,000
in the first version and to $5,000 in the version effective January 1, 2024.

No release selector uses this scope yet.
