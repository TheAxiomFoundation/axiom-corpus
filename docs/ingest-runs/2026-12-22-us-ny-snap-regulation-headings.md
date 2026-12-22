# 18 NYCRR 385 and 387: paragraph headings that are not titles

Date: 2026-12-22
Branch `claude/nycrr-headings`, stacked on `claude/pl-119-21-enacted-date` (axiom-corpus#1108).

`extract-nycrr` gave each paragraph below a section its own first sentence as `heading`, cut at 240
characters. The body holds that sentence too, so no text is missing. But a reader that joins heading and
body gets the sentence twice, and 291 of the copies are 240 characters long, most of them cut.

This run changes the extractor and builds a heading-only successor of
`us-ny/regulation/2026-07-17-ny-snap-regulations`, the version the releases select. Its version is
`2026-07-17-ny-snap-regulations-r2026-12-22-headings`. No body, citation path or source byte changes. No
publisher traffic.

```bash
uv run --extra dev python scripts/repro/us_ny_snap_regulation_headings.py
```

## What changes

| Paragraph headings | Rows |
| --- | ---: |
| Kept: the source marks a title (`co_headtext`) | 95 |
| Kept: a title printed as plain text, picked by reading | 124 |
| Dropped: the first sentence of the body | 1,402 |
| Dropped: an empty string | 13 |
| All paragraph rows | 1,634 |

Headings of parts, sections and notes do not change.

**The titles picked by reading.** The publisher prints most paragraph titles as plain text, such as "(1)
Residency. An applicant must live ...". `TITLES` in the script lists them. A heading that starts in lower
case, ends in `;` or `,`, or has 130 characters or more was sorted by rule as rule text; the longer ones that
start in upper case and have no common verb were then read too. The other candidates were all read. A title names
text that follows it in the same unit. A line that is all the text of its unit is not a title, however short:
387.11(h)(3) and 387.25(g)(1) and (2) lose their heading for that reason. Where it was in doubt, the heading was dropped,
because the body holds the text.

**Four adopted clauses.** 387.12(f)(3)(v) and its (a), (b) and (c) come from a State Register notice. Their titles
are not in the body, so they stay.

## Limits

- The extractor now gives a heading only to a marked title. A new extraction of these parts would not have the 124
  titles picked by reading, nor the title of 387.12(f)(3)(v), until they are applied again.
- `us-ny/regulation/2026-09-14-income-tax-regulations` has the same defect. The current release does not select
  it, so it has no successor here.
- The released rows of the two "Notes" documents (385 and 387) have no body. This run does not repair that.

## Checks run

- `tests/test_us_ny_snap_regulation_headings.py`, `tests/test_corpus_nycrr.py` and
  `tests/test_metadata_successor.py` (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 40 passed. They compare every row
  with its predecessor and the build with the locked bytes.
- `moved_rows` of the successor against its predecessor: none.
- `guard-ingested`, `corpus verify --attest`, `content-check --check-baseline`, ruff and mypy: clean. The
  recorded content findings of the predecessor carry over: the bodies are the same.
- Not run: the guard carry dry run, and `validate-release` on a selector with the swap.

## Release limit

The guard carry compares row metadata whole, and every successor row gets new lineage keys. So it refuses each
module with a corpus attestation on this scope. On rulespec-us main 9d7e3ab8e, 12 modules cite these
parts and none has such an attestation. The dry run must confirm that before a release selects this
successor.
