# us-rulespec-2026-12-20-ui-hhapi: release selector

Date: cut on 2026-12-20 from `main` 7babf8e95.
`scripts/repro/us_rulespec_2026_12_20_ui_hhapi.py` prints the selector
`manifests/releases/us-rulespec-2026-12-20-ui-hhapi.json` as the repository's composer
(`axiom_corpus.corpus.successors`) renders it from the change list
`docs/ingest-runs/2026-12-20-us-rulespec-ui-hhapi-scopes.tsv`, and
`tests/test_us_rulespec_2026_12_20_ui_hhapi.py` checks it.

## What it selects

This selector takes `us-rulespec-2026-12-19-trust-income-tax` (440 scopes), the newest cut of
rulespec-us's corpus pin line on `main`, keeps 430 of its scopes, replaces 10 and adds 410
(850 scopes). It keeps the line's quality profile, `complete-expression-dates-v1`.

| Source | Merged in | Signed scopes | Selected as their own scope | In a consolidated scope | Not selected |
| --- | --- | --- | --- | --- | --- |
| UI benefits waves 1, 1b and 2, 3, 4 | #1008, #1010, #1011, #1012 | 109 | 94 | 15 | 0 |
| UI Tier 1 gaps at PolicyEngine-US 2.239.12 | #1088 | 94 | 92 | 2 | 0 |
| Household-API sources | #1074–#1078, #1080, #1081 | 228 | 220 | 7 | 1 |

### Consolidated scopes

`scripts/consolidate_release_scopes.py` merged each group of scopes that share citation paths
into one scope. Almost all shared paths are empty parent rows (a collection, title, volume or
part) that each scope carries to stay self-contained; the release check refuses two scopes of
one layer that carry the same path. The ten pin-line scopes listed first are replaced by their
consolidated successor, which keeps every row of the replaced scope unchanged (the test checks
each row, apart from `id`, `parent_id`, `version` and `source_path`, which follow the scope).

| Pair | Pin-line scope replaced | Scopes merged into it |
| --- | --- | --- |
| us/guidance | `2026-03-10-cms-original-medicare-part-a-b` | `2026-12-18-hhapi-federal-docs` (28 shared rows identical, 1 differs: the pin-line row is kept) |
| us/regulation | `…-title-26-part-1-r2026-12-19-trust-income-tax-consolidated` | `2026-12-18-hhapi-federal-gaps-title-26-part-1` |
| us/regulation | `2026-10-06-w6-federal-ecfr-closure-title-45-part-155` | `2026-12-18-hhapi-federal-gaps-title-45-part-155` |
| us/rulemaking | `2026-08-03-rulespec-tariff-rulemaking-union` | two household-API Federal Register notices (CN income eligibility, NSLP payments) |
| us-hi/statute | `2026-07-16-pit-east-us-hi-volume-04-chapter-235` | UI HRS chapter 383 |
| us-ia/statute | `…-title-x-chapter-422-r2026-07-24-immutable` | UI Iowa Code chapter 96 |
| us-il/regulation | `…-title-086-part-00100-r2026-10-07-w6-title-023-089-consolidated` | UI 56 Ill. Adm. Code 2865 and 2920 |
| us-md/regulation | `2026-09-10-ssi-state-supplement-publication-…-consolidated` | UI COMAR publication |
| us-or/regulation | `2026-09-10-tanf-state-policy-manual-chapter-461-…-consolidated` | UI OAR chapter 471 division 30 |
| us-wa/regulation | `2026-06-25-388-450-…-w6-110-15-182-consolidated` | UI WAC 192-170, 192-180, 192-190 and gaps WAC 192-100, 192-270 |
| us-ca/form | (new) `2026-12-20-ui-hhapi-form-ca-consolidated` | household-API `archive-live` and `state-docs` (12 shared rows identical, 1 differs: the `archive-live` row is kept) |
| us-ri/statute | (new) `2026-12-20-ui-statute-ri-consolidated` | UI R.I. Gen. Laws 28-42 and 28-44 |
| us-sc/statute | (new) `2026-12-20-ui-statute-sc-consolidated` | UI S.C. Code 41-27 and 41-35 |
| us-wa/statute | (new) `2026-12-20-ui-statute-wa-consolidated` | UI RCW 50.04 and 50.20 |

The 14 consolidated scopes are signed and locked (recorded command
`rebuild: see docs/ingest-runs/2026-12-20-us-rulespec-ui-hhapi.md`), and their 42 new objects
are in R2 (1,521 others were already there). Rebuild: run
`scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction <j> --document-class <c>
--target-version <target> --source-version <pin-line scope> --source-version <new scope> …`
with `--prefer-all-duplicates-from <pin-line scope>` (us-ca/form: the `archive-live` scope);
us-il and us-wa regulation need no preference because their shared rows are identical.
`content-check`: 2 navigation findings, both the rows the pin-line CMS scope already records
(`block-29`, `block-30`), recorded for the consolidated scope in
`manifests/release-content-baseline.json`. The consolidated scopes add no unique citation
path, so the citation-path ratchet does not change.

### Not selected

`us-ar/manual/2026-12-18-hhapi-impersonation` is the Arkansas SNAP Policy Manual in a later
edition (628 pages) than the pin line's `us-ar/manual/2026-07-16-ar-snap-manual` (590 pages),
under the same page paths: 586 of the 590 shared pages differ and the page numbers shift.
rulespec-us modules cite the selected edition's pages, so changing the edition is a re-pin
decision, not part of this cut.

**Correction (2026-12-21).** The 12-18 scope is not a later edition: its PDF is a 2022 edition
of the manual, older than the pin line's 04/02/2026 edition. The current edition (07/01/2026) is
`us-ar/manual/2026-12-21-ar-snap-manual-sections` (axiom-corpus#1095); see
`docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps.md`.

## Why

The UI scopes are the unemployment insurance benefit law, regulations and agency documents
that PolicyEngine-US 2.239.12 cites (TheAxiomFoundation/axiom-corpus#1050); the household-API
scopes are the sources its encoding queue cites. Both were signed, locked and merged, but no
selector carried them, so rulespec-us could not pin them.

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, the
  counts, the digest and the publish-only sentence as literals, checks that every new scope has
  an ed25519-attested manifest and a lock naming the same files and is not withdrawn, and checks
  that each consolidated successor keeps every row of the scope it replaces.
- Selector lineage (`tests/test_selector_lineage_repository.py`,
  `tests/test_selector_lineage_prose_repository.py`): pass. No pair of the base is dropped.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. `manifests/withdrawn-scopes.yaml` records an exception for this
  selector on each and pins them to its digest (`4459fad1…9346`). rulespec-us#1365 is still
  closed without a merge (checked 2026-12-20).
- `validate-release` with the base on the same tree: `ok`, 850 scopes, 0 errors, 541 warnings
  (`missing_parent_id`, the same count as the base), 95 notices (base: 58).
- No other selector on `main` or in an open PR names `us-rulespec-2026-12-19-trust-income-tax`
  as its predecessor (checked 2026-12-20: #1032, #819 and #746 name older cuts). A cut from the
  same base that merges first makes this one a fork; it must then be re-cut on that selector.

## After merge

1. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's
   name and the run's `content_sha256`.
3. The rulespec-us re-pin is a separate decision.
