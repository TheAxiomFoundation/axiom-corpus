# 2026-12-26: Social Security determinations for 2027, cut by determination

Scope: `us/guidance/2026-12-26-ssa-determinations-2027`, 27 rows, 20 of them with text. Manifest:
`manifests/us-ssa-determinations-2027-federal-register-parts.yaml`.

Source: "Cost-of-Living Increase and Other Determinations for 2027", 91 FR 67380, document 2026-21796, in the
official PDF of govinfo.gov (237,918 bytes, sha256
`700ede41c38274b5a270fa3ef05d64ae93a60c9f5b7a0e20a04f2c444e40a20c`).

## Why beside the notice that is held already

`us/guidance/2026-12-08-ssa-cola-2027` (axiom-corpus#1037) holds the whole notice as one row of 38,222
characters, dated December 1, 2026. A rule made from it would have to account for every number of the notice,
and its date is that of the title II increase, a month before the SSI amounts and the contribution base count.
The page of govinfo.gov that it reads is one block of plain text, which the HTML reader cannot cut. The PDF
prints each heading on lines of its own.

## The rows

| Document of the scope | Counts from | Rows |
| --- | --- | --- |
| `us/guidance/ssa/cost-of-living-increase/2027` | December 1, 2026 | `cost-of-living-increase`, `amounts-that-change`, `title-ii-benefit-amounts` |
| `us/guidance/ssa/cost-of-living-program-amounts/2027` | January 1, 2027 | `title-xvi-payment-amounts`, `title-viii-benefit-amount`, `student-earned-income-exclusion`, `representative-payee-fee` |
| `us/guidance/ssa/direct-payment-assessment/2027` | December 1, 2026 | `assessment` |
| `us/guidance/ssa/national-average-wage-index/2025` | no day in the notice | `index` |
| `us/guidance/ssa/contribution-and-benefit-base/2027` | January 1, 2027 | `base` |
| `us/guidance/ssa/retirement-earnings-test/2027` | tax years ending in 2027 | `tax-years`, `exempt-amounts` |
| `us/guidance/ssa/wage-indexed-amounts/2027` | January 1, 2027 | `pia-bend-points`, `maximum-family-benefit`, `quarter-of-coverage`, `old-law-contribution-and-benefit-base`, `substantial-gainful-activity`, `trial-work-period`, `domestic-employee-coverage-threshold`, `election-worker-coverage-threshold` |

- `expression_date` and `effective_date` are the day from which the notice counts the amount.
- **The national average wage index** is that of calendar year 2025, and the notice gives no day for it. Its row
  has no `effective_date`, and its `expression_date` is the day of the capture.
- **Retirement earnings test.** The amounts are for tax years ending in calendar year 2027. Only the first page
  of the notice says so, so its sentence is the row `tax-years` beside the computation. This determination
  therefore has two rows, and their `source_note` says which is which. January 1, 2027 is the first day of that
  calendar year. The contribution and benefit base is for remuneration paid in 2027 and self-employment income
  earned in tax years beginning in 2027.
- **The first document** has December 1, 2026, the day of the title II increase. Two of its rows also name the
  SSI rates, which count for January 2027, and other amounts for 2027. The `effective_date_note` says which is
  which.
- **Page 1** also gives amounts in short, with different days. The SUMMARY has the cost-of-living increase and the
  wage index. Two numbered lists under SUPPLEMENTARY INFORMATION have the others: what the increase raises, and
  what the wage index affects. Only item (2) of the second list is a row here (`tax-years`). The rest is left out
  and stands in the row of the whole notice.
- The sub-headings of the wage-indexed part repeat words of the main headings. So only bold lines open a row
  there. The PDF is stored once for each of the seven entries.
- The page breaks one web address at a line end; the row has it in one piece (`ProgData/tableForm.html`).
- The table of special minimum benefits goes over a page end; its title and head stand twice, as printed.

## Comparison

All words of the notice from "Cost-of-Living Increases" to the catalog line were compared in order with the
HTML page of govinfo.gov (5,157 words). The differences are the table's title, which the PDF prints in capitals
and again after the page end, and the order of the words in the table's head.

Rebuild: `extract-official-documents` with the manifest above.
