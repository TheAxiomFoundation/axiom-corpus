# South Carolina: Section 7.3 (3) of the SNAP policy manual, Volume 73, sponsored non-citizens, whole in one row

Date: 2026-12-27. Scope: `us-sc/manual/2026-12-27-snap-manual-section-7-3-sponsored` (2 rows: 1 document without text, 1 with text). Pages that are held already, cut another way. No row is carried, and no held path changes.

**Why again.** `us-sc/manual/2026-12-26-snap-fy2027-state-documents` holds the document one row a page. Section 7.3 (3) runs over four page breaks, and three of them cut a sentence. No page row holds the sentence "If the same sponsor is responsible for the entire household, the entire household is ineligible until such time as ...": its condition is the end of page 88, its consequence the beginning of page 89. Here the section is one row. The page rows stay as they are.

## Source

| Address | Downloaded | Bytes | SHA-256 |
| --- | --- | --: | --- |
| <https://dss.sc.gov/media/llodk0kb/snap-manual-volume-73.pdf> | 2026-12-26T17:14:02Z | 4,579,411 | `d5634662dd06a7c7e9ed4fd04ca0ab0a42b21a637818b532c7894d0e82604033` |

It is the file of `us-sc/manual/2026-12-26-snap-fy2027-state-documents`. It wasn't asked for again.

## Form

- `sections-2026-10` is another cut of the edition of October 2026, not another edition, so the mark isn't `edition-2026-10`, which the page rows have. The same was done for Texas (`us-tx/manual/2026-12-26-snap-handbook-sections`). The record for Git stands in `tests/fixtures/new_documents`, because the test of `new_editions` knows only marks named `edition-YYYY-MM`.
- The point of the section number is a hyphen in the path.
- The row is paragraph (3) of Section 7.3. Section 7.3 is Citizenship and Non-Citizen Status and runs from page 78 to 89; its paragraphs (1) and (2) stay in the page rows alone.
- The document is `.../snap-policy-manual--sections-2026-10/chapter-7/7-3`. There is no row at `chapter-7`, so other sections of the chapter can be stored beside this one later without touching it.
- The four titles without a number inside (3), "Deeming of sponsor’s income and resources", "Deeming of a sponsor’s income and resources does not apply to:", "Eligible sponsored non-citizen’s responsibilities" and "Awaiting verification", are paragraphs of the text.
- Paragraphs follow the gaps on the page, and every list item begins one. Where a page ends, no gap can be seen; there a new paragraph begins if the page before ended a sentence. Two exceptions, both on page 86: the sentence "The monthly income of the sponsor ... reduced by: (A) ...; and (B) ..." stays in one paragraph, so that the whole calculation can be quoted; and the gap before "I–864 or I–864A)", inside that sentence, is no paragraph.
- `page_start` and `page_end` name the pages of the row; `page_rows` names the page rows, with the part that stands here for pages 85 and 89.

## Rows

Under `us-sc/manual/dss/snap-policy-manual--sections-2026-10/chapter-7/7-3`:

| Row | Section | Pages | Characters | SHA-256 of the text |
| --- | --- | --- | --: | --- |
| `/3` | 7.3 (3) Households containing sponsored non-citizens members | 85 to 89 | 9,673 | `83cf1b28624bca81c99a56edaf8dcd2e6480660cb0142d56b2de37298db9753a` |

## Day

NOT printed in Section 7.3 (3). We take October 1, 2026 as the day of the edition: page 1 prints 'Vol 73 OCTOBER 2026', without a day, and the change log prints 'effective October 1, 2026' on pages 444 and 445 for sections of other chapters. Under Volumes 70 to 73 the log doesn't name Section 7.3. The words of 7.3 (3) are those of the held Volume 69, January 2026, so they were in the manual before that day.

`effective_start` is 2026-10-01 on every row, as on the page rows.

## Left out

Left out: on each of the five pages 85 to 89 the running head "SNAP MANUAL" and the page number at the foot; on page 85 the text above "(3) Households containing sponsored non-citizens members"; on page 89 the text from "7.4 STUDENTS" on. Nothing else: the signed page rows, joined without these words, have the same letters and signs in the same order as the heading and the text here.

## Comparison with the file

pdftotext of Poppler, a second program, gives the same letters and signs in the same order as the row, once the left-out lines are taken away. All 5 pages were looked at as pictures beside the row. The manual's contents (page 7) print the same title and first page. The words are those of Volume 69, January 2026 (`us-sc/manual/2026-05-27-sc-snap-manual`), without a difference.

## Kept as printed

'non-citizens members' in the heading; 'the income and resources of sponsor and'; 'under the provisions of this sections'; 'taking into account non-citizen’s own income'.

## Counters

No path ends in `/page-N` or `/block-N`; the counters in `schema/citation-path.v1.json` stay.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-snap-manual-section-7-3-sponsored \
  --manifest manifests/us-sc-manual-snap-manual-section-7-3-sponsored.yaml
```

Provisions sha256 `70bc039b4175abe5a616edbd8cafea55853e8dc36d884b04a381d27013e2a12b`, inventory `8d03fbc8722aad1866a615821b9f28e3c54998e2c97737bf63111a87355c4bd2`, coverage `8ca42e6f9d3e7003e09661015ce3216b8115c59a4c8e0359454c85638d1954b0`.
