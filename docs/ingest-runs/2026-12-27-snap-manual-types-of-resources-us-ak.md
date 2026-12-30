# Alaska: types of resources since September 2026, SNAP manual section 602-2 A, parts 1 and 2

Date: 2026-12-27. One scope, `us-ak/manual/2026-12-27-snap-manual-types-of-resources`: 1 document, 3 rows, 2 with text. No rows are carried, and no held row is replaced.

## Sources

Two pages from `http://dpaweb.hss.state.ak.us/manuals/fs/`, over http, one plain request each on December 27, 2026 (UTC). The server says that both were last changed on December 1, 2026.

| Page | Bytes | SHA-256 | Rows |
| --- | --: | --- | --- |
| `602/602-2_a.htm` | 14,533 | `a2505d0669169c2f7f4bd0cb23e45788d17c7ac99d1393cee845c57edd3c6714` | two rows |
| `602/602-1_g.htm` | 31,502 | `0e40ea2b2ba7b71b55612d1294b54cfa36739ec387d2709cc7434769b6132069` | none, see below |

## What changed

- **602-2 A** bears issue 2026-03 (09/26); the held page bears 2022-02 (09/22). Part 1 now lists "virtual currency/cryptocurrency that can be readily exchanged for cash (Ex: Bitcoin)" among the liquid resources and writes "crowdfunding" with a small letter. Part 2 no longer lists virtual currency among the non-liquid resources and ends that list with "and livestock". The transmittal of issue 2022-02, September 1, 2022, had announced nearly the same clarification, but the page of that issue kept virtual currency among the non-liquid resources. The opening and parts 3 and 4 are the same, letter for letter.
- **602-1 G** bears issue 2026-05 (12/26); the held page bears 2026-01 (04/26). Part 4, "Employment & Training Program Status", is gone. The opening and parts 1 to 3 are the same, letter for letter, so the held rows still give today's words and no new row is cut. The held row of the whole page still has part 4, which the State took out on December 1, 2026.
- Transmittal 2026-05 says that 602-1 G has new "language specifying that households must receive written and verbal notice". The page doesn't have it: neither "written" nor "verbal" stands in it.

## Rows and day

| Path under `us-ak/manual/dpa/snap/602-602-2-a--sections-2026-09/` | Letters | Start day |
| --- | --: | --- |
| `602-2-a-1` | 1,800 | 2026-09-01 |
| `602-2-a-2` | 808 | 2026-09-01 |

- The page prints no start day, only its issue. September 1, 2026 is the date of the transmittal of that issue, which names the section (`us-ak/manual/dpa/snap/transmittals-previous-transmittals-2026-03-09-26/block-1`). Transmittals 2026-04 and 2026-05 don't name it. Our own copies of May 27 and July 16, 2026 still have the old words.
- `--sections-2026-09` names the month of the issue. `canonical_citation_path` names the held path.

## Cut

- Only the two parts whose words changed. Left out, and named in the caveat: the opening and parts 3 and 4, which `us-ak/manual/dpa/snap/602-602-2-a/block-1` holds in the same words; the head of the site with its link, "Previous Section" and "Next Section", the issue at the foot (in `edition`), the words that open on a click, and the letters that the browser draws before the lines of lists (in `list_numbers_note`).

## Comparison

- A second reader (Python's own HTML parser) gives the same letters in the same order for the two parts. With these changes, the held parts give the new ones letter for letter. Chrome's print of the page has the same words.

## Counters

None rises. The record stands in `tests/fixtures/new_documents`, because `tests/test_new_editions.py` takes only marks named `edition-YYYY-MM`.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-snap-manual-types-of-resources \
  --manifest manifests/us-ak-manual-snap-types-of-resources.yaml
```

Provisions sha256 `f5c11b8b5d52d9af20c2680a823d32c9d1179c8880bc367cda1a7bc7c917e3c6`, inventory `9ce55a40885427e281c89a4e5f2ec258497922bcad99e9e9ba973f2dbd9e3e7b`, coverage `e6476e2f0c82e06d59b1f96fa320880f275314de9811f699f3b058b7412640f3`.
