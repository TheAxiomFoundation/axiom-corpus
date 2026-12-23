# 2026-12-23: us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources

The corrected pin release for rulespec-us. It holds the scope set of
`us-rulespec-2026-12-22-tier1-hhapi-gaps` (909 scopes) and supersedes it. **12-22 is never
activated or pinned.** It stays registered (publish run 50858606623, content_sha256
`be5e738e…2ebd`) and `manifests/successor-source-paths.yaml` records it as `known_bad`, so the
activation gate refuses it (`known_bad_selector`).

## Why

The rulespec-us re-pin guard proof found that rulespec-us cannot carry six signed attestations
from 12-20 to 12-22: the corpus rows `us-ar/manual/dhs/snap-policy-manual/page-N` for pages 120,
371, 383, 393, 514 and 527 were refused with `successor-source-document-differs`. The rows and the source PDF bytes
(`c0caf435…`) are the same, but `scripts/consolidate_release_scopes.py` had moved every source
tree to `<target>/<source_version>/`, so the source path relative to the scope root changed from
`official-documents/ar-dhs-snap-policy-manual.pdf` to
`2026-07-16-ar-snap-manual/official-documents/ar-dhs-snap-policy-manual.pdf`. The carry rule
(axiom-encode `corpus_attestation_carry.py`, `_successor_pair`) requires the same relative path.

Measured against 12-20 with the new check (`axiom_corpus.corpus.source_path_succession`), 12-22
moves 825 rows with the same bytes: the Arkansas page scope 810, eCFR 24 CFR 5 9 and 24 CFR 982 6.
Only the Arkansas page scope has signed manifests on rulespec-us `main` (6 manifests, 12 rows).
The Texas no-DART copy is nested too, but its source scope is new in 12-22, so no row moves.
18 earlier lineage steps moved rows the same way (12-20 itself 2,589 rows); no signed manifest
cites their predecessors, so they are recorded as `accepted` history.

## The rule

- `consolidate_release_scopes.py --incumbent SOURCE_VERSION`: an incumbent (a source scope the
  base release selects) keeps its source tree at the target root, so its rows keep their
  relative source paths. Other sources go under `<target>/<source_version>/`. It refuses two
  incumbents with different bytes at one path, and a nested folder that an incumbent tree
  already holds at the root. An incumbent that is itself a consolidation keeps its own nested
  folders, so 12-20's nested paths stay stable after the re-pin.
- `validate-release` error `successor_source_path_moved`: every row a selector moves against
  its lineage predecessor with the same source bytes and a new relative path. It checks all rows,
  not only rows cited by signed manifests (the corpus repository cannot see them).
  `manifests/successor-source-paths.yaml` records 19 selectors: 18 earlier ones (`accepted`) and
  12-22 (`known_bad`, 825 rows). Each citation path counts once.
- The activation gate (`scripts/check_release_gate.py`, check `known_bad_selector`) refuses to
  activate a `known_bad` selector. See docs/release-gate-policy.md, "Successor source paths".
- `tests/test_source_path_succession.py` pins the known-bad case: without its record, 12-22 fails
  with exactly 825 errors (810 + 9 + 6), and the six refused pages are among them.

## What changes against 12-22

Only the three consolidated scopes, rebuilt with the incumbent kept at the root:

| Scope (new) | Incumbent at the root | Nested source |
| --- | --- | --- |
| `us-ar/manual/2026-07-16-ar-snap-manual-r2026-12-23-tier1-hhapi-gaps-consolidated` | `2026-07-16-ar-snap-manual` (04/02 pages, 810 rows, 8 files) | `2026-12-21-ar-snap-manual-sections` (890 sections, 8 files) |
| `us/regulation/2026-12-18-hhapi-federal-gaps-title-24-part-5-r2026-12-23-tier1-hhapi-gaps-consolidated` | `2026-12-18-hhapi-federal-gaps-title-24-part-5` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-5` |
| `us/regulation/2026-12-18-hhapi-federal-gaps-title-24-part-982-r2026-12-23-tier1-hhapi-gaps-consolidated` | `2026-12-18-hhapi-federal-gaps-title-24-part-982` | `2026-12-20-tier1-core-programs-ecfr-title-24-part-982` |

The Arkansas sections stay nested because the two editions share file names with different
bytes (the policy manual PDF is `c0caf435…` in the 04/02 edition and `764475be…` in the 07/01
edition). Every row is the same as in the 12-22 scope except `id`, `parent_id`, `version` and
`source_path`; the rows keep their order. The other 906 scopes, including the Texas no-DART copy,
are unchanged. Everything 12-22's run note says about content (two Arkansas editions, the DART
drop, the DC title 47 scope not selected, the withdrawn ME/MI/MN exceptions) holds for this cut:
docs/ingest-runs/2026-12-22-us-rulespec-tier1-hhapi-gaps.md.

Rebuild (each needs its sources locally):

```
scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction us-ar \
  --document-class manual \
  --target-version 2026-07-16-ar-snap-manual-r2026-12-23-tier1-hhapi-gaps-consolidated \
  --source-version 2026-07-16-ar-snap-manual \
  --source-version 2026-12-21-ar-snap-manual-sections \
  --incumbent 2026-07-16-ar-snap-manual \
  --include-citation-from 2026-12-21-ar-snap-manual-sections=<path>   # one per section row
scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction us \
  --document-class regulation \
  --target-version 2026-12-18-hhapi-federal-gaps-title-24-part-<n>-r2026-12-23-tier1-hhapi-gaps-consolidated \
  --source-version 2026-12-18-hhapi-federal-gaps-title-24-part-<n> \
  --source-version 2026-12-20-tier1-core-programs-ecfr-title-24-part-<n> \
  --incumbent 2026-12-18-hhapi-federal-gaps-title-24-part-<n>
```

The section rows are the `kind: section` rows of `2026-12-21-ar-snap-manual-sections` (890).
All three scopes are signed and locked (recorded command
`rebuild: see docs/ingest-runs/2026-12-23-us-rulespec-tier1-hhapi-gaps-stable-sources.md`).

## Selector and lineage

- `scripts/repro/us_rulespec_2026_12_23_tier1_hhapi_gaps_stable_sources.py` composes it from
  `us-rulespec-2026-12-20-ui-hhapi` with
  `docs/ingest-runs/2026-12-23-us-rulespec-tier1-hhapi-gaps-stable-sources-scopes.tsv` (the
  12-22 list with the three `replace` rows changed).
- 12-20 now has two successors. `manifests/selector-lineage-baseline.yaml` records the fork: the
  line continues through 12-23; 12-22 is a dead end.
- `manifests/withdrawn-scopes.yaml` pins the selector digest and adds an exception for this
  selector on each of the three ME, MI and MN 2026-07-13 recovery scopes, as for 12-22.

## Checks

- `tests/test_us_rulespec_2026_12_23_tier1_hhapi_gaps_stable_sources.py`: the 12-22 cut checks
  for this selector, plus: every replaced row keeps its relative source path; the cut moves no
  row against 12-20; the six cited Arkansas pages keep `official-documents/ar-dhs-snap-policy-manual.pdf`
  at the locked sha256 `c0caf435…`; it is 12-22 with only the three consolidated scopes rebuilt.
- `successor_source_path_moved` against 12-20: 0.
- `validate-release`: ok, 0 errors, 541 warnings (the same warnings as 12-22). The content baseline records the new Arkansas scope with the same one finding as the 12-22 scope (`navigation_prefixed_body` on snap-nutrition-waiver block-1).

## Gate before the pull request leaves draft

For this cut and every later cut that replaces or consolidates a scope: the rulespec-us re-pin
session runs the guard carry dry run against the built release objects and must report 0 new
refusals against the release rulespec-us pins (12-20). Record its result here.

Result (2026-12-21, test-key dry run): **0 new refusals against 12-20.** The re-pin session ran
`corpus-attestation-carry --json` (axiom-encode verifier 63ae16cdb) against a release object built
from this branch at cdf2354e0 with the publish code path and signed with a throwaway key; the real
corpus key verified the older attested releases. 661 carried, 1 malformed and 1,306 without an
attestation, identical to the 12-20 baseline; the six Arkansas pages carried through the 12-23
consolidated scope. Not covered: the real release signature and the guard-only checks (head-tree
binding, manifest signatures, producer and waiver checks). They run against the published object
before the re-pin.

## Before merge

1. The gate above has passed.
2. Upload the objects of the three new scopes to R2 (approval in the session, as usual).

## After merge

1. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's
   name and the run's `content_sha256`.
3. The rulespec-us pin does not move here: the coordinator decides the move from 12-20 with
   the re-pin session.
