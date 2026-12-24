# CHIP state plans: the marked choices

The CHIP state plans and their amendments are forms with a drawn box before each option. The
rows held every option and not the choice. This run reads the six CHIP scopes that the newest US
selector (`us-rulespec-2026-12-24-trust-income-tax-sources`) has, from their retained files. It
downloads nothing. The Medicaid state plans have the same loss and need their own run.

## Scopes

| New version (all end in `-r2026-12-23-check-boxes`) | Built on | Rows with marks | `[x]` | `[ ]` | `[?]` | Rows with `[?]` | Pages not read |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `us-ca/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 272 | 808 | 356 | 1 | 1 | 6 |
| `us-id/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 633 | 2,152 | 2,129 | 87 | 31 | 67 |
| `us-ny/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 374 | 862 | 535 | 12 | 11 | 98 |
| `us-ri/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 282 | 918 | 426 | 4 | 4 | 34 |
| `us/policy/2026-07-05-cms-chip-fcep-spa` | `-r2026-10-13-hollow-roots` | 985 | 3,058 | 1,950 | 77 | 14 | 96 |
| `us/policy/2026-10-06-w6-federal-cms-state-plans` | the released version | 43 | 107 | 72 | 0 | 0 | 5 |
| All | | 2,589 | 7,905 | 5,468 | 181 | 61 | 306 |

- The first five are built on a successor that is merged and that no selector has yet. The selector
  has the version without `-r2026-10-13-hollow-roots`. The two differ only in index, summary and
  document rows, not in page rows. A selector that takes the new versions takes both changes.
- The sixth scope holds one CHIP plan (California CHIPSPA-20) and Medicaid and section 1115
  documents. Only the CHIP plan has the option; the other rows are the same.
- Two draft pull requests build other successors of the last two scopes: #1109 (the state that a
  document governs) and #1110 (struck-out text). The scope that lands second must be built again on
  the first. The offsets in `struck_spans` of #1110 count characters of the row, so marks before a
  struck text move them.

## What changes

- The manifests ask for `pdf_check_boxes` and list the pages that the reader can not read in
  `pdf_check_boxes_unread_pages` (see `docs/corpus-pipeline.md`).
- Without the marks, every new body is equal to the old one. Citation paths, retained files and
  metadata are the same, but for the points below. `scripts/repro/chip_check_box_successors.py`
  stops at any other difference.
- 23 pages of eight amendments had no row, because they have no text layer. They get a row from
  OCR (`page_n` +23). The document and page rows of these amendments count them in `block_count`,
  and later pages get the next `ordinal` and `citation_label`.
- Six more pages have no row: Minnesota CHIPSPA-4 page 2 and South Dakota 16-0006 pages 2 and 4
  to 7. OCR for these two files would also change the text of two rows that now hold only the text
  of a signature, so it stays off. The six pages are on the hold list of pages that are not read.
- OCR lost the two cells of the column From Age on two of the new pages: Michigan 13-0001-MC1 page 5
  and Wisconsin 13-0028-MC1 page 5. The rows show "To Age" and the two income levels. The text alone
  would mislead, so `metadata.source_note` says what the page image shows: Michigan 0 to 1 (195 to
  212 % FPL) and 1 to 19 (160 to 212); Wisconsin 1 to 6 (186 to 301) and 6 to 19 (151 to 301).
- Eight pages of the Oregon plan have a benefit table with a box in two columns.
  `metadata.source_note` says which columns the two marks are.

## How each class of box is decided

Each class was decided from page images.

- **Item number left of a box** (`6.2.10. [ ] Inpatient ...`, `4.1- LR`, `(iii)`): it is no option.
  The option is the text to the right, from the line of the item number, not from the last line of
  the option above it.
- **Lines of one option that start some points apart**, or a box beside the second line of its option:
  the mark stands at the start of the option.
- **Box beside the middle of a text**, not directly to its left: `[?]`. New York 24-0038 page 23, where
  the box stands beside a table, and four copies of a New York page (22-0031 and 22-0032 page 38,
  19-0024 fact sheet page 24, 17-0023 page 29), where the box of item 4.2.2 stands at the end of
  4.2.1 (5 rows, 5 boxes).
- **Boxes that are characters of a sign font** (Virginia 21-0027, Missouri 15-0009, Idaho application
  pages; Alabama 23-0026-rim2, where the page picture was made into fonts): the mark stands before the
  option and the character stays in the text. The meaning of each character was proved from the page
  images, for each font: U+F078 is a crossed box; U+F06F, U+F0A8 and U+F07E are empty boxes. For
  Alabama the state comes from the drawing, because the characters are random.
- **A frame for a sign that the font does not have**, for example before "457.420" or in "state's": no
  box. The text of the row has a private character or a replacement character there, as before.
- **Box without one of its lines, box made of corner pieces, several boxes in one path**: read like
  others.
- **A line of the page that goes through empty boxes** (Idaho 17-0018 page 98 and CHIPSPA-15 page 116):
  it is no cross. `[?]` (2 rows, 10 boxes).
- **Text left of a box that is nearer than the text to its right**, or no text to its right: the
  state is `[?]`. Four Idaho pages (28 boxes) list measures left of their boxes.
- **Oregon benefit table with `*L/MN` beside a box**: `[?]` for both boxes of that line (8 rows, 70
  boxes). The other lines of the table have their marks.
- **Filled sign that stands beside its box and not in it**: Idaho forms that were drawn again. The box
  looks empty and the sign is above it. `[?]` (9 rows, 27 boxes).
- **Grey boxes of 7 points on the summary page of the 2013 and 2014 forms**: `[?]` (12 rows, 13
  boxes).
- **Watermark behind a box**: `[?]` (3 rows, 7 boxes).
- **Heavy frame in a line of text** (New York 24-0039 page 18): a frame around a typed X is `[x]`; an
  empty wide frame, and one directly behind another text, are `[?]` (1 row, 2 boxes).
- **Single cases**, for example a letter, "n/a" or a text printed over a box, or a box and a cross that
  do not stand together: `[?]` (17 rows, 19 boxes).
- **Round buttons drawn in layers, form fields, coloured boxes, images of boxes**: read like others.
- **Table cells, highlights, arrows, icons, a page number in a frame**: no box.
- **A mark that is typed with no box around it** ("1.1.3. X A combination", `| X |`), and the characters
  `☐`, `□` and `☒`: the state is in the text already. No mark is added. In these documents each such
  character agrees with its drawing. That is not so everywhere: a Medicaid amendment (Montana
  24-0002) has check marks drawn over typed `☐`.

## Limits of the sources

- A filled sign (`■`, `✔`) with no box around it stays a character and gets no mark: Idaho 21-0006
  pages 137 and 141, 20-0011 pages 104 and 108, 17-0018 pages 77 and 81, and CHIPSPA-15 page 90.
- Some options have no box in the PDF, so they have no mark: Idaho 21-0006 pages 154 to 156 and 168, and
  the last three options on 17-0018 page 73.
- Some `[?]` stand inside an option and not before it: Idaho 21-0006 page 137, 20-0011 page 104 and
  17-0018 page 77, and item 4.2.2 of the New York pages above.

## Pages that are not read

306 pages: 300 with a row and the six above.

- 274 are pictures of a page, some with a text layer or a stamp printed over them. The picture can
  hold boxes, so the reader does not say that it has none.
- 24 have their text drawn as shapes or as a small picture, with no text layer.
- 8 have a box with no text beside it, mostly because a logo or a displaced box stands there. On New
  York 24-0038 page 21 the page edge cuts a marked box.

A listed page keeps its old text, or its OCR text. OCR writes a box as a random sign, so read
these pages from their images.

## Second look

The check that compares marks and boxes uses the same reader, so it can not find a box that the
reader does not see. `scripts/repro/check_box_second_look.py` shares no code with the reader. It
searches the picture of a page for squares, also with one line missing. The build runs it on each
page that is read. It counts the squares of the page that are no box of the reader and no typed box.
A list (`scripts/repro/chip_looked_at_squares.json`: 1,513 squares on 326 pages) has the number of
these squares for each page, and a page with more of them than its number stops the build. Each of
these squares was looked at on the page image. They are letters of logos, headlines and small
pictures, table lines, buttons, and the frames for missing signs.

The list has numbers and no places. A new missed square stays hidden when a listed square of the same
page goes away.

Limits of the second look: it does not see most round buttons, boxes in light colours and boxes that
are covered by a text. 113 boxes of the reader are such boxes. A box of this kind that the reader
does not see either would not be found.

## Checks

- The 49 SNAP E&T plans were read again with the changed reader: 7,513 pages, no difference.
- An independent review and a blind read of 60 pages found no wrong state in an earlier version of these
  rows, but marks at the wrong option and pages with boxes and no mark. This version corrects them: 28
  marks moved, 411 boxes were added and 75 rows got their first marks. It also corrects ten wrong
  states that neither of them found: the empty boxes with a line through them, above, were `[x]`.
- After the corrections, no certain mark differs from the answer of the blind read. That is a sample, not
  a proof that every mark is right.
- A second independent review looked at all 120 rows that the corrections changed, all 1,513 squares of
  the second look and the six rows that modules cite, on the page images. Most of the
  marks that did not change were only sampled.
- A second blind read, of the 40 new pages, found no wrong state. It saw 11 boxes with no mark, all typed
  `□` on Missouri 15-0009, and it decided six boxes that are `[?]` in the rows.
- No certain mark is left whose word is not the start of a line, an item or a table label, and not
  directly to the right of its box.
- No release selector changes.

## RuleSpec modules that cite these rows

Sixteen modules of `rulespec-us` cite a CHIP plan row (`origin/main` at `f316155f7`). Six cite a
row that has marks now. Each of these rows was compared with its page image and is right:
Massachusetts CHIPSPA-15 page 10, Maine 23-0006 page 32, Minnesota CHIPSPA-4 page 26, Missouri
15-0009 page 8, Oklahoma CSPA-05 page 3 and Oregon 24-0141 page 10. The Oklahoma choice in item
1.1.3 is a typed X with no box; the two boxes above it are empty.

**Two modules need work before a pin takes `us/policy/2026-07-05-cms-chip-fcep-spa`.**

- **Maine.** `us-me/policies/cms/maine-chip-eligibility.yaml` quotes items 4.1.3.1-PC
  to 4.1.6 of page 32, and the marks now stand inside the quoted text. The module needs a new excerpt or a new encoding.
- **California 21-0032.** `us/policies/cms/chip-spa/ca/ca-21-0032/summary/block-1.yaml` cites a summary
  row. Its excerpt is in the new row word for word, but its attestation holds the hash of the old row.
  The module needs a new encoding or a new attestation. No check mark causes this: the merged
  `-r2026-10-13-hollow-roots` successor changed the row, and the releases still hold the version before
  it. A dry run that carries the attestations of `rulespec-us` to the new versions carried 660 and
  refused this one.

That successor changed the text of all 36 summary rows of the scope: it adds the state, the dates and
the links to the old text. It changed no page row.

The 16 modules cite 16 rows, all of this scope. Compared with the version that the releases hold:

- Six rows differ only by the marks (the six above).
- Two summary rows have the added text: California 21-0032 and Washington 24-3000. The excerpt of the
  Washington module (`us-wa/policies/cms/washington-chip-eligibility.yaml`) is in the new row word for
  word.
- Eight rows have the same text.
- Four rows also have other counts, because pages were added to their documents: `block_count` for
  Massachusetts, Maryland, Missouri and Virginia, and `ordinal` and `citation_label` for Massachusetts
  and Missouri.

The excerpts of the 15 modules other than Maine are in the new rows word for word. Only the California
21-0032 module has a source attestation. The dry run does not test the 15 state modules, so it says
nothing about Maine or Washington.
