# 2026-12-26: Social Security determinations for 2027, one row for each

Scope: `us/guidance/2026-12-26-ssa-determinations-2027`, 23 rows, 19 of them with text. Manifest:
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
| `us/guidance/ssa/wage-indexed-amounts/2027` | January 1, 2027 | `national-average-wage-index`, `contribution-and-benefit-base`, `retirement-earnings-test`, `pia-bend-points`, `maximum-family-benefit`, `quarter-of-coverage`, `old-law-contribution-and-benefit-base`, `substantial-gainful-activity`, `trial-work-period`, `domestic-employee-coverage-threshold`, `election-worker-coverage-threshold` |

- `expression_date` and `effective_date` are the day that the notice gives for the amount. The national average
  wage index is that of calendar year 2025; its row stands with the amounts for 2027 that follow it.
- The summary on the notice's first page repeats amounts with different days. It is left out here and stands in
  the row of the whole notice.
- The sub-headings of the wage-indexed part repeat words of the main headings. So only bold lines open a row
  there, and that part is an entry of its own. The PDF is stored once for each of the four entries.
- The table of special minimum benefits goes over a page end; its title and head stand twice, as printed.

## Comparison

All words of the notice from "Cost-of-Living Increases" to the catalog line were compared in order with the
HTML page of govinfo.gov (5,157 words). The differences are the table's title, which the PDF prints in capitals
and again after the page end, the order of the words in the table's head, and one space in a web address.

Rebuild: `extract-official-documents` with the manifest above.
