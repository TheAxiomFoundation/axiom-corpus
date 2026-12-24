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
| `us-ga/policy` | A | 538 | 13 | 21 | 81 | 28 | 5 | 219 |
| `us-ms/policy` | B | 595 | 10 | 33 | 61 | 0 | 0 | 209 |
| `us-nh/policy` | B | 1,268 | 94 | 225 | 388 | 22 | 6 | 603 |
| `us-nv/policy` | B | 999 | 71 | 155 | 280 | 19 | 4 | 350 |
| `us-sc/policy` | A | 575 | 10 | 46 | 35 | 0 | 0 | 143 |
| `us-wi/policy` | B | 1,294 | 296 | 833 | 1,200 | 233 | 61 | 257 |
| `us-wy/policy` | B | 415 | 23 | 81 | 182 | 0 | 0 | 145 |
| All | | 6,702 | 557 | 1,445 | 2,457 | 346 | 85 | 2,255 |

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
  paths, retained files and metadata are the same, but for `metadata.source_note` on 427 rows.
  `scripts/repro/medicaid_check_box_successors.py` stops at any other difference. No row is added and no
  row goes away.
- 72 rows have a table with boxes in two or more columns. `metadata.source_note` says which column each
  mark of a line is, in the words of the head of the table.
- 226 rows of pages that are not read have signs for a box in their own text, from OCR or from the text
  layer (`[x]`, `[X]`, `[]`, `[ ]`, `□`, `■`). They are not marks of the reader and can be wrong: Georgia
  24-0002 page 4 has `□` for boxes that are marked. `metadata.source_note` says so on each of these rows.
- 166 rows of pages that are read have such signs too (`□`, `■`, `☐`, `☒`), in the most cases beside the
  marks of the reader. `metadata.source_note` says that only `[x]`, `[ ]` and `[?]` before an option are
  read from the drawing. 37 of these rows also have the note for a table.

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

The classes of the CHIP run stay. These are new. Each was decided from page images. 53 rules and limits of the
reader were switched off one at a time; a test failed for each. The second review switched off 65, also
older ones: 23 had no test that failed. Three of these change marks or unread pages here (the limit for a
ground that fills the box, the number of letters beside shapes, a sign that is printed two times) and have a
test now. The other 20 change nothing on the 557 pages with marks. One of them is gone since, and 19 have no
test of their own.

- **Round buttons of the online forms** (Wisconsin 23-0005 page 9): a light grey ground with no dot is
  empty; a grey dot, or a ring with a wide line, is marked. Buttons that are small shaded pictures are
  read by the shade of their middle.
- **Round buttons that are one filled ring** (Wisconsin 19-0011 page 8, Mississippi 19-0009 page 5): the
  ring is one grey shape with an outer and an inner circle, and the dot is a second shape. A ring
  without a dot is empty, with a dot it is marked, and with less darkness than a dot it is `[?]`. 143
  buttons on 42 pages of 7 documents. In a narrow column the option can stand under its button.
- **Boxes alone in table cells**: each mark goes to the label of its line, from left to right.
- **A white shape over a box**: `[?]`. The page shows an empty box, but a mark can be under the shape.
  This is most of the `[?]` (79 of 85 rows): forms that were printed from the online system.
- **A mark beside its box** (Florida 19-0006 page 3): `[?]`. A cross on the side of an empty box, with less
  than 60 % of its area in the box, is `[?]` too; no page here has one.
- **A check mark without a width** (Wisconsin 19-0011, both documents): the text layer has the sign U+E008 in
  the box, and PyMuPDF starts the first word of the option at the place of the sign. The reader takes the place
  of the first printed letter, so the mark stands before the whole option.
- **Signs of a font**: the meaning of a character depends on its font. In Wingdings U+F078, U+F0FE and
  U+F0A4 are marked, and U+F06F, U+F0A8 and U+F0A1 are empty; in Wingdings 2 U+F053 is marked and U+F0A3
  is empty. In another font, for example Symbol, they are letters. Each was proved from page images.
- **A check mark or a disc of Wingdings** (U+F0FC, U+F06C) is a bullet. It is a mark only when it stands on
  a grey field of its own or alone in a cell of a table, and the document has empty boxes or buttons of
  the same font. So the check marks of New Hampshire 18-002 pages 25, 27 and 28 are marks. A disc in a white
  cell is `[?]`.
- **Signs with no name in the file** (U+FFFD): decided by the shape. Four sides are a box, a ring is a
  button, and three sides are a box that the check mark leaves.
- **Turned pages, boxes cut into strips of a picture, options that start with "a." or "iv."**: read like
  others.
- **No box**: comment buttons, arrows, empty cells of a ruled table, shapes in the colour of the page, a
  square before a number, words that are not printed.
- **A text layer with 10 % or more characters that can not be read**: the page is not read.
- **A page whose text is drawn as shapes**: the page is not read, also when it has a printed foot.
- **An option in letters that the file does not name**: the page is not read, because a mark before a
  text that nobody can read does not say what was chosen.

## Pages that are not read

2,255 pages: 2,253 with a row and two without (Wisconsin 24-0010 page 48 and 24-0007 page 9; OCR finds no
text on them).

- 1,868 are pictures of a page. Two of them have their text from OCR.
- 297 have their text drawn as shapes, with no text layer.
- 82 have their text drawn as shapes, and the text layer has only the foot or the head of the page: 49 pages
  of Nevada 14-0002 (9 to 57) and 33 pages of Wisconsin 21-0012.
- 5 have a box with no text beside it: Florida 13-0015-mm1 page 4, New Hampshire 18-002 page 39, Nevada
  20-0004 page 21, Wisconsin 13-025-mm5 page 6 and Wyoming 22-0004 page 9.
- 3 have an option in letters that the file does not name: Georgia 25-0001 page 11, Wisconsin 23-0007 page 3
  and 23-0011 page 3.

A listed page keeps its old text. Read the choice from the page image.

## Second look

`scripts/repro/check_box_second_look.py` searches the picture of each page that is read, for squares and for
round buttons. It shares no code with the reader. `scripts/repro/medicaid_looked_at_squares.json` and
`scripts/repro/medicaid_looked_at_rings.json` have the place of each square and ring that is no box of the
reader: 2,708 squares and 72 rings. The build stops at a place that is not within 3 points of a
listed one. For CHIP only the number of squares for each page is
compared. Each listed place was looked at on an image. None is a missed box; they are letters, logos, a
seal, icons, table cells and lines.

The ring search finds each of the 143 buttons that are one filled ring. In the first version of this run
the reader dropped them and nothing said so. A light box that is neither a square with a dark line nor a
closed ring can still be lost by both.

## Checks

- The reader changed, so the 49 SNAP E&T plans and the documents with check boxes of the six CHIP
  scopes were read again, 14,273 pages: no difference.
- The first version of this run and this one were compared row by row. 45 rows have 147 new marks (61 `[x]`,
  86 `[ ]`), and each new mark was looked at on the page image. No mark of a page that is read
  changed. Three rows have no marks now (5 `[x]`, 12 `[ ]`), because the text of their options is in wrong
  letters: Georgia 25-0001 page 11, Wisconsin 23-0007 page 3 and 23-0011 page 3.
- A second blind read (41 new images, 215 options) had the state of the reader for each option. An independent
  review looked at each `[x]` and `[ ]` and found no wrong state and no missing mark. Both found one fault, and a
  check of all pages then gave its size: 34 marks on 18 rows of Wisconsin 19-0011 stood after the first word
  of their option ("All [x] Indian Health Programs"). They stand before it now. No state changed.
- No release selector changes. No irregular citation path is added, so the ratchet stays.
- The 96 pages with boxes and no row of the text loss review are all in Vermont, so none is in this run.
- No module of `rulespec-us` (`origin/main` at `53c59de53`) cites a row of these scopes. The search had the
  prefixes `policy/cms/medicaid-state-plan` and `policy/cms/medicaid-spa`, the source addresses of the
  documents and the numbers of the 272 amendments.

## Limits of the sources

- **Text that was lost before this run.** All 4,085 page rows were compared with OCR of the page image.
  433 rows need OCR, and 33 more have wrong letters only in a date or a stamp. The classes are:
  - 318 rows with 10 % or more characters that can not be read (U+FFFD or control characters). Six of them
    are binary blocks of the version before, which have no row here.
  - 71 rows without the text of the page: the row has less than a third of the words that OCR reads.
  - 44 rows with wrong letters from a bad font map: 10 or more control characters, or fewer than 70 % of the
    words of OCR are in the row.

  This run does not repair them; OCR successors are a task of their own. 385 of the rows are on
  pages that are not read for boxes either. The other 42 pages were looked at: 6 have marks, and the text of
  their options is right; 36 have no box. Some of these, for example Alabama 20-0007 pages 5 to 13, are forms with a choice that is typed
  on a line (`__X__`), and the text beside it is lost.
- A single joined letter ("fi") that the file does not name is common and does not stop the reader.
- Typed `☐`, `□`, `☑`, `☒` and `✓` in normal fonts stay as they are. On the pages that are read, each typed box
  that the page shows agrees with its picture.
