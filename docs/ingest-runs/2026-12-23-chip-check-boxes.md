# CHIP state plans: the marked choices

The CHIP state plans and their amendments are forms with a drawn box before each option. The
rows held every option and not the choice. This run reads the six CHIP scopes that the newest US
selector (`us-rulespec-2026-12-24-trust-income-tax-sources`) has, from their retained files. It
downloads nothing. The Medicaid state plans have the same loss and need their own run.

## Scopes

| New version (all end in `-r2026-12-23-check-boxes`) | Built on | Rows with marks | `[x]` | `[ ]` | `[?]` | Rows with `[?]` | Pages not read |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `us-ca/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 272 | 808 | 354 | 1 | 1 | 6 |
| `us-id/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 625 | 2,154 | 2,031 | 77 | 29 | 67 |
| `us-ny/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 374 | 863 | 529 | 7 | 6 | 97 |
| `us-ri/policy/2026-09-13-chip-state-plan` | `-r2026-10-13-hollow-roots` | 282 | 918 | 426 | 4 | 4 | 34 |
| `us/policy/2026-07-05-cms-chip-fcep-spa` | `-r2026-10-13-hollow-roots` | 919 | 2,826 | 1,889 | 78 | 15 | 96 |
| `us/policy/2026-10-06-w6-federal-cms-state-plans` | the released version | 43 | 107 | 72 | 0 | 0 | 5 |
| All | | 2,515 | 7,676 | 5,301 | 167 | 55 | 305 |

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
  of a signature, so it stays off.
- Eight pages of the Oregon plan have a benefit table with a box in two columns.
  `metadata.source_note` says which columns the two marks are.

## How each class of box is decided

Each class was decided from page images.

- **Item number left of a box** (`6.2.10. [ ] Inpatient ...`, `4.1- LR`, `(iii)`): it is no option.
  The option is the text to the right.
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
  do not stand together: `[?]` (18 rows, 20 boxes).
- **Round buttons drawn in layers, form fields, coloured boxes, images of boxes**: read like others.
- **Table cells, highlights, arrows, icons, a page number in a frame**: no box.
- **A mark that is typed with no box around it** ("1.1.3. X A combination"), and the characters `☐` and
  `☒`: the state is in the text already. No mark is added.

## Pages that are not read

305 pages: 299 with a row and the six above.

- 274 are pictures of a page, some with a text layer or a stamp printed over them. The picture can
  hold boxes, so the reader does not say that it has none.
- 24 have their text drawn as shapes or as a small picture, with no text layer.
- 7 have a box with no text beside it, mostly because a logo or a displaced box stands there.

A listed page keeps its old text, or its OCR text. OCR writes a box as a random sign, so read
these pages from their images.

## Checks

- The 49 SNAP E&T plans were read again with the changed reader: 7,513 pages, no difference.
- The rows of the last hold list that belong to CHIP documents were found by another reader. This
  reader finds a box on each of these pages, or lists the page.
- Random samples of boxes with their options were drawn on the page images and looked at after each
  change of the rules. The last one has 72 boxes, with no wrong state or place.
- Five CHIP rows that RuleSpec modules cite have boxes. Each was compared with its page image and is
  right: Massachusetts CHIPSPA-15 page 10, Maine 23-0006 page 32, Minnesota CHIPSPA-4 page 26,
  Oklahoma CSPA-05 page 3 and Oregon 24-0141 page 10. The Oklahoma choice in item 1.1.3 is a typed X
  with no box; the two boxes above it are empty. The other cited CHIP rows do not change.
- No release selector changes.
