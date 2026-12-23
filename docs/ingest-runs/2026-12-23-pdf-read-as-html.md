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

Each successor has the suffix `-r2026-12-23-pdf-text`. Every page row holds every letter of the text layer of its page.
Pages 2, 4 and 6 of the Trustees Report are blank.

## What to know when you use these rows

- `block-1` of the ten documents does not exist any more; the text is in `page-N`. `page-N` counts the pages with text, and
  `metadata.page_number` is the page of the file. They differ only in the Trustees Report.
- OCR misreads characters. Page 3 of NV-21-0015 reads the transmittal number as "2-1 —0014", and the San Mateo table (media
  156974) has misread column heads. Compare a figure from an OCR page with the retained PDF before you encode it.
- #1109 has another successor of the `us` scope. The one that is released second must be built again on the first.
- The two San Mateo titles are still "media 153295" and "media 156974".

The ingest guard of #1147 refuses a PDF that a manifest declares as another format, so a new ingest cannot repeat this.
