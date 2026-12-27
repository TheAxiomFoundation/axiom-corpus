# 2026-12-25: October 2026 SNAP pages of seven States

`us-rulespec-2026-12-25-state-snap-pages` is a pin release for rulespec-us. It carries the 1,020 scopes of
`us-rulespec-2026-12-25-state-medicaid-chip` and adds the eight below. It swaps and removes nothing, so a rule file that
is signed against the base finds every text that it quotes unchanged.

| Scope |
| --- |
| `us-az/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-ca/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-co/regulation/2026-12-25-snap-fy2027-state-documents` |
| `us-nh/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-tn/guidance/2026-12-25-snap-eligibility-page` |
| `us-tn/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-ut/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-vt/manual/2026-12-25-snap-fy2027-state-documents` |

All eight were stored for this release. Their run notes are [Colorado](2026-12-25-snap-fy2027-us-co.md),
[California](2026-12-25-snap-fy2027-us-ca.md), [Arizona](2026-12-25-snap-fy2027-us-az.md),
[New Hampshire](2026-12-25-snap-fy2027-us-nh.md), [Vermont](2026-12-25-snap-fy2027-us-vt.md),
[Utah](2026-12-25-snap-fy2027-us-ut.md) and [Tennessee](2026-12-25-snap-fy2027-us-tn.md).

## Before you use the texts

- **Every document stands beside the edition held before it.** The path of a new edition names its month or year.
- **Colorado:** the version took effect on October 9, 2026, because of one new section without amounts, 4.901.2.
  The amounts count from October 1, 2026, and that is the day on every row.
- **Tennessee:** the chart prints no day. October 1, 2026 comes from the federal memo of August 2026, which gives the
  same limits and allotments. The eligibility page has no start day, only the day on which it was stored.
- **Vermont:** two tables are older editions that still count: earned income from December 2017 and the medical
  deduction from October 2022.
- **California:** the letter on the medical deduction and its federal approval start on October 1, 2025.

## What I compared

No path of the eight stands at, above or below a path in the 59 scopes that the base added for Medicaid and CHIP.
Each run note says how its paths were compared with the releases before.

`us-rulespec-2026-12-25-table-numbers` swaps three regulation scopes of Colorado and Delaware. These swaps still
wait, because they change text that rule files quote.

`scripts/repro/us_rulespec_2026_12_25_state_snap_pages.py` prints the selector again.
