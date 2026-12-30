# South Dakota: sections 1600 and 1610 of the SNAP manual of December 2026

Date: 2026-12-27. Scope: `us-sd/manual/2026-12-27-snap-manual-sections-1600-1610` (3 rows: 1 document without text, 2 with text). No row is carried, and no held path changes.

**Why a scope of its own.** The scope with the other sections of this edition, `us-sd/manual/2026-12-26-snap-fy2027-state-documents`, leaves these two out, because a chart is printed inside a sentence of 1600. Its run note says that they come back with the next edition; they are here already.

## Source

| Address | Downloaded | Bytes | SHA-256 |
| --- | --- | --: | --- |
| <https://dss.sd.gov/docs/economicassistance/snap/snapmanual.pdf> | 2026-12-26T16:05:27Z | 2,823,979 | `7a3c2629e073c84172a0daecc302b95b172487b9943360e7dcd4135bd2b22c76` |

It is the file of the other sections too. It wasn't asked for again.

## Rows

Under `us-sd/manual/dss/snap-policy-procedure-manual--sections-2026-12`, both on page 30 of the file (printed number 29):

| Row | Title | Characters | SHA-256 of the text |
| --- | --- | --: | --- |
| `/1600` | CASE FILES | 311 | `c826d7e8d27d624926c72f15e09027806644c8a16305598aad6de5343f345e45` |
| `/1610` | CASE FILE ORDER AND CONTENTS | 1,633 | `f857908bfe4f9a7c2dd0dfc323bf607fc36483354f7275a8f47ea9c938d16580` |

- `sections-2026-12` is another cut of the edition of December 2026, not another edition. `edition-2026-12` stands in the path of the document with the other sections, so it can't be used again. Texas has the same form (`us-tx/manual/2026-12-26-snap-handbook-sections`).
- The record for Git stands in `tests/fixtures/new_documents`, because the test of `new_editions` knows only marks named `edition-YYYY-MM`.

## The chart

**On the page** the chart with the columns Section, Title and Description stands inside the first sentence of 1600, after "supervisors and". The sentence goes on below the chart: "other personnel in location of documents."

**In the rows** it stands at the end of 1610. Three things speak for that:

- 1610 says "The scanned file has seven sections (see chart below)", and the chart has seven. Below the text of 1610 the page prints none.
- In our copies of May 27 and July 21, 2026 (`us-sd/manual/2026-05-27-sd-snap-manual` and `us-sd/manual/2026-07-21-sd-snap-manual`, page 30) the same chart is printed right under the heading of 1610.
- The file's own tags have the first sentence of 1600 in one paragraph and the chart as a table inside 1610, right under its heading.

The reader takes the text in the order in which the file stores it (no `sort_text`), so nothing had to be moved by hand: 1600 comes out with its sentence whole, then the text of 1610, then the chart. Each line of the chart is one paragraph; `paragraph_start_pattern` names the words of its first column.

## Day

NOT printed: the only date on the cover is 'December 2026', and these two sections print no day. December 26, 2026 is the day on which we saved this edition, the first day on which our own copy proves it. It isn't the day on which the words began: our copies of May 27 and July 21, 2026, both of earlier editions, have the same words in both sections and in the chart. Every row of the scope with the other sections has the same day.

## Left out

Left out: the page number, 'Page | 29', and above the heading of 1600 the end of section 1500. The end of section 1500 stands in the row `1500` of the scope with the other sections. Page 31 begins with section 1620.

## Comparison with the page

pdftotext of Poppler, a second program, gives every word with its place. Each of the page's 1,913 letters and signs falls in one part of the page and so in one row or in what is left out: 277 in `1600` and 1,431 in `1610`, headings included, 198 at the end of section 1500, 7 in the page number. A third program, Apple's PDFKit, gives 1,913 too, and each paragraph of the rows stands unbroken in its text. Each row has the words of each of its parts in the printed order, the chart cell by cell. The page was read as a picture beside the rows.

## Kept as printed

"how information should be files and scanned into File Director" in 1600. In the chart no comma stands in "DCS support documents Protective Payee/Vendor", and no full stop after "MAGI calculator documents".

## Counters

No path ends in `/page-N` or `/block-N`; the counters in `schema/citation-path.v1.json` stay.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-snap-manual-sections-1600-1610 \
  --manifest manifests/us-sd-manual-snap-manual-sections-1600-1610.yaml
```

Provisions sha256 `0d1e1a573005dc824e2d8d6e7fa5c68fbff5711c10f67f1d5e91504ee19474ca`, inventory `337de1f245ecf15e5aef85ea2e42115772ac03282ac168c60bcff6e8a572ea8c`, coverage `b046f638c453919e0a922c09a33755df21db040228c7a50f3b2f9fa1847abf43`.
