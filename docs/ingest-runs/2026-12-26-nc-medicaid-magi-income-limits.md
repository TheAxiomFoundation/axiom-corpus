# 2026-12-26: North Carolina's Medicaid income limits, MA-3321

Scope: `us-nc/manual/2026-12-26-medicaid-magi-income-limits`, 2 rows, one of them with text. Manifest:
`manifests/us-nc-medicaid-magi-income-limits.yaml`.

Source: "MA-3321, MAGI MEDICAID & MEDICAID EXPANSION INCOME LIMITS", a section of the Family and Children's Medicaid
Manual of the North Carolina Department of Health and Human Services,
`https://policies.ncdhhs.gov/wp-content/uploads/MA-3321-MAGI-Income-2.pdf` (1 page, 93,166 bytes, sha256
`f160d14ce07a9a8d8db956caa3a13f8f696c39aed892d57b4136edb20b62d10b`, Last-Modified February 5, 2026). Read on December
26, 2026 at 16:07 UTC, HTTP 200.

## Why

`us-nc/manual/2026-09-10-medicaid-state-eligibility-manual` holds the manual's other sections, among them MA-3306 on
households and income. It doesn't hold this chart, so no stored text had the monthly dollar limits of each group for
every family size.

## The row

`us-nc/manual/dhb/medicaid/ma-3321/income-limits` is the whole page. Each line of the table is a line of the row: first
the label, then the amounts for family sizes 1 to 10, then the amount for each further person. In a line with a band
each cell has two amounts, the lower end with a dash behind it and the upper end.

- **Day.** The page prints "Effective: APRIL 1, 2026" and "REVISED 4/1/2026". That is the `expression_date`.
- **As printed.** The last cell of the line "5% Disregard" is 22.92, although the line rises by 23.66 or 23.67 for each
  further person. The row keeps it.
- **No rounding rule.** The page doesn't say how income with cents is compared with a limit.

## Comparison

All 132 cells of amounts, the twelve labels, the head and the foot were read from a picture of the page and compared
with the row. They agree, in order.

Rebuild: `extract-official-documents` with the manifest above.
