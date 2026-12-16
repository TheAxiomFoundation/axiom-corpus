# us-rulespec-2026-12-15-ecfr-273-4-stored-text: release selector

Date: cut on 2026-12-15, from `main` 80cf3144d plus the ingest branch it needs,
`claude/ecfr-273-2-8-ingest` (#1055).
`scripts/repro/us_rulespec_2026_12_15_ecfr_273_4_stored_text.py` prints the selector
`manifests/releases/us-rulespec-2026-12-15-ecfr-273-4-stored-text.json` as the repository's composer
(`axiom_corpus.corpus.successors`) renders it, and
`tests/test_us_rulespec_2026_12_15_ecfr_273_4_stored_text.py` checks it.

## What it selects

This selector takes `us-rulespec-2026-12-09-co-ccap-mn-msa` (437 scopes), the newest cut of
rulespec-us's corpus pin line on `main`, and replaces one scope (437 scopes):

| Change | Scope | Design |
| --- | --- | --- |
| replaces `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs` | `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs` | `docs/ecfr-paragraph-units.md` (#1054) |

It keeps the line's quality profile, `complete-expression-dates-v1`. It selects neither text
successor on its own and not the self-contained scope: the paragraph successor holds every section row.

## Why

rulespec-us pins `us-rulespec-2026-10-29-ecfr-section-text`. Its signed module for 7 CFR 273.4 cites
the section body that release holds. #1028 re-rendered 273.2, 273.4 and 273.8 from the same eCFR XML
(2026-04-29) with the footnote placement the publisher prints; for 273.4 that moved three footnote
texts and changed three markers, 12 characters in all, and added 72 paragraph rows below the section.
The module's attestation then cannot carry across a re-pin: the rows around its citation differ, and
its proof excerpts are not in the re-rendered body. An encode of the section against the new text
was refused.

The replacement scope keeps the stored 273.4 body, byte for byte, and makes no paragraph rows below
it. 273.2 and 273.8 keep the re-rendered bodies of #1028.

## What changes for a reader

- `us/regulation/7/273/4`: the body is again the stored one (sha256 `846140bd…`, 22,614 characters)
  in place of the re-rendered one (22,626 characters). The 72 paths below it are no longer served.
  No rulespec-us module cites a path below 273.4.
- Every other row of the replaced scope is carried with the same heading and body, 273.2, 273.8 and
  the 459 rows below 273.7 included.
- No new path: every path of the new scope is a path of the scope it replaces.
- The footnote placement of 273.4 is therefore the older one on this line until the module is encoded
  again on the re-rendered text; the next cut then selects the #1028 form.

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, the swap, the
  digest and the publish-only sentence as literals, and checks the stored 273.4 body against the
  2026-10-29 line's scope, the carried rows and the absent paragraph rows.
- The new scope has an ed25519-attested ingest manifest and a lock naming the same files, is not in the
  withdrawn-scope ledger, and validates alone.
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. `manifests/withdrawn-scopes.yaml` records an exception for this
  selector on each and pins them to its digest (`8acb6c0b…42d9`). rulespec-us#1365 is still closed
  without a merge (checked 2026-12-15).
- `validate-release` on a tree placed from the local object cache: `ok`, 437 scopes, 0 errors, 541
  warnings, 58 notices, the same warning and notice counts as the base.
- No other selector on `main` or in an open PR names `us-rulespec-2026-12-09-co-ccap-mn-msa` as its
  predecessor (checked 2026-12-15: #1032, #980, #819 and #746 name older cuts). A cut from the same
  base that merges first makes this one a fork; it must then be re-cut on that selector.

## After merge

1. Merge the ingest branch first (this branch contains it).
2. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
3. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name and
   the run's `content_sha256`.
4. The rulespec-us re-pin is a separate decision.
