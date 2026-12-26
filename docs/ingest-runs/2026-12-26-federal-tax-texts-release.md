# 2026-12-26: federal tax texts, part by part

`us-rulespec-2026-12-26-federal-tax-texts` is a pin release for rulespec-us. It carries the scopes of
`us-rulespec-2026-12-26-fourteen-states`, adds six and swaps three, so it has 1,056 scopes in place of 1,050.
The scopes that are new in it:

| Scope |
| --- |
| `us/guidance/2026-12-26-irs-2027-amounts` |
| `us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-r2026-12-26-without-26-usc-24-25b-32-151-152` |
| `us/statute/2026-10-12-w7-federal-usc-closure-title-29-r2026-12-26-without-29-usc-206` |
| `us/statute/2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-642` |
| `us/statute/2026-12-26-pl-119-21-section-70116-savers-credit` |
| `us/statute/2026-12-26-usc-119-120-section-206-title-29` |
| `us/statute/2026-12-26-usc-119-162-sections-151-642-title-26` |
| `us/statute/2026-12-26-usc-119-162-sections-24-32-152-title-26` |
| `us/statute/2026-12-26-usc-119-162-sections-25b-6433-title-26` |

## What they hold

- 26 U.S.C. 24, 25B, 32, 151, 152, 642 and 6433 and 29 U.S.C. 206, each with a row for the whole section and one for
  every printed part.
- Section 70116 of Public Law 119-21, (a) and (b), on the saver's credit from 2027.
- Three IRS documents with amounts for 2027: Notice 2026-66 (retirement plans, saver's credit), Rev. Proc. 2026-26
  (premium tax credit) and Rev. Proc. 2026-24 (health savings accounts).

## The swaps

- `us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup-r2026-12-26-without-26-usc-24-25b-32-151-152`
  takes the place of
  `us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup`.
- `us/statute/2026-10-12-w7-federal-usc-closure-title-29-r2026-12-26-without-29-usc-206`
  takes the place of
  `us/statute/2026-10-12-w7-federal-usc-closure-title-29`.
- `us/statute/2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-642`
  takes the place of
  `us/statute/2026-12-19-trust-income-tax-title-26`.

All three are the older scopes without the sections above, so no path stands in two scopes.
They change no other row.

## Before you use the texts

- **Start days** are the days that the law or the document names. Where a section changed, the row's metadata says
  which act its day comes from.
- **References:** `references_to` holds a citation only in a form that the extractor reads. A bare "section 152" isn't
  read.
- Sections 151 and 642 hold amounts that other subsections set to zero for some years; read the whole section.

`us-rulespec-2026-12-25-table-numbers` swaps three regulation scopes of Colorado and Delaware. These swaps still
wait, because they change text that rule files quote.

`scripts/repro/us_rulespec_2026_12_26_federal_tax_texts.py` prints the selector again.
