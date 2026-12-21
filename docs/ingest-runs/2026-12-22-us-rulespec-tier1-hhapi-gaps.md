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
| Arkansas SNAP manual, dated sections of the 07/01/2026 edition | #1095 (open) | 1 | 0 | 1 (890 of its 1,114 rows) | 0 |

The selector lists of the two PRs are `docs/ingest-runs/2026-12-20-tier1-core-programs-selector.md`
and `docs/ingest-runs/2026-12-20-hhapi-final-gaps-selector.md`. The program bundle changes of
#1092 and #1094 are on `main` already; they change no selector.

### Arkansas SNAP manual: two editions in one cut

`us-ar/manual/2026-07-16-ar-snap-manual-r2026-12-22-tier1-hhapi-gaps-consolidated` replaces the selected page scope of the 04/02/2026 edition of the Arkansas SNAP
Certification Manual, `us-ar/manual/2026-07-16-ar-snap-manual`. It holds every row of that scope
(810: the document roots, the 589 policy-manual pages and the other DHS SNAP documents) and the
890 dated sections (`us-ar/manual/dhs/snap-policy-manual/<section>`) of the 07/01/2026 edition
from #1095's scope `us-ar/manual/2026-12-21-ar-snap-manual-sections`, and no other row of that
scope (not its document root, pages or other documents). Every row is byte for byte its source
row except `id`, `parent_id`, `version` and `source_path`; the sections hang under the 04/02
document root, so every parent is in the scope.

- **Why not a scope of the sections alone.** A sections-only scope fails `validate-release` with
  890 `missing_parent_citation` errors: a parent must be in the same scope (Supabase derives a
  versioned parent id), and the only root at that path is the 04/02 scope's. A root of its own
  would share that path with a different edition's row.
- **This release holds two editions of that manual for one cut.** Six rulespec-us modules cite
  the 04/02 pages, so the pages stay. Pages are `page-N` and sections are the section number:
  the two editions share no path, and no section path is in another selected `us-ar` scope (the
  test checks both).
- **The next cut drops the 04/02 pages** after those six modules move from pages to sections
  (#1095 has the page-to-section map,
  `data/corpus/migrations/us-ar/snap-policy-manual-pages-to-sections-2026-12-21-ar-snap-manual-sections.json`).
- `content-check`: 1 finding, the `navigation_prefixed_body` of
  `us-ar/manual/dhs/snap-nutrition-waiver/block-1` that the 04/02 scope already records; it is
  recorded for the consolidated scope in `manifests/release-content-baseline.json`. The sections
  have no finding.
- **Queue:** `docs/ingest-runs/2026-12-22-ar-snap-page-units-queue-hold.txt` lists the 589 page
  units of the 04/02 policy manual that the encoding queue should not take; the sections replace
  them as the units to encode. No code reads the file: it goes to the queue owner.
- The document root keeps its 04/02 data (source URL, expression date 2026-04-02, page
  granularity), and the scope carries all eight 07/01 source files of #1095, of which only the
  policy manual PDF is cited by a section row.
- Rebuild (needs #1095's scope): `scripts/consolidate_release_scopes.py --base data/corpus
  --jurisdiction us-ar --document-class manual --target-version 2026-07-16-ar-snap-manual-r2026-12-22-tier1-hhapi-gaps-consolidated --source-version
  2026-07-16-ar-snap-manual --source-version 2026-12-21-ar-snap-manual-sections`, with one
  `--include-citation-from 2026-12-21-ar-snap-manual-sections=<path>` for each section path
  (`kind: section` rows). Its source directory carries both source versions' official documents.

### Consolidated scopes

| Pair | Pin-line scope replaced | Scope merged into it |
| --- | --- | --- |
| us/regulation | `2026-12-18-hhapi-federal-gaps-title-24-part-5` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-5` (2 shared rows, identical: part 5 and subpart F) |
| us/regulation | `2026-12-18-hhapi-federal-gaps-title-24-part-982` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-982` (2 shared rows, identical: part 982 and subpart K) |
| us-ar/manual | `2026-07-16-ar-snap-manual` | the 890 dated sections of `2026-12-21-ar-snap-manual-sections` (#1095); no shared row (see above) |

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
  eCFR consolidated successor is exactly the rows of its two sources, and that the Arkansas
  successor adds only the 890 sections, under the 04/02 root, with no path in another selected `us-ar` scope.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. `manifests/withdrawn-scopes.yaml` records an exception for this
  selector on each and pins them to its digest (`b81952fd…e121`). rulespec-us#1365 is still
  closed without a merge (checked 2026-12-21).
- `validate-release`: `ok`, 909 scopes, 0 errors, 541 warnings (`missing_parent_id`, the same
  count as the base), 95 notices (base: 95).

## Before merge

1. Check that #1095 still has the sections this scope copies: its head was 4dc0c5105 and its
   `us-ar/manual/2026-12-21-ar-snap-manual-sections` provisions sha256 was
   `6f9fc28a141e57cbf04fb20e1ef7885cd2ebad199817e5d8973eba39fd629743`. If #1095 changes them, rebuild this scope.
2. Upload the objects of the three consolidated scopes (the two eCFR ones and `us-ar/manual/2026-07-16-ar-snap-manual-r2026-12-22-tier1-hhapi-gaps-consolidated`)
   to R2 (the other 59 scopes are there already).
   CI fetches every locked provisions file and the corpus the selectors name, so it fails until
   they are there.

## After merge

1. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's
   name and the run's `content_sha256`.
3. The rulespec-us pin does not move to this release now: the re-pin to
   `us-rulespec-2026-12-20-ui-hhapi` goes first.
