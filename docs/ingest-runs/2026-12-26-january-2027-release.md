# 2026-12-26: texts that count from January 1, 2027

`us-rulespec-2026-12-26-january-2027` is a pin release for rulespec-us. It carries the 1,028 scopes of
`us-rulespec-2026-12-25-state-snap-pages` and adds the six below. It swaps and removes nothing, so a rule file that is
signed against the base finds every text that it quotes unchanged.

The base was cut from `us-rulespec-2026-12-25-state-medicaid-chip`, so the State texts on Medicaid and CHIP of that
release are all in this one.

| Scope |
| --- |
| `us/guidance/2026-12-08-medicare-annual-notices-2027` |
| `us/guidance/2026-12-08-ssa-cola-2027` |
| `us/guidance/2026-12-26-medicare-part-b-premiums-2027` |
| `us/guidance/2026-12-26-ssa-determinations-2027` |
| `us-co/statute/2026-12-26-co-amendment-87` |
| `us-nc/manual/2026-12-26-medicaid-magi-income-limits` |

Their run notes are [the whole Social Security notice and the Medicare notices](2026-12-08-series-2027-editions.md),
[Social Security by determination](2026-12-26-ssa-determinations-2027.md),
[Part B premiums](2026-12-26-medicare-part-b-premiums-2027.md),
[Colorado](2026-12-26-co-amendment-87.md) and [North Carolina](2026-12-26-nc-medicaid-magi-income-limits.md).

## Before you use the texts

- **No held row changes.** The new documents stand at paths of their own, beside the editions held before.
- **Social Security stands in it twice.** The whole notice is one row with December 1, 2026, the day of the title II
  increase. For an amount use the rows cut by determination: each document has its own day. The contribution and
  benefit base, for example, is `us/guidance/ssa/contribution-and-benefit-base/2027/base`.
- **Part B premiums by income** are only in `us/guidance/2026-12-26-medicare-part-b-premiums-2027`. The printed notice
  shows these tables as pictures, so its stored text doesn't have them.
- **Colorado:** the new rates have January 1, 2027 as commencement date. The flat rate that ends before that day and
  C.R.S. 39-22-104(2), on the changes in federal taxable income, stand in rows of their own without one. Ask for an
  encode at the C.R.S. provision, not at a row of the measure.
- **North Carolina:** the chart counts from April 1, 2026 and is not a text for 2027. It has dollar limits by family
  size. The other sections of the manual that a Medicaid rule needs are the held pages of September 10, 2026.
- **Not in it:** `us-ct/policy/2026-12-08-tanf-state-plan-fy2027-2029`, which was signed together with the two scopes of
  December 8. It can come in with a later release.

## What I compared

No document path of the six stands at, above or below a document path of another manifest in this repository.

`us-rulespec-2026-12-25-table-numbers` swaps three regulation scopes of Colorado and Delaware. These swaps still
wait, because they change text that rule files quote.

`scripts/repro/us_rulespec_2026_12_26_january_2027.py` prints the selector again.
