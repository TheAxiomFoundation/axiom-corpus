# Ten PDFs that were read as HTML

Date: 2026-12-23 (America/New_York). Branch `claude/pdf-read-as-html`, cut from `main` at `5cba0c92b`.

## Fault

Ten documents of the current release have one row with the bytes of a PDF file in place of its text. Their manifests said
`source_format: html`; the publisher served a PDF under an address without `.pdf`. The reader trusts the manifest, and the
content check did not see the binary data.

No module in rulespec-us cites them. One check was misled: `docs/coverage/needs-closure-2026-09-14/medicaid-matrix.csv`
counts Alabama's Medicaid buy-in as present because a search pattern matched some bytes of the AL-21-0009 row. That
amendment is about third party liability. The matrix is a dated record and is not changed here; look for another source.

## Successors

`python -m scripts.repro.pdf_read_as_html_successors --key KEY` reads the retained files again. The manifests now say `pdf`.
Nothing was downloaded. All other rows, inventory items and files of each scope are the same.

| key | predecessor | document | pages with a row |
| --- | --- | --- | ---: |
| `us` | `us/guidance/2026-03-10-cms-original-medicare-part-a-b-r2026-12-20-ui-hhapi-consolidated` | 2026 Medicare Trustees Report | 268 of 271 |
| `us-al` | state plan | AL-21-0009 | 7 of 7 |
| `us-ca` | `us-ca/guidance/2026-12-18-hhapi-local-docs` | San Mateo County media 153295 | 3 of 3 |
| `us-ca` | the same | San Mateo County media 156974 | 1 of 1 (OCR) |
| `us-ms` | state plan | MS-21-0016 | 6 of 6 (OCR on page 3) |
| `us-nh` | state plan | NH-21-0026 | 12 of 12 (OCR on page 3) |
| `us-nv` | state plan | NV-21-0015 | 11 of 11 (OCR on pages 3 and 7) |
| `us-sc` | `us-sc/guidance/2026-12-18-hhapi-allstates` | memo on Proviso 1.103 | 1 of 1 |
| `us-wi` | state plan | WI-16-0014 | 13 of 13 (OCR on pages 3 to 13) |
| `us-wy` | state plan | WY-21-0009 | 11 of 11 |

"State plan" is `<state>/policy/2026-09-13-medicaid-state-plan-r2026-10-13-hollow-roots`. The release still selects its
own predecessor, `2026-09-13-medicaid-state-plan`. The October version has all of its rows and the text of the SPA index
pages, so one swap brings both corrections.

That October build also reads 52 other page rows again with OCR (Alabama 3, New Hampshire 20, Nevada 15, Wisconsin 13,
Wyoming 1), and its index pages give each amendment its own block: `block-1` of an index page now holds the first amendment
only. See `2026-10-13-hollow-root-successors.md`.

Each successor has the suffix `-r2026-12-23-pdf-text`. Every page row holds every letter of the text layer of its page, after
the corrections below. Pages 2, 4 and 6 of the Trustees Report are blank.

## Corrections in the manifests

`text_replacements` hold exact strings. Each value was compared with the image of the page. The build stops when one of them
finds no match, for example because another Tesseract version reads other characters.

- Alabama, Mississippi and New Hampshire: a font without a character map gave dates and numbers as codes, on 20 pages.
  They now read as printed, for example "approved on December 6, 2021".
- Wyoming: the font gives the wrong letters for ff, ffi, fi and fl, in 30 words on ten pages ("Eſective Date").
- Alabama page 4: "Attachment 4.22-B, Page 2" and the date 12/21/21.
- Nevada pages 3 and 7, New Hampshire page 3 (also the address and the date of submission) and Wisconsin pages 3 and 5: transmittal and page numbers, item numbers and
  citations that OCR misread.
- San Mateo media 156974 is read with `ocr_psm: 4`, which keeps the tables apart, at 250 dpi.

## What to know when you use these rows

- `block-1` of the ten documents does not exist any more; the text is in `page-N`. `page-N` counts the pages with text, and
  `metadata.page_number` is the page of the file. They differ only in the Trustees Report.
- **Check marks are not in the rows.** They are drawings. These pages list all options, and the PDF shows which one applies:
  WY-21-0009 pages 7 to 9 (covered groups, and "Yes No" for the medically needy); NV-21-0015 page 6 (waived requirements),
  page 8 (eligible groups), page 9 (payers) and page 10 (item 8). Read the PDF before you encode one of them.
- OCR still misreads or drops some form text: item letters and numbers on Nevada page 7 and Wisconsin pages 4 and 9, both
  "$0K" amounts and the date of submission on Wisconsin page 3, form labels on the transmittal pages. Not in the rows: the
  footer of Nevada page 7 ("TN No. 21-0015 Supersedes TN No. 21-0001"), the typed name Ann H. Landry on New Hampshire page 3,
  and the title of the approving official on Wisconsin page 3. The text layers of Alabama pages 1, 4 and 7, Nevada page 2 and
  Wisconsin page 2 are the publisher's own OCR and have wrong letters.
- Wisconsin pages 11 and 12: the figures of the cost examples are right, but OCR changed their order. "$378.33 + $431.67 =
  $810.00" stands under "Calculate HIPP Cost" and is the average ForwardHealth cost. "$463.96" stands under "Calculate Cost
  Savings" and is the HIPP cost. "= $251.49 + $30.96 + $181.51", the sum of the HIPP cost, stands after "Decision
  Recommendation = -$110.07", and "= $251.01" stands inside the footer of page 11.
- Alabama page 5: three printed bullets read as "x". They are not check marks.
- The San Mateo table is one run of text, with three tables side by side in places. Compare a figure with the retained PDF.
- Dates and titles come from the manifests of the first ingest. The memo of South Carolina is dated 2026-09-09 (the row says
  2026-01-01), and the letter of the Trustees Report 2026-06-09 (the row says 2026-06-18). They are not changed here.
- #1109 has another successor of the `us` scope. The one that is released second must be built again on the first.
- The San Mateo titles are still "media 153295" (General Assistance Program Fact Sheet) and "media 156974" (Standards of
  Assistance, C-335).
- OCR ran with Tesseract 5.5.3. Another version can give other characters.

The ingest guard of #1147, when it is merged, refuses a PDF that a manifest declares as another format.
