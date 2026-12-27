# Alaska: SNAP manual 605-6, 602-2 and transmittal 2026-03; Addendum 4 and 602-4 E by heading

Date: 2026-12-26. One scope, `us-ak/manual/2026-12-26-snap-first-program-pages`: five documents, 32 rows, 27 with text. No rows are carried, and no held row is replaced.

## Sources

All from `http://dpaweb.hss.state.ak.us/manuals/fs/`, over http: https doesn't answer.

| Document | Address | Printed issue | Last-Modified | Saved | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | --: | --- |
| 605-6 | `605/605-6.htm` | 2026-03 (09/26) | 2026-12-01 | 2026-12-26, 17:14:14 UTC | 30,775 | `eb41ff3810700f57d9f78b4454b52b815a213cda1fc0fd93dc1dfa43cf5ee1e8` |
| 602-2 | `602/602-2.htm` | 2026-03 (09/26) | 2026-12-01 | 2026-12-26, 17:14:39 UTC | 5,073 | `59afb523a7d69099fbb0bed445479f8918759474956e276243d791d18d16f032` |
| Transmittal 2026-03 | `transmittals/previous_transmittals/2026-03_(09_26).htm` | "DATE: September 1, 2026" | 2026-12-01 | 2026-12-26, 17:14:27 UTC | 9,226 | `3db7a607ad500dc7546eb229481add80b2a401d1501b8ef9415dfd2ec7866dfc` |
| Addendum 4 | `addenda/addendum_4.htm` | 2026-04 (10/26) | 2026-12-01 | 2026-12-25, 01:42:37 UTC | 138,372 | `a7cd6987b35696a8d53d89f7361fbcf1c41801d788871794cef03dbe12cb97f7` |
| 602-4 E | `602/604-2_e.htm` | 2026-04 (10/26) | 2026-12-01 | 2026-12-25, 03:14:02 UTC | 41,757 | `23284b576227afda444528a858ac38cb7e35abbaf29b39f3fff8ba78eee98be9` |

- The first three were one plain request each. A reading earlier the same day gave the same hashes.
- Addendum 4 and 602-4 E are the bytes that `us-ak/manual/2026-12-25-snap-fy2027-state-documents` and `us-ak/manual/2026-12-25-dpa-snap-manual-issue-2026-04` hold already. Nothing was requested.

## Rows and days

| Path under `us-ak/manual/dpa/snap/` | Rows with text | Start day | Printed |
| --- | --: | --- | --- |
| `605-605-6--edition-2026-10/`: `605-6`, `605-6-1`, `605-6-2`, `605-6-a` to `605-6-f` | 9 | 2026-10-01 | **Not on the page.** The transmittal of its issue says "yearly changes to the income and utility standards that take effect October 1, 2026" and names the section's $4,750 "due to the FFY 2027 COLA" |
| `602-602-2--edition-2026-10/block-1` | 1 | 2026-10-01 | **Not on the page.** The same |
| `transmittals-previous-transmittals-2026-03-09-26/block-1` | 1 | 2026-09-01 | "DATE: September 1, 2026", the date of the transmittal |
| `addenda-addendum-4--sections-2026-10/`: `addendum-4`, `resource-limits`, `income-limits-and-standard-deductions`, `other-deductions`, `maximum-and-minimum-allotments`, `income-deduction-history`, `regional-utility-standards`, `note` | 8 | 2026-10-01 | "EFFECTIVE OCTOBER 1, 2026 through SEPTEMBER 30, 2027", in the head of the page |
| `602-604-2-e--sections-2026-10/`: `602-4-e`, `602-4-e-1` to `602-4-e-7` | 8 | 2026-10-01 | **Not on the page.** The date of the transmittal of its issue, 2026-04: "DATE: October 1, 2026". The signed row of the whole page has the same day |

Every row has `effective_start`; what the page doesn't print stands in `expression_date_note`.

## Changes against the held copies

- 605-6 (held: issue 2025-04) and 602-2 (held: issue 2024-02): one word each, the resource limit for households with an elderly or disabled member, $4,500 -> $4,750. All other words are the same, so they are older than October 1, 2026.
- Addendum 4 and 602-4 E: the same letters as the signed rows of December 25, in the same order. Those have each page as one row; a rule can now cite one table or one part.
- `--sections-2026-10` marks another cut of the held `--edition-2026-10`. This mark is new; the grammar of `schema/citation-path.v1.md`, section 4.0, leaves the word after `--` to the reader. `canonical_citation_path` names the plain path, as in the held edition.
- The transmittal answers a question of the run note of issue 2026-04: the new homeless amount came with issue 2026-03. That note also says that the corpus lacks issue 2026-02; it is held, as `transmittals-2026-02-07-26`.

## Cut

- One row for each printed heading. Left out, as in the held rows: the head "SNAP - Alaska SNAP Manual", "Previous Section", "Next Section", the issue number at the foot (in `edition`), and the words that open on a click (in `popup_text_note` or `caveat`).
- Tables: each line of a table is a line of the row, the size or region first, then its amounts in the order of the heads. The signed rows have each table as one line.
- 605-6 and 602-2: the browser draws the numbers of the lists. They stand in `list_numbers_note`, not in the row. The State's style sheets aren't saved; the kind of number comes from the names of the lists (Decimal, LowerAlpha, LowerRoman) and agrees with the page's own reference "605-6(A)(1)(c)".

## Comparison with the pages

- Chrome printed the five pages from the saved files: the rows have the same letters, in the same order, with nothing left over but the foot. The 41 table lines were compared cell by cell.
- All amounts were read beside pictures of the pages. Addendum 4 equals USDA's memo for fiscal year 2027 (`us/guidance/usda/fns/snap-fy2027-cola`, pages 3, 5, 6, 7) in every amount that both print for Alaska: 130, 100 and 165 percent limits, allotments of the three areas, smallest allotments, standard deductions, shelter maximum, resource limits.
- The 200 percent limits are twice the 100 percent limits. No federal page prints them, nor the 30 utility standards.

## Differences and slips, kept as printed

- 602-4 E 6 prints $206 for the homeless; the memo has $205.66.
- Addendum 4: "+ $385" in the line "Additional Member" is the standard deduction for six or more persons, not an amount to add. "the Prince of Wales Census Areas".
- 605-6: "must be verified by the SNAP." (twice), "CE Describes", "CE aND BBCE", "ATAP aND SNAP", "The two person SNAP household of two", "from the SSI and wages", "12- month", "the households income". "PI" isn't spelled out.
- A blank can stand between an abbreviation and the mark after it ("SSI .", "(SPECAT )"): the reader leaves one where it takes out the words that open on a click. The page has none.

## Not taken

605-7, Permanent Fund Processing, is held since July as one row of 64,469 characters. A cut by its headings is still wanted. Issue 2026-05 of December 1, 2026 changes none of the pages here.

## Shared test and counter

The record stands in `tests/fixtures/new_documents`, because `tests/test_new_editions.py` takes only marks named `edition-YYYY-MM`. The counter `block_n` rises by 2 (602-2 and the transmittal); all others stay.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-26-snap-first-program-pages \
  --manifest manifests/us-ak-manual-snap-first-program-pages.yaml
```

Provisions sha256 `6914f19b6754549f42b3a55f61b26c5daffbc5ce63de1a7cc9f6bfcde8c1121d`, inventory `23fa702f5b43330e6e5b107632167b39134c92cbc3f13600aba6d3781531f1b1`, coverage `44f604a1ea2fed6fbb8dd0a837edce29e7276a6b57ea57ae33c1a1f359065af9`.
