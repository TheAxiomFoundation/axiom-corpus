# 2026-12-22: US RuleSpec pin release with the Tier 1 and household-API gap scopes

Release `us-rulespec-2026-12-22-tier1-hhapi-gaps`, successor of
`us-rulespec-2026-12-20-ui-hhapi` on rulespec-us's pin line (850 → 909 scopes).
**Publish only; do not activate.** Reproducer:
`scripts/repro/us_rulespec_2026_12_22_tier1_hhapi_gaps.py`; every scope change is in
`docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps-scopes.tsv`.

## What it adds

| Source | Merged in | Signed scopes | Selected as their own scope | In a consolidated scope | Not selected |
| --- | --- | --- | --- | --- | --- |
| Tier 1 documents of the 13 core programs | #1089 | 47 | 44 | 2 | 1 |
| Household-API final gaps | #1093 | 15 | 15 | 0 | 0 |

The selector lists of the two PRs are `docs/ingest-runs/2026-12-20-tier1-core-programs-selector.md`
and `docs/ingest-runs/2026-12-20-hhapi-final-gaps-selector.md`. The program bundle changes of
#1092 and #1094 are on `main` already; they change no selector.

### Consolidated scopes

| Pair | Pin-line scope replaced | Scope merged into it |
| --- | --- | --- |
| us/regulation | `2026-12-18-hhapi-federal-gaps-title-24-part-5` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-5` (2 shared rows, identical: part 5 and subpart F) |
| us/regulation | `2026-12-18-hhapi-federal-gaps-title-24-part-982` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-982` (2 shared rows, identical: part 982 and subpart K) |

Rebuild: `scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction us
--document-class regulation --target-version
2026-12-18-hhapi-federal-gaps-title-24-part-<n>-r2026-12-22-tier1-hhapi-gaps-consolidated
--source-version 2026-12-18-hhapi-federal-gaps-title-24-part-<n> --source-version
2026-12-20-tier1-core-programs-ecfr-title-24-part-<n>`; no preference is needed, because the
shared rows are identical. Both consolidated scopes are signed and locked (recorded command
`rebuild: see docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps.md`).

### Not selected: DC Code title 47

`us-dc/statute/2026-12-20-tier1-core-programs-title-47` stays out of this cut, for two reasons
that each need a decision:

1. **Coverage gap.** Its inventory lists sections `[47-4683]` and `[47-4684]` (real-property tax
   exemptions with provisional, bracketed numbers in the DC Council XML), but the DC extractor
   cannot read a bracketed number, so they have no rows. The coverage report is incomplete, and
   `validate-release` refuses the scope (`artifact_report_mismatch: coverage_incomplete`). A fix
   is an extractor rule for provisional numbers and a new scope version.
2. **Precedence.** It shares 2,019 paths with the selected `2026-07-16-pit-east-title-47` (342
   differ in body or heading, because the July scope is an older edition) and 1 path
   (`47-1806.03`) with `2026-07-13-recovery`. To select it, a consolidated scope must give it
   precedence. All seven title 47 paths that rulespec-us cites change: six change text
   (`47-1801.04`, `47-1803.02`, `47-1803.03`, `47-1806.01`, `47-1806.02`, `47-1806.04`), and in
   `2026-07-13-recovery` the text of `47-1806.03` is in `47-1806.03/block-1` (which rulespec-us
   cites), while this scope holds the whole section at `47-1806.03` and has no `block-1`. The
   re-pin to a release with it must carry those modules again.

The Tier 1 status of the cited DC sections does not change; only their release is deferred.

## Checks

- The reproducer prints the committed selector byte for byte.
  `tests/test_us_rulespec_2026_12_22_tier1_hhapi_gaps.py` pins the base, the counts, the
  digest and the publish-only sentence, checks that every new scope has an ed25519-attested
  manifest and a lock naming the same files and is not withdrawn, and checks that each
  consolidated successor is exactly the rows of its two sources.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. `manifests/withdrawn-scopes.yaml` records an exception for this
  selector on each and pins them to its digest (`a89ce167…3a35`). rulespec-us#1365 is still
  closed without a merge (checked 2026-12-21).
- `validate-release`: `ok`, 909 scopes, 0 errors, 541 warnings (`missing_parent_id`, the same
  count as the base), 95 notices (base: 95).

## Before merge

1. Upload the two consolidated scopes' objects to R2 (the other 59 scopes are there already).
   CI fetches every locked provisions file and the corpus the selectors name, so it fails until
   they are there.

## After merge

1. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's
   name and the run's `content_sha256`.
3. The rulespec-us pin does not move to this release now: the re-pin to
   `us-rulespec-2026-12-20-ui-hhapi` goes first.
