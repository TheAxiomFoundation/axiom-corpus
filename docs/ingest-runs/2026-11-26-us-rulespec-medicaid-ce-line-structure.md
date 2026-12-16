# us-rulespec-2026-11-26-medicaid-ce-line-structure: release selector

Date: cut on 2026-11-30. The name's date, 2026-11-26, is the day both successor scopes were first
built; the statute scope was signed and locked on 2026-11-29.
`scripts/repro/us_rulespec_2026_11_26_medicaid_ce_line_structure.py` prints the selector
`manifests/releases/us-rulespec-2026-11-26-medicaid-ce-line-structure.json` as the repository's
composer (`axiom_corpus.corpus.successors`) renders it, and
`tests/test_us_rulespec_2026_11_26_medicaid_ce_line_structure.py` checks it.

## What it selects

This selector takes `us-rulespec-2026-11-14-cms-smd-26-006` (432 scopes), the newest cut of
rulespec-us's corpus pin line on `main` when this selector was cut, and replaces two scopes with signed
successors at the same citation paths:

| Pair | Replaced scope | Successor | Rows | What the successor changes |
| --- | --- | --- | ---: | --- |
| `us/regulation` | `2026-06-29-cms-2454-ifc-42-cfr-435-community-engagement-corrected-r2026-07-24-self-contained` | `…-r2026-11-26-fr-page-markers` | 14 | 42 CFR 435.550-435.563: no Federal Register page markers or hard wraps (`docs/ingest-runs/2026-11-26-us-cms-2454-435-fr-page-markers.md`, axiom-corpus#1018) |
| `us/statute` | `2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained` | `…-r2026-11-26-line-structure` | 12 | 42 U.S.C. 1396a(xx) as Pub. L. 119-21 quotes it: each element on its own line, no Statutes at Large page markers, margin notes or amendatory quotes (`docs/ingest-runs/2026-11-26-us-pl-119-21-1396a-xx-line-structure.md`, axiom-corpus#1017) |

It keeps the base's other 430 scopes and the line's quality profile, `complete-expression-dates-v1`, so
it selects 432. Never select a replaced scope together with its successor: they share every citation
path.

rulespec-us `main` pins `us-rulespec-2026-10-29-ecfr-section-text` (276 scopes). This selector holds 272
of them and a successor of each of the other four. Two are the scopes above. The line's 2026-11-24 cut
replaced the other two with consolidated successors that hold every citation path
(`docs/ingest-runs/2026-11-24-us-rulespec-tier1-source-text.md`):

| Pair | Pin scope | Successor |
| --- | --- | --- |
| `us-co/statute` | `2026-07-19-rulespec-us-co-title-39-consolidated` | `…-r2026-10-07-w6-title-10-consolidated` |
| `us-wa/regulation` | `2026-06-25-388-450-r2026-07-15-self-contained` | `…-r2026-10-07-388-400-424-470-w6-110-15-182-consolidated` |

It keeps a version of every pair the pin selects.

## Why

The encoder reads source text through rulespec-us's pin. The replaced regulation scope carries Federal
Register page markers inside 42 CFR 435 text and breaks lines mid-sentence, and the replaced statute
scope carries Statutes at Large page markers, margin notes and quotation marks around amendatory text
inside section 1902(xx). An encoding of those provisions reads that noise as source text. The successors
keep the same citation paths and expression dates without it, so modules that cite these paths read
clean text once rulespec-us pins this release.

## The base

`axiom_corpus.corpus.selector_lineage.line_heads`, run over the tracked selectors and
`manifests/selector-lineage-baseline.yaml` of `origin/main` 451c58034, returns one head for the line
through the pin, `us-rulespec-2026-11-14-cms-smd-26-006`. With this selector in place, it returns this
selector alone, and the lineage check reports no problems. No lineage-baseline entry is needed. Of the
open pull requests, only drafts #980, #819 and #746 add selectors, and none of them succeeds the base
(checked 2026-11-30). The description names the base first, so the lineage check compares this cut with
it.

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, both swaps, the
  row counts, the selector's digest and the description's publish-only sentence as literals, so a
  change to the reproducer cannot also change what the test checks for them.
- The reproducer takes no arguments, prints the selector to stdout and opens no output file.
  With any argument, it exits with status 2 before rendering and leaves stdout empty.
  In a checkout's `manifests/releases`, the composer checks the parsed base against `HEAD` and
  requires the new cut to match the committed selector byte for byte.
- The selector equals the base with exactly the two swaps, stays sorted, and holds every scope of the
  pin or the successor the two tables above name.
- Each successor has an ingest manifest in the form of an ed25519 attestation and a lock that names the
  same files and sha256s: the scope's coverage, inventory and provisions and at least one source, 34 and
  4 files in all. The test checks that structure, and CI's lock audit verifies the signatures. The test
  reads each scope's provisions only when their bytes match its lock. Neither successor is in the
  withdrawn-scope ledger, and each holds exactly the citation paths of the scope it replaces (14 and
  12), each with text. The regulation successor has no `[[Page N]]` marker (the replaced scope has 9).
  The statute successor has no `N STAT. N` marker and no curly double quotation mark (the replaced scope
  has 16 and 223); it keeps the law's own single quotation marks. Each successor validates alone in
  `validate_release` with strict warnings, with no error, warning or notice.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. Allowances do not carry forward, so `manifests/withdrawn-scopes.yaml`
  records an exception for this selector on each and pins them to its digest (`db1d3eba…859e`).
  rulespec-us#1365, which was to re-point the modules citing them, is still closed without a merge
  (checked 2026-11-30). The first cut in the line after that re-pointing lands drops them.
- The reproducer refuses a base that does not select a replaced scope.

Run at the first commit, on a host whose free disk was below its line for local tests: the lineage
check, and the test's functions as they then stood, called without pytest, with the successor validation
reading the regulation scope's artifacts from the worktree that built them. Functions and assertions
added since then run only in PR CI. Not run on this checkout: pytest, mypy, `towncrier check`, the
whole-selector `validate-release` (432 scopes), the R2 checks and `publish_corpus.py --dry-run`. PR CI
runs pytest, mypy, a draft towncrier build and `content-check`, deep-validates every tracked selector,
and checks each file it fetches against its lock's sha256. This change adds no lock, so CI's check that
R2 serves each new lock entry has nothing to read. CI does not run the publication dry run;
`publish.yml` repeats deep validation after reading the staged R2 objects back, before it signs.

## Coordination

- #980 (draft, last updated 2026-11-05) cuts a selector from the pin. If it is revived, it re-bases on
  the newest cut of the line, reruns its reproducer and re-records its digest and exceptions. It edits
  `manifests/withdrawn-scopes.yaml`, so it conflicts with this cut's ledger entries until then.
- rulespec-us#2500 re-pins to `us-rulespec-2026-11-14-cms-smd-26-006` and #2196 to
  `us-rulespec-2026-11-11-cms-w6-federal-guidance`, both drafts. This selector is the first one's
  successor by two swaps, so one re-pin to it replaces both. They close unmerged once that re-pin's pull
  request is open and carries what they hold. The re-pin meets what blocks #2500, which its description
  records: signed encoding manifests that attest the current pin, and a us-de waiver record.
  TheAxiomFoundation/.github#152 tracks the waiver part and names a second module,
  `us/regulations/7-cfr/273/24.yaml`. #2501 is stacked on #2500's branch and re-bases first.
- rulespec-us's waiver ledger holds active records for `us/regulations/42-cfr/435/552`, `555`, `556`,
  `558` and `561` and `us/statutes/42/1396a/xx`. Each fingerprints an outcome computed with the replaced
  text, so it can move under this release: the re-pin measures them again.
- rulespec-us#2238 (draft, head 078e185c3) quotes the replaced text in three proofs: the page-marker
  rules of 42 CFR 435.554 (`[[Page 33472]]`) and 435.558 (`[[Page 39031]]`), and 1396a(xx)(9)(B)'s
  "‘ educational program ’", which the successor spaces as "‘educational program’". Those proofs cannot
  match once rulespec-us pins this release, so whichever lands second accounts for them.

## After merge

1. Dispatch `publish.yml` on `main` with this release. Merging a selector does not publish it. **Publish
   only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name and
   the run's `content_sha256`. Do not mirror from a run that failed: a run whose registration fails can
   leave a signed object and an artifact, and the mirror checks neither the run's conclusion nor the
   registration.
3. Once the mirror has succeeded, re-pin rulespec-us to this release with that `content_sha256`, and move
   its `axiom_corpus_ref` to a main commit at or after the release's signed provenance. rulespec-us is
   the only intended consumer of this release.
