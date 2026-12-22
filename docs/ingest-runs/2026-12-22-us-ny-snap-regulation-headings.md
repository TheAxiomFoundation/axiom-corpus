# 18 NYCRR 385 and 387: paragraph headings that are not titles

Date: 2026-12-22
Branch `claude/nycrr-headings`, stacked on `claude/pl-119-21-enacted-date` (axiom-corpus#1108).

`extract-nycrr` gave each paragraph below a section its own first sentence as `heading`, cut at 240
characters. The body holds that sentence too, so no text is missing. But a reader that joins heading and
body gets the sentence twice, and 291 of the copies are 240 characters long, nearly all of them cut.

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
| Kept: the source marks a title (`co_headtext`) | 92 |
| Kept: a title printed as plain text, picked by reading | 135 |
| Shortened to the title before a colon: 387.24(j)(2) and (3) | 2 |
| Dropped: the first sentence of the body | 1,389 |
| Dropped: an empty string | 16 |
| All paragraph rows | 1,634 |

Headings of parts, sections and notes do not change.

**The titles picked by reading.** The publisher prints most paragraph titles as plain text, such as "(1)
Residency. An applicant must live ...". `TITLES` in the script lists them. The first pass sorted by rule: a
heading that starts in lower case, ends in `;` or `,`, or has 130 characters or more was rule text, and the
rest was read. An independent review found that this rule skipped 8 titles. So the skipped headings were
listed again and read: those in lower case up to 120 characters, and those of 130 to 238 characters that fill
their line, in both cases where text follows. The remaining ones were not read again.

A title names text that follows it in the same unit. A line that is all the text of its unit is not a title,
however short: 387.11(h)(3) and 387.25(g)(1) and (2) lose their heading for that reason. In doubt, the heading
was dropped, because the body holds the text.

**An adopted clause.** 387.12(f)(3)(v) comes from a State Register notice. Its title, "Standard allowances.", is
not in its body, so it stays. The titles of its (a), (b) and (c) stay too.

## Limits

- The extractor now gives a heading only to a marked title. A new extraction of these parts would not have the 137
  titles picked by reading until they are applied again.
- `us-ny/regulation/2026-09-14-income-tax-regulations` has the same defect. The current release does not select
  it, so it has no successor here.
- The released rows of the two "Notes" documents (385 and 387) have no body. An earlier successor of the same
  scope, `2026-07-17-ny-snap-regulations-r2026-10-13-hollow-roots`, holds that text (the statutory authority),
  and the 2026-12 releases do not select it. This run starts from the released version, so it does not have that
  text. A release can select only one of the two: take this one, because the headings affect every paragraph. A
  later version can hold both.

## Checks run

- `tests/test_us_ny_snap_regulation_headings.py`, `tests/test_corpus_nycrr.py` and
  `tests/test_metadata_successor.py` (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 41 passed. They compare every row
  with its predecessor and the build with the locked bytes.
- `moved_rows` of the successor against its predecessor: none.
- `guard-ingested`, `corpus verify --attest`, `content-check --check-baseline`, ruff and mypy: clean. The
  two recorded content findings of the predecessor (the Notes rows) carry over, and `387/refs` stays a
  reviewed empty node.
- Guard carry dry run on a local test release (verifier axiom-encode 207f6e06), with this scope in place of its
  predecessor in the 2026-12-23 release: 0 new refusals. The validation fingerprints of the 12 modules that cite
  these parts do not change.
- Not run: `validate-release` on a selector with the swap.

## Release limit

The guard carry compares row metadata whole, and every successor row gets new lineage keys. So it refuses each
module with a corpus attestation on this scope. On rulespec-us main 9d7e3ab8e, 12 modules cite these
parts and none has such an attestation, and the dry run refuses none. Modules added after that commit need a new
dry run.

The dry run does not show if the text that an encoder reads changes. It does: a unit is read as heading plus
body, and the heading changes in 1,407 rows.
