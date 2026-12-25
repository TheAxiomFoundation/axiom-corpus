# 2026-12-25: SNAP amounts of four more States

`us-rulespec-2026-12-25-state-snap-amounts` is a pin release for rulespec-us. It carries the 956 scopes of
`us-rulespec-2026-12-25-benefit-documents` and adds the five below. It swaps and removes nothing, so a rule
file that is signed against the base finds every text that it quotes unchanged.

| Scope |
| --- |
| `us/regulation/2026-10-12-with-appendices-r2026-10-29-ecfr-section-text-title-20-part-404` |
| `us-fl/manual/2026-12-25-snap-fy2027-state-documents` |
| `us-ma/guidance/2026-12-25-snap-fy2027-state-documents` |
| `us-ny/rulemaking/2026-12-25-snap-fy2027-state-documents` |
| `us-wy/manual/2026-09-10-snap-state-manual-completion` |

- **Massachusetts, Florida and New York** were stored for this release. Their run notes are
  [Massachusetts](2026-12-25-snap-fy2027-us-ma.md), [Florida](2026-12-25-snap-fy2027-us-fl.md) and
  [New York](2026-12-25-snap-fy2027-us-ny.md). New York's emergency rule expires on December 29, 2026, so
  its amounts need a later text from December 30.
- **Wyoming's scope** was stored in September 2026. Its Table I prints the income limits and allotments from
  October 1, 2026 to September 30, 2027. The scope also holds the glossary, the policy clarifications and the page
  on households that buy and prepare food separately.
- **20 CFR part 404** was stored in October 2026. Work on Social Security benefits needs it.

The new rows share no path with a scope of the base. Wyoming's rows stand below a page that the base holds
already. I compared the paths with every scope of the same jurisdiction and class whose rows I had at hand,
which is all but ten of Massachusetts.

`us-rulespec-2026-12-25-table-numbers` swaps three regulation scopes of Colorado and Delaware. Its run note and
`manifests/selector-lineage-baseline.yaml` planned these swaps for this cut. They wait for the next one, because
they change text that rule files quote, and those files have to be checked against the new text first.

`scripts/repro/us_rulespec_2026_12_25_state_snap_amounts.py` prints the selector again.
