# SNAP E&T state plans: the marked choices

The FFY 2026 SNAP Employment and Training state plans are forms. A question has a list of
options with a box before each one, and the marked box is the state's rule. The publisher's
PDF draws the boxes, so the rows of 49 scopes held every option and not the choice: "Yes No"
for a question that the state answers with "No". A module that reads such a page can take
either answer.

This run reads the 49 scopes again from their retained files. It downloads nothing.
Each new version is the old one followed by `-r2026-12-23-check-boxes`.

## What changes

- The manifests now have `extraction: pdf_check_boxes: true`
  (see `docs/corpus-pipeline.md`).
- 5,729 page rows get a mark before each option: `[x]` 28,656 times, `[ ]` 57,942 times.
  No box is `[?]`, so no row of these scopes stays on the hold list.
- The citation paths, the rows, the inventory and the retained files are the same. Without the
  marks, every new body is equal to the old one. `scripts/repro/snap_et_check_box_successors.py`
  stops at any other difference.
- The script also counts the boxes of each PDF page and the marks of its row, and stops where
  the two numbers differ. A page with boxes and no row counts as a difference. There is none.
  The count comes from the same reader as the marks, so it is no proof that the reader sees
  every box. The two checks below are.

## Checks by others

- A reader who saw only the images of 40 random pages wrote down every box: 202 marked and 424
  empty. All 626 are the same in the rows, in state and in place.
- A reviewer read all 7,513 page rows with another method, from the image files and the drawn
  lines and not from the darkness: 86,598 boxes, no difference in number or state on any page.
  A second rule for the option of each box differed for 18 boxes with options of three or four
  lines, all of one layout; the page image of one of these six pages shows that the row is right.
- The darkness of a box has only three values in these files (0.00, 0.89 and 1.00), so no box is
  near a limit. After the review the reader became stricter for other forms; it gives the same
  text for all pages here.

## What to know when you read a row

- "County Name" is the heading of a column of a county list and has a box of its own. It is empty
  even where every county is marked. These are 1,932 of the `[ ]` marks, and none is a choice.
- 126 rows start with a mark, mostly where a county list runs over the page. The question is in
  the row of the page before.
- In 31 places a "Yes" and its "No" are both empty. On each of these pages another option is
  marked: "N/A", or "There are no ITOs in my State".

## How the boxes are drawn

- 47 plans are browser prints of the publisher's web form. Each box is one of two images: a
  rounded square, or a rounded square with a dark square in it. The first amendment of the
  New Mexico plan uses two images of the same shapes.
- Arkansas and the original New Mexico plan draw an empty box with four lines and a marked box
  as a black square.
- The "Outcome reporting measures" page of each plan has a table with a box in each of three
  columns. The marks of a row stand before the label of the row, in column order: employment
  and earnings, attainment of a credential, measurable skill gains. `metadata.source_note` of
  these 50 rows says so.

## What is not in this run

- No release selector changes. The newest US selector,
  `us-rulespec-2026-12-24-trust-income-tax-sources`, has none of these scopes. The newest
  selector that has them is `us-rulespec-2026-10-13-w7-bundle-gaps-union`. The next selector
  that takes the plans must take the new versions.
- Colorado and Texas have no scope of this kind.
- The CHIP and Medicaid state plan forms have the same loss. They need their own runs.

## Rows by state

| State | Rows with marks | `[x]` | `[ ]` |
| --- | ---: | ---: | ---: |
| `us-ak` | 73 | 291 | 405 |
| `us-al` | 164 | 1,255 | 1,235 |
| `us-ar` | 67 | 367 | 454 |
| `us-az` | 92 | 396 | 408 |
| `us-ca` | 214 | 1,023 | 1,711 |
| `us-ct` | 75 | 280 | 340 |
| `us-dc` | 135 | 530 | 753 |
| `us-de` | 58 | 272 | 242 |
| `us-fl` | 61 | 299 | 202 |
| `us-ga` | 79 | 295 | 1,195 |
| `us-hi` | 57 | 280 | 222 |
| `us-ia` | 71 | 276 | 625 |
| `us-id` | 59 | 257 | 374 |
| `us-il` | 235 | 944 | 4,007 |
| `us-in` | 94 | 400 | 1,320 |
| `us-ks` | 48 | 154 | 487 |
| `us-ky` | 110 | 682 | 1,848 |
| `us-la` | 77 | 315 | 385 |
| `us-ma` | 124 | 522 | 1,254 |
| `us-md` | 269 | 1,137 | 2,989 |
| `us-me` | 48 | 283 | 252 |
| `us-mi` | 146 | 955 | 1,431 |
| `us-mn` | 208 | 935 | 2,698 |
| `us-mo` | 190 | 1,264 | 2,891 |
| `us-ms` | 71 | 317 | 524 |
| `us-mt` | 74 | 396 | 425 |
| `us-nc` | 187 | 1,259 | 2,281 |
| `us-nd` | 43 | 157 | 210 |
| `us-ne` | 120 | 1,000 | 1,284 |
| `us-nh` | 33 | 135 | 119 |
| `us-nj` | 72 | 642 | 193 |
| `us-nm` | 97 | 376 | 679 |
| `us-nv` | 49 | 259 | 282 |
| `us-ny` | 265 | 1,177 | 3,432 |
| `us-oh` | 72 | 393 | 745 |
| `us-ok` | 110 | 561 | 982 |
| `us-or` | 308 | 1,256 | 2,557 |
| `us-pa` | 349 | 1,503 | 5,725 |
| `us-ri` | 65 | 263 | 317 |
| `us-sc` | 98 | 412 | 1,059 |
| `us-sd` | 57 | 211 | 340 |
| `us-tn` | 79 | 329 | 460 |
| `us-ut` | 29 | 89 | 144 |
| `us-va` | 56 | 744 | 779 |
| `us-vt` | 116 | 632 | 486 |
| `us-wa` | 267 | 1,359 | 3,556 |
| `us-wi` | 184 | 789 | 2,239 |
| `us-wv` | 93 | 449 | 974 |
| `us-wy` | 81 | 536 | 422 |
| All | 5,729 | 28,656 | 57,942 |
