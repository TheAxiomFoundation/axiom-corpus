# 2027-01-06: SNAP texts, and start days for nine more paragraphs

`us-rulespec-2027-01-06-snap-only` is a pin release for rulespec-us with 1,081 scopes. It is the successor of
`us-rulespec-2027-01-03-snap-start-days` and has all of that release's SNAP texts. One of its SNAP scopes, title 7, is in
a new version.

## New

| New scope |
| --- |
| `us/regulation/2027-01-01-ecfr-273-7-b-1-edition-2026-04` |

It holds 7 CFR 273.7(b)(1), the list of persons who are exempt from SNAP's work requirements, a second time: the same
words under an address of its own, `us/regulation/7/273/7/b/1--edition-2026-04`, with May 8, 2017 as the day from which
they apply. The row at `us/regulation/7/273/7/b/1` is in the release too, unchanged.
`2027-01-01-ecfr-273-7-b-1-start-day.md` has the source and the reason for the day.

## New versions

Two scopes have a start day for eight more rows: 7 U.S.C. 2014(m)(2), 2015(s)(1), 2016a(b)(4), 2020(s)(2), 2021(h)(3),
2025(b)(6) and 2029(b)(4), and 42 CFR 435.520. No text changes. `2027-01-01-start-days-title-7-and-42-cfr-435.md` has each
day and its source.

| New version |
| --- |
| `us/regulation/2026-06-25-title-42-part-435-r2027-01-01-start-days` |
| `us/statute/2026-07-22-rulespec-title-7-consolidated-r2026-12-31-start-days-r2027-01-01-start-days` |

Each takes the place of the scope with the same name without `-r2027-01-01-start-days`.

## Scopes on other subjects

13 scopes have the version of `us-rulespec-2026-12-26-fourteen-states`:

| Version in this release | What January 3's name adds to it |
| --- | --- |
| `us/regulation/2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs-r2026-12-22-trust-income-tax-consolidated` | `-r2026-12-26-trust-sections` |
| `us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup` | `-r2026-12-29-without-26-usc-1-2-24-25b-55-62-67-151-152-6013-7703-changes-of-2027` |
| `us/statute/2026-07-17-hr6644-dependency-closure-title-26-title-26-r2026-07-18-dedup` | `-r2026-12-27-7701-a-38-day` |
| `us/statute/2026-08-03-rulespec-title-26-current-union` | `-r2026-12-27-without-26-usc-57-58-59-63-165` |
| `us/statute/2026-09-13-tax-statute-closure-31-title-26` | `-r2026-12-27-changes-of-2027` |
| `us/statute/2026-10-06-w6-federal-usc-closure-title-26` | `-r2026-12-26-without-26-usc-652` |
| `us/statute/2026-10-12-w7-federal-usc-closure-title-29` | `-r2026-12-26-without-29-usc-206` |
| `us/statute/2026-12-19-trust-income-tax-title-26` | `-r2026-12-26-without-26-usc-641-642-651-661-662` |
| `us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754` | `-r2026-12-24-table-numbers` |
| `us-de/regulation/2026-07-03-de-tanf-rules` | `-r2026-12-24-table-numbers` |
| `us-nc/manual/2026-12-26-medicaid-magi-eligibility` | `-r2026-12-31-stated-start-days` |
| `us-oh/statute/2026-11-24-ui-benefits-statute-us-oh-title-41` | `-r2026-12-30-rule-dates` |
| `us-or/guidance/2026-12-25-puc-oregon-lifeline` | `-r2026-12-31-stated-start-days` |

14 scopes of January 3's release aren't in this one. They hold federal tax and wage texts:

| Left out |
| --- |
| `us/guidance/2026-12-26-irs-2027-amounts` |
| `us/guidance/2026-12-26-irs-announcement-2026-2` |
| `us/guidance/2026-12-26-irs-rev-proc-2025-32-sections` |
| `us/statute/2026-12-26-pl-119-21-section-70116-savers-credit` |
| `us/statute/2026-12-26-pl-119-21-sections-71301-83001` |
| `us/statute/2026-12-26-usc-119-120-section-206-title-29` |
| `us/statute/2026-12-26-usc-119-162-sections-1-67-641-651-652-661-662-title-26` |
| `us/statute/2026-12-26-usc-119-162-sections-151-642-title-26` |
| `us/statute/2026-12-26-usc-119-162-sections-25b-6433-title-26` |
| `us/statute/2026-12-26-usc-119-162-sections-55-57-58-59-6013-title-26` |
| `us/statute/2026-12-27-pl-119-21-section-70601-excess-business-losses` |
| `us/statute/2026-12-27-usc-119-162-sections-2-63-7703-title-26` |
| `us/statute/2026-12-27-usc-119-162-sections-62-139m-165-title-26` |
| `us/statute/2026-12-29-usc-119-162-sections-24-152-title-26` |

No address is in the release twice, and every address of `us-rulespec-2026-12-26-fourteen-states` is in it.

`scripts/repro/us_rulespec_2027_01_06_snap_only.py` prints the selector again.
