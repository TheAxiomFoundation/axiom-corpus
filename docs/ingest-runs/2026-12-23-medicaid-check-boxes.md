# Medicaid state plans of nine states: the marked choices

The Medicaid state plan amendments are forms with a box or a round button before each option. The rows
held every option and not the choice. This run reads the nine Medicaid scopes that the newest US
selector (`us-rulespec-2026-12-24-trust-income-tax-sources`) has, from their retained files. It
downloads nothing. The method is that of `docs/ingest-runs/2026-12-23-chip-check-boxes.md`.

## Scopes

Every new version is `2026-09-13-medicaid-state-plan-r2026-12-23-check-boxes`. The name drops the
suffixes of the version that it is built on, as for CHIP. The new version has the changes of both.

| Scope | Built on | Rows | Rows with marks | `[x]` | `[ ]` | `[?]` | Rows with `[?]` | Pages not read |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `us-al/policy` | B | 461 | 21 | 33 | 69 | 0 | 0 | 129 |
| `us-fl/policy` | A | 557 | 19 | 18 | 161 | 44 | 9 | 200 |
| `us-ga/policy` | A | 538 | 14 | 22 | 85 | 28 | 5 | 218 |
| `us-ms/policy` | B | 595 | 7 | 30 | 57 | 0 | 0 | 209 |
| `us-nh/policy` | B | 1,268 | 90 | 220 | 385 | 22 | 6 | 603 |
| `us-nv/policy` | B | 999 | 68 | 153 | 274 | 19 | 4 | 329 |
| `us-sc/policy` | A | 575 | 9 | 45 | 32 | 0 | 0 | 143 |
| `us-wi/policy` | B | 1,294 | 278 | 787 | 1,138 | 233 | 61 | 248 |
| `us-wy/policy` | B | 415 | 23 | 81 | 182 | 0 | 0 | 145 |
| All | | 6,702 | 529 | 1,389 | 2,383 | 346 | 85 | 2,224 |

- A: `2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots`, which is merged.
- B: `2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots-r2026-12-23-pdf-text`, from #1151, which
  is not merged. This branch contains a merge of the branch of #1151.
- More than half of the 4,087 pages are pictures. Their choices are still not in the text.

The scope `us/policy/2026-10-06-w6-federal-cms-state-plans` also has Medicaid and section 1115 documents
with boxes. They are not in this run, because the open pull requests #1109 and #1110 build that scope
again. Their rows stay on the hold list: Georgia 18-0004 and 19-0010, Rhode Island 22-0024 and the
Healthy Indiana approval of 2023-03-21. The reader also finds boxes in Montana 24-0002, where check marks
are drawn over typed `☐`, and in the Arkansas Works approval of 2018. The scopes of the other states are
in no release and need a later run.

## What changes

- The manifests ask for `pdf_check_boxes` and list the pages that the reader can not read in
  `pdf_check_boxes_unread_pages`.
- Without the marks, every body is equal to the body of the version that it is built on. Citation
  paths, retained files and metadata are the same, but for `metadata.source_note` on 162 rows.
  `scripts/repro/medicaid_check_box_successors.py` stops at any other difference. No row is added and no
  row goes away.
- 72 rows have a table with boxes in two or more columns. `metadata.source_note` says which column each
  mark of a line is, in the words of the head of the table.
- 90 pages that are not read have signs for a box in their own text, from OCR or from the text layer
  (`[x]`, `[ ]`, `□`). They are not marks of the reader and can be wrong: Georgia 24-0002 page 4 has `□`
  for boxes that are marked. `metadata.source_note` says so on each of these rows.

### Differences to the version that the releases hold

The releases hold `2026-09-13-medicaid-state-plan`. Beside the marks and the notes, the new versions have
these differences. All come from the versions that they are built on; none comes from this run.

- `-r2026-10-13-hollow-roots` divides the index pages of the amendments into blocks (2,250 rows more,
  26 index blocks with other text) and reads 56 pages again (50 with other letters, 4 with other spaces, 2
  with another order).
- `-r2026-12-23-pdf-text` replaces six rows, each one binary block, by the 60 pages of the PDF: Alabama
  21-0009, Mississippi 21-0016, New Hampshire 21-0026, Nevada 21-0015, Wisconsin 16-0014 and Wyoming
  21-0009.

## How each new class of box is decided

The classes of the CHIP run stay. These are new. Each was decided from page images, and each has a test
that fails when its rule is off.

- **Round buttons of the online forms** (Wisconsin 23-0005 page 9): a light grey ground with no dot is
  empty; a grey dot, or a ring with a wide line, is marked. Buttons that are small shaded pictures are
  read by the shade of their middle.
- **Boxes alone in table cells**: each mark goes to the label of its line, from left to right.
- **A white shape over a box**: `[?]`. The page shows an empty box, but a mark can be under the shape.
  This is most of the `[?]` (79 of 85 rows): forms that were printed from the online system.
- **A mark beside its box** (Florida 19-0006 page 3): `[?]`.
- **Signs of a font**: U+F0FE, U+F053, U+F0A3, U+F0A1, U+F0A4, U+F06C and U+F0FC, proved from the page
  images for each font. A filled disc or a check mark counts only on a page that also has an empty box
  of a sign font. Without one it is a bullet.
- **Signs with no name in the file** (U+FFFD): decided by the shape. Four sides are a box, a ring is a
  button, and three sides are a box that the check mark leaves.
- **Turned pages, boxes cut into strips of a picture, options that start with "a." or "iv."**: read like
  others.
- **No box**: comment buttons, arrows, empty cells of a ruled table, shapes in the colour of the page, a
  square before a number, words that are not printed.
- **A text layer with 10 % or more characters that can not be read**: the page is not read.

## Pages that are not read

2,224 pages: 2,222 with a row and two without (Wisconsin 24-0010 page 48 and 24-0007 page 9; OCR finds no
text on them).

- 1,868 are pictures of a page.
- 297 have their text drawn as shapes, with no text layer.
- 33 have a box with no text beside it: Florida 13-0015-mm1 page 4, New Hampshire 18-002 page 39, Nevada
  20-0004 page 21 and 28 pages of 14-0002, Wisconsin 13-025-mm5 page 6 and Wyoming 22-0004 page 9.
- 26 have a text layer that can not be read (all Wisconsin 21-0012).

A listed page keeps its old text. Read the choice from the page image.

## Second look

`scripts/repro/check_box_second_look.py` searches the picture of each page that is read for squares and
shares no code with the reader. `scripts/repro/medicaid_looked_at_squares.json` has the place of each square
that is no box of the reader: 3,277 squares. The build stops at a square that is not within 3 points of a
listed one. For CHIP only the number for each page is compared. Each of the 3,277 squares was looked at
on an image. None is a missed box; they are letters, logos, icons, table cells and lines.

The limits are those of the CHIP run: the second look does not see most round buttons and light boxes.
A box of this kind that the reader misses too would not be found.

## Checks

- The reader changed, so the 49 SNAP E&T plans and the documents with check boxes of the six CHIP
  scopes were read again: no difference. No CHIP page would become better.
- No release selector changes. No irregular citation path is added, so the ratchet stays.
- The 96 pages with boxes and no row of the text loss review are all in Vermont, so none is in this run.
- No module of `rulespec-us` (`origin/main` at `53c59de53`) cites a row of these scopes. The search had the
  prefixes `policy/cms/medicaid-state-plan` and `policy/cms/medicaid-spa`, the source addresses of the
  documents and the numbers of the 272 amendments.

## Limits of the sources

- **Text that can not be read, from before this run.** 306 rows of 31 documents have 10 % or more
  characters that can not be read (318 rows in the releases). Among them are Alabama 20-0004, 20-0012, 21-0005
  and 25-0009, Mississippi 19-0018, Nevada 20-0009 and Wisconsin 21-0012. On 28 pages of Nevada 14-0002 the
  text is drawn as shapes, and the rows have only the foot of the page. They need OCR in a run of their own.
- Check mark signs on New Hampshire 18-002 pages 25, 27 and 28 have no empty box on the page and get no mark.
- Typed `☐`, `□`, `☑`, `☒` and `✓` in normal fonts stay as they are. On the pages that are read, each typed box
  that the page shows agrees with its picture.
