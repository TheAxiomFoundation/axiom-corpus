# us-rulespec-2026-12-08-az-des-ece-standards: release selector

Date: cut on 2026-12-08, from `main` f07e820d7 (the merge of axiom-corpus#1035).
`scripts/repro/us_rulespec_2026_12_08_az_des_ece_standards.py` prints the selector
`manifests/releases/us-rulespec-2026-12-08-az-des-ece-standards.json` as the repository's composer
(`axiom_corpus.corpus.successors`) renders it, and `tests/test_us_rulespec_2026_12_08_az_des_ece_standards.py`
checks it.

## What it selects

This selector takes `us-rulespec-2026-12-05-ecfr-273-paragraphs` (432 scopes), the newest cut of
rulespec-us's corpus pin line on `main`, and adds four signed and locked Arizona DES SNAP scopes:

| Scope | PR | Rows | What it holds |
| --- | --- | ---: | --- |
| `us-az/manual/2026-11-24-az-des-snap-screener-pages` | #1013 | 88 | FAA6 standards pages, among them the 200% FPL expanded categorical eligibility table (`us-az/manual/des/faa6/na-200-percent-fpl-standard`, effective 2026-03-01) |
| `us-az/policy/2026-11-24-az-des-snap-screener-pages` | #1013 | 2 | the 2026 ABAWD geographic waiver bulletin |
| `us-az/manual/2026-11-24-az-des-faa6-utility-allowance-ffy-2027` | #1013 | 2 | the FFY 2027 utility allowances |
| `us-az/manual/2025-10-30-az-des-faa6-ece-standard-ffy2026` | #1035 | 2 | the 185% FPL expanded categorical eligibility table in effect 2025-10-01 to 2026-02-28 (`us-az/manual/des/faa6/na-expanded-categorical-eligibility-standard`) |

It replaces and removes nothing and keeps the line's quality profile, `complete-expression-dates-v1`, so it
selects 436 scopes.

The base is the newest cut of the line, not the release rulespec-us pins today
(`us-rulespec-2026-10-29-ecfr-section-text`): AGENTS.md ("Release selectors") requires a new selector to
cut "from the newest selector of its line". One re-pin to this selector gives rulespec-us both the
7 CFR part 273 paragraph rows of the base and the Arizona tables.

## What changes for a reader

- The four scopes add 94 citation paths. None of them is held by any scope of the base, and the four share
  no path with each other, so no row of the base changes or is shadowed.
- The release still serves `us-az/manual/des/faa5/na-categorical-eligibility/block-4` from
  `us-az/manual/2026-07-17-faa5-recovery`, whose text reads 200% of the FPL. Of the Arizona FAA5 manual it
  selects only that scope and `2025-10-30-az-des-faa5-manual-r2026-07-15-self-contained`, which does not hold
  the path. The 2025-10-30 original `us-az/manual/2025-10-30-az-des-faa5-manual`, which holds the 185% text
  at that path, is not selected. The 185% table is served at its own FAA6 path from #1035.

## The base

`axiom_corpus.corpus.selector_lineage.line_heads`, run over the tracked selectors and
`manifests/selector-lineage-baseline.yaml` from rulespec-us's pin, returns this selector alone, and the
lineage check reports no problems. No lineage-baseline entry is needed.

Draft #1032 (`us-rulespec-2026-12-06-liheap-fy2027`) also succeeds the base. The lineage check rejects two
unrecorded successors of one selector (fork), so whichever of the two merges second re-bases on the other
and re-records its digest and withdrawn-scope exceptions.

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, the four added
  scopes, their row and locked-file counts, the selector's digest and the description's publish-only
  sentence as literals, checks that the added paths are new to the release, and checks the FAA5 block-4
  owner and its 200% text.
- Each added scope has an ed25519-attested ingest manifest and a lock naming the same files, is not in the
  withdrawn-scope ledger, and validates alone in `validate_release`.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. Allowances do not carry forward, so `manifests/withdrawn-scopes.yaml`
  records an exception for this selector on each and pins them to its digest (`30b2f1ae…2254`).
  rulespec-us#1365 is still closed without a merge (checked 2026-12-08).

Run at the cut on a corpus tree placed from the local object cache (no R2 access; all 436 scopes placed):

- `validate-release` (the CI step's command) on the whole selector: `ok`, 436 scopes, 0 errors, 541
  warnings, 58 notices. The base on the same tree: 432 scopes, 0 errors, the same 541 `missing_parent_id`
  warnings, 57 notices. The added notice is the 2 `navigation_body` findings of
  `us-az/manual/2026-11-24-az-des-snap-screener-pages` that `manifests/release-content-baseline.json` records.
- `scripts/publish_corpus.py --dry-run`: passes; 436 scopes, 22,118 artifacts, 182,481 provision rows.
- The new test: 13 passed. The lineage, release-policy and composer tests and the base's test: all pass
  except `test_the_baseline_reproduces_for_the_audited_scopes[us/manual/2026-10-12-oasdi-poms-rs]`, whose
  scope is not in the local cache and not in this selector.
- `ruff check .`, `ruff format --check` on the new files, `towncrier build --draft`: pass.

Not run locally: the whole test suite, mypy and `verify-release-coverage` (it reads production Supabase; CI
runs it only on push to main). PR CI deep-validates every tracked selector and runs the whole test suite.
CI does not run the publication dry run; `publish.yml` repeats deep validation after reading the staged R2
objects back, before it signs. This change adds no lock.

## After merge

1. Dispatch `publish.yml` on `main` with this release. Merging a selector does not publish it. **Publish
   only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name and
   the run's `content_sha256`. Do not mirror from a run that failed.
3. Once the mirror has succeeded, re-pin rulespec-us to this release with that `content_sha256`, and move
   its `axiom_corpus_ref` to a main commit at or after the release's signed provenance. rulespec-us is
   the only intended consumer of this release.
