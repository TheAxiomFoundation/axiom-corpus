# us-rulespec-2026-12-09-co-ccap-mn-msa: release selector

Date: cut on 2026-12-09, from `main` 6ff7ae198 plus the two ingest branches it needs:
`claude/co-8-ccr-1403-1-current-edition` and `claude/mn-manual-recovery-msa-path`.
`scripts/repro/us_rulespec_2026_12_09_co_ccap_mn_msa.py` prints the selector
`manifests/releases/us-rulespec-2026-12-09-co-ccap-mn-msa.json` as the repository's composer
(`axiom_corpus.corpus.successors`) renders it, and `tests/test_us_rulespec_2026_12_09_co_ccap_mn_msa.py`
checks it.

## What it selects

This selector takes `us-rulespec-2026-12-08-az-des-ece-standards` (436 scopes), the newest cut of
rulespec-us's corpus pin line on `main`, replaces two scopes and adds one (437 scopes):

| Change | Scope | Run note |
| --- | --- | --- |
| replaces `us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated` | `us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754` | `2026-12-09-co-8-ccr-1403-1-current-edition.md` |
| replaces `us-mn/manual/2026-07-13-recovery` | `us-mn/manual/2026-07-13-recovery-r2026-12-09-msa-path-fix` | `2026-12-09-mn-manual-recovery-msa-path.md` |
| adds | `us-mn/manual/2026-06-27-mn-dhs-msa-revised-sections-2026-01` (signed 2026-07-21, #143/#144) | — |

It keeps the line's quality profile, `complete-expression-dates-v1`.

## Why

A source-staleness triage of rulespec-us (2026-12-09) found two modules whose cited corpus text is wrong:

- `us-co/regulations/8-ccr-1403-1/3.111/h-low-income-eligibility-guidelines.yaml`: the line serves
  8 CCR 1403-1 ruleVersionId 11042 (2023), where `3.111` composes to the whole rulebook with the October
  2022 table. After the swap it is §3.111 of ruleVersionId 12754 (effective 2026-10-15), with the H.2
  table (through 2026-09-30) that the module encodes and the H.3 table (from 2026-10-01). This also does
  the swap #888 asks for on this line, with the current edition in place of 11042's sections.
- `us-mn/policies/dhs/combined-manual/0020-21/msa-assistance-standards-2026.yaml`: the line serves the
  whole 08/2020 Combined Manual at `us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01`,
  because the July recovery filed it there. After the swap and the addition, the path is the DHS MSA
  revised sections PDF issued 01/2026.

## What changes for a reader

- Colorado: only rows under `us-co/regulation/8-ccr-1403-1` change: the consolidated scope's 76 rows of
  11042 (a bodyless `3.111` root over 75 page rows) go, and 50 rows of 12754 (a root, §§3.100 to 3.147,
  `editors-notes`) come in. The other 174 rows of the replaced
  scope are carried with the same headings and bodies. rulespec-us cites only `8-ccr-1403-1/3.111`
  under that root.
- Minnesota: `us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01` and its pages now come from
  the 01/2026 PDF (9 rows) instead of the 2020 manual (1,354 rows). rulespec-us cites only the root
  path. The rest of the recovery scope (the whole manual at
  `us-mn/manual/recovery/release-scope-us-mn-manual-2026-05-27-mn-combined-manual`) is carried.
- No new path is held by another selected scope.

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, the swaps, the
  addition, the digest and the publish-only sentence as literals, and checks the carried Colorado rows,
  the dropped Minnesota paths and the 2026 MSA amounts.
- Each new scope has an ed25519-attested ingest manifest and a lock naming the same files, is not in
  the withdrawn-scope ledger, and validates alone.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. `manifests/withdrawn-scopes.yaml` records an exception for this
  selector on each and pins them to its digest (`dc6dc4c4…9e47`). rulespec-us#1365 is still closed
  without a merge (checked 2026-12-09).
- `validate-release` on a tree placed from the local object cache: `ok`, 437 scopes, 0 errors, 541
  warnings, 58 notices, the same warning and notice counts as the base.
- Draft #1032 (`us-rulespec-2026-12-06-liheap-fy2027`) succeeds an older cut of the line; whichever
  of the two merges second re-bases on the other and re-records its digest and exceptions.

## Review fixes (2026-12-09)

- The Colorado successor was re-extracted with two rules (line-break hyphens closed up, 67 joins; the
  repeated income-table header dropped on PDF pages 42 and 43), re-signed and re-locked. The scope name
  is unchanged, so the selector and its digest are unchanged. Re-run on the new bytes:
  `validate-release` ok (0 errors, 541 warnings, 58 notices), publication dry run passes, tests pass.
- The Minnesota text at `…/msa-revised-sections-2026-01` is a DHS draft attachment (cover: "DRAFT /
  PROPOSED CHANGES"). Its 7 values agree with issued sources; see
  `docs/ingest-runs/2026-12-09-mn-manual-recovery-msa-path.md`.

## After merge

1. Merge the two ingest branches first (this branch contains them), with their `corpus push`.
2. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
3. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name and
   the run's `content_sha256`.
4. The rulespec-us re-pin is a separate decision. The Colorado module then needs a re-encode for the
   H.3 table and its excerpt lead words ("Through September 30, 2026").
