# us-rulespec-2026-12-05-ecfr-273-paragraphs: release selector

Date: cut on 2026-12-05, from `main` 6ca013549 (the merge of axiom-corpus#1028).
`scripts/repro/us_rulespec_2026_12_05_ecfr_273_paragraphs.py` prints the selector
`manifests/releases/us-rulespec-2026-12-05-ecfr-273-paragraphs.json` as the repository's composer
(`axiom_corpus.corpus.successors`) renders it, and `tests/test_us_rulespec_2026_12_05_ecfr_273_paragraphs.py`
checks it.

## What it selects

This selector takes `us-rulespec-2026-11-26-medicaid-ce-line-structure` (432 scopes), the newest cut of
rulespec-us's corpus pin line on `main` when this selector was cut, and replaces the two scopes that hold
7 CFR part 273 with the paragraph successors that axiom-corpus#1028 signed and locked
(`docs/ingest-runs/2026-12-04-ecfr-273-paragraph-successors.md`):

| Pair | Replaced scope | Successor | Rows | What the successor changes |
| --- | --- | --- | ---: | --- |
| `us/regulation` | `2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained` (16 rows) | `…-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs` | 1,390 | re-renders 7 CFR 273.2, 273.4 and 273.8 from eCFR XML as of 2026-04-29; adds 1,374 paragraph rows |
| `us/regulation` | `2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text` (1,073 rows) | `…-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs` | 2,168 | re-renders 7 CFR 273.21 from the XML its predecessor holds; adds 1,095 paragraph rows |

It keeps the base's other 430 scopes and the line's quality profile, `complete-expression-dates-v1`, so it
selects 432. Never select a replaced scope together with its successor: each successor holds every citation
path of the scope it replaces.

It does not select:

- the intermediate section-text successors `…-r2026-12-04-ecfr-273-text` of either scope. Each paragraph
  successor is built on one of them and holds all of its rows, so selecting both would fail
  `duplicate_release_citation`;
- the paragraph scopes of axiom-corpus#1027 (`…-r2026-12-02-ecfr-paragraphs` directly on the two replaced
  scopes). #1027 closed without a merge, and its rows were built on the old bodies of the four sections.

rulespec-us `main` pins `us-rulespec-2026-10-29-ecfr-section-text` (276 scopes). This selector holds 270 of
them and a successor of each of the other six: the two above, the two Medicaid community engagement scopes
of the 2026-11-26 cut, and the `us-co/statute` and `us-wa/regulation` consolidated successors of the
2026-11-24 cut. It keeps a version of every pair the pin selects.

## What changes for a reader

Against the replaced scopes, measured on the locked bytes:

- Every citation path of each replaced scope is in its successor. The successors add 2,469 paragraph paths
  (`us/regulation/7/273/<section>/<paragraph>/…`).
- Only four section bodies change: `us/regulation/7/273/2`, `/4` and `/8` in the snap scope and
  `us/regulation/7/273/21` in the recovery scope. Every other row keeps its body. The test pins the old and
  new sha256 of each of the four bodies.
- 7 CFR 273.4 now prints each footnote reference as `[1]` and the footnote text after the section text,
  as eCFR does. 273.2(i) and 273.21(j) gain a flush paragraph, and 273.8(h) gains its table.

## Why

The encoder reads source text through rulespec-us's pin. The replaced scopes miss regulation text in
273.2, 273.8 and 273.21 and place 273.4's footnotes inside its paragraphs, and they hold no paragraph rows,
so modules can cite only whole sections of part 273. The successors fix the four bodies and give a
citation path to each paragraph eCFR prints, with nine intentional exclusions that stay section-only:
273.8(e), 273.8(h) and 273.18(b) to (g) and (k), with their descendants (an id eCFR prints twice, and the
table rule; see `docs/ecfr-paragraph-units.md`).

## The base

`axiom_corpus.corpus.selector_lineage.line_heads`, run over the tracked selectors and
`manifests/selector-lineage-baseline.yaml` from rulespec-us's pin, returns this selector alone, and the
lineage check reports no problems. No lineage-baseline entry is needed. The description names the base
first. Of the open pull requests, only drafts #980, #819 and #746 add selectors, and none of them succeeds
the base (checked 2026-12-05).

## Checks

- The reproducer matches the committed selector byte for byte. The test pins the base, both swaps, the row
  counts, the four changed bodies' sha256, the selector's digest and the description's publish-only
  sentence as literals.
- The selector equals the base with exactly the two swaps, stays sorted, and holds every scope of the pin
  or the successor named above. It selects no part 273 scope other than the two successors, and neither
  the intermediate text scopes nor #1027's scopes.
- Each successor has an ed25519-attested ingest manifest and a lock naming the same files (8 and 20). CI's
  lock audit verifies the signatures. Neither successor is in the withdrawn-scope ledger. Each validates
  alone in `validate_release`; the recovery successor keeps its predecessor's nine recorded
  `navigation_body` findings (`manifests/release-content-baseline.json`).
- The selector keeps the line's three withdrawn scopes, `us-me`, `us-mi` and `us-mn`
  `statute/2026-07-13-recovery`. Allowances do not carry forward, so `manifests/withdrawn-scopes.yaml`
  records an exception for this selector on each and pins them to its digest (`ce7bc651…0572`).
  rulespec-us#1365 is still closed without a merge (checked 2026-12-05).

Run at the cut, on a corpus tree placed from a local object cache: the new test (16 passed), the lineage
check, and `validate-release` on 429 of the 432 scopes with and without the swap (the same 541 warnings and
54 notices). The three scopes left out were not in that cache and are unchanged from the base. Not run
there: the whole suite, mypy, whole-selector validation and `publish_corpus.py --dry-run`.

PR CI deep-validates every tracked selector and runs the whole test suite. CI does not run the publication
dry run; `publish.yml` repeats deep validation after reading the staged R2 objects back, before it signs.
This change adds no lock, so CI's check that R2 serves each new lock entry has nothing to read.

## rulespec-us after the re-pin

Measured at rulespec-us `main` c236dd4e. Every module that names a part 273 section in
`corpus_citation_path` names a whole section; none names a paragraph path.

| Section | Modules with a `corpus_citation_path` | Effect |
| --- | --- | --- |
| 273.4 | `us/regulations/7-cfr/273/4.yaml` (with its encoding manifest) | stale: it pins the old body's sha256 (`846140bd…601b3`), and 2 of its 137 excerpts (`A U.S. citizen 1 ;`) no longer occur in the new body, which reads `A U.S. citizen [1] ;` |
| 273.2 | `us/regulations/7-cfr/273/2/j.yaml`, `us-ca/policies/cdss/snap/modified-categorical-eligibility.yaml`, `us-ca/policies/cdss/snap/fy-2026-benefit-calculation.yaml` | none: no body hash pinned; all 22 excerpts occur in the new body |
| 273.8 | `us/regulations/7-cfr/273/8.yaml` | none: no body hash pinned, no excerpt |
| 273.21 | none | none |

## Coordination

- #980 (draft, last updated 2026-11-05) cuts a selector from the pin and edits
  `manifests/withdrawn-scopes.yaml`. If it is revived, it re-bases on the newest cut of the line.
- Issue #946 asks each line to swap in section-text successors at its next cut; a comment there lists
  7 CFR part 273. This cut does that for the pin line.
- rulespec-us#2500 and #2196 (drafts) re-pin to earlier cuts of this line. One re-pin to this selector
  replaces both.

## After merge

1. Dispatch `publish.yml` on `main` with this release. Merging a selector does not publish it. **Publish
   only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name and
   the run's `content_sha256`. Do not mirror from a run that failed.
3. Once the mirror has succeeded, re-pin rulespec-us to this release with that `content_sha256`, and move
   its `axiom_corpus_ref` to a main commit at or after the release's signed provenance. rulespec-us is
   the only intended consumer of this release.
