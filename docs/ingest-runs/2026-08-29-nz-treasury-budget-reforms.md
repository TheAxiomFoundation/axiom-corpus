# NZ Treasury Budget reform sources

Preparation status at this handoff: staged locally, not committed, published,
activated, or certified.
The source package serves the two missing Treasury citation paths in
[RuleSpec-NZ PR 117](https://github.com/TheAxiomFoundation/rulespec-nz/pull/117).
It does not establish calibrated population results or replicate Treasury's
operating-cost estimates.

## Scope and source authority

The authoring run used the existing `extract-official-documents` pipeline from
clean tracked generator commit `ff4579f88b86f2bb61704f991007b39296cf61d0`.
No extractor, publisher, validator, workflow, or other existing symbol changed.

The corpus scope is `nz/policy/2026-08-29-treasury-budget-reforms`. It contains
two official PDF snapshots, two structural document parents, and exactly two
text-bearing initiative passages. Completeness refers only to those two
named initiatives, not all of either Budget or all NZ policy.

| Source | Official locator | Snapshot bytes | SHA-256 |
| --- | --- | ---: | --- |
| [Budget 2025 Summary of Initiatives](https://www.treasury.govt.nz/sites/default/files/2025-05/b25-sum-initiatives.pdf) | PDF page 72, printed page 66, "Working for Families - Abatement Changes" | 1,430,617 | `e6f1e2dcd14665f0728a9f7cf5cff736637ea94152337deb108c18094c9bedec` |
| [Budget 2026 Summary of Initiatives](https://www.treasury.govt.nz/sites/default/files/2026-05/b26-sum-initiatives.pdf) | PDF page 55, printed page 49, "Increase to the In-Work Tax Credit in Response to the Conflict in the Middle East" | 1,781,468 | `4e82abcf7ef2b605ff7cd6eb75a63826a2c6c18b84fd9cea1b2ceb9a19eda0ae` |

Both PDFs were re-fetched directly from Treasury. Their bytes match the
independently pinned source hashes already recorded in RuleSpec-NZ PR 117.
Both documents are Crown copyright and licensed under the Creative Commons
Attribution 4.0 International licence, as stated on PDF page 4. Attribution is
to the Crown; no Crown endorsement is implied.

The source-as-of date is 2026-08-29. Expression dates are the documents'
publication dates, 2025-05-22 and 2026-05-28, as printed on their covers. They
are not inferred commencement dates. The manifest retains the official
passages and table cells, with whitespace normalized by the existing corpus
extractor. It does not add paraphrases, figures from the fiscal recommendation,
or Inland Revenue's annual IWTC bases to Treasury's wording.

The required paths are:

- `nz/policy/treasury/budget-2025/working-for-families-abatement-changes`
- `nz/policy/treasury/budget-2026/temporary-in-work-tax-credit-increase`

The Budget 2026 passage retains both the 31 March 2027 endpoint and the earlier
petrol-price termination condition. The underlying table is an official
operating-cost forecast, not a modelled annual entitlement. No cash/accrual,
fiscal-year, behavioural, or debt-impairment bridge is asserted here.

## Reproduction

From the repository root:

```bash
uv sync --frozen --extra dev --python 3.14
uv run --frozen axiom-corpus-ingest extract-official-documents \
  --base data/corpus \
  --version 2026-08-29-treasury-budget-reforms \
  --manifest manifests/nz-treasury-budget-reform-documents.yaml
```

The run produced 2 documents, 2 blocks, 4 provisions, and 4 matched inventory
entries. Coverage is complete with no missing, extra, or duplicate citations.
Each provision names a canonical source snapshot within the exact NZ policy
version boundary, and the inventory binds that snapshot's SHA-256.

An offline regression test reruns the real extractor with the transport layer
reading the pinned PDF snapshots. Inventory, provisions, and coverage reproduce
byte-for-byte. It does not substitute a custom parser or a policy evaluator.
The two cited PDF pages were rendered and visually checked against the
extracted wording, table rows, and printed page numbers.

## Ingestion receipt

The normal `sign-ingest-manifest` command generated
`.axiom/ingest-manifests/nz/policy/2026-08-29-treasury-budget-reforms.json`.
It binds all five source/inventory/provision/coverage artifacts and the
authoring YAML manifest. The existing dedicated ingestion key was passed
directly from `agent-secret` to the signer process; no credential was written
to the repository or displayed.

This is an ingestion-authentication receipt, not a signed production release
object or a policy certification. The generator identity is the clean tracked
commit above; the newly authored package files remain uncommitted.
The configured-public-key signature regression passes, and the normal
`guard-ingested --repo . --json` check passes all five staged protected
artifacts with zero issues.

| Artifact | SHA-256 |
| --- | --- |
| Authoring manifest | `739ebfccc0ad5c566dd57c0536106df1c66f1cbb2351c7d8ee153e4d11db84cb` |
| Inventory | `065c154a86427d7ba5bf39cda628c0ef4dfdcc78c37bfb49e1b9e93d5e174979` |
| Provisions | `4c9443f48bfe6f8041bc176310e9c81e2dbf81341c47d571766324835b542e56` |
| Coverage | `1a786a5db38a28c8efb93050f3d3813c5c70b6dea81b1ccf3b0303aa9a883ea9` |
| Ingestion receipt | `23a584154173c64a64a86cc79979c6a398a627a3c1b3364fad75b70e1554927e` |
| New release selector | `db7ba923fe91955cc8d7a8cc5bbbbe3130e74e41933abb454733cf173d9e9f7e` |

## Validation and commit boundary

Strict local release validation passes all nine scopes with zero errors and
zero warnings:

```bash
uv run --frozen axiom-corpus-ingest validate-release \
  --base data/corpus \
  --release manifests/releases/nz-rulespec-2026-08-29-treasury.json \
  --strict-warnings
```

The focused test command is:

```bash
uv run --frozen --extra dev pytest -q \
  tests/test_nz_treasury_budget_reform_sources.py \
  tests/test_corpus_documents.py \
  tests/test_corpus_release_quality.py \
  tests/test_release_manifest.py \
  -k 'not historical_us_selector_retains_legacy_expression_date_warnings'
```

The single deselected test requires the entire historical US release, which
is intentionally absent from this NZ-scoped sparse worktree. Running it
reports 522 missing US artifacts; that is a checkout limitation, not a failure
of the NZ release. The focused run passes 221 tests, including all nine new
source-package tests, with that one unrelated test deselected. The whole
repository's Ruff check, corpus mypy check (90 source files), formatting check,
and Towncrier draft also pass. The signature regression uses the repository's
configured public verification key, supplied through the normal environment
variable; CI must provide it and no fallback verification key is embedded.

The repository requires GitNexus `detect-changes` before a commit. A cached
GitNexus 1.6.10 is available via `npx --offline --no-install`, but the command
with this exact worktree as `--repo` fails because the worktree is not indexed.
No other worktree's graph was borrowed, no index was built, and no package was
downloaded. This remains an explicit commit blocker pending a suitable
repository-bound check or a user-granted exception.

The actual publication dry-run was attempted and correctly refused the
untracked new release inputs. After staging, it correctly refuses again with
`release publication requires a clean git checkout with every selector and
artifact committed`. It has not passed the clean-commit gate. After
the graph/commit boundary is resolved, commit the exact reviewed inputs and
rerun without weakening the gate:

```bash
uv run --frozen python scripts/publish_corpus.py \
  --release manifests/releases/nz-rulespec-2026-08-29-treasury.json \
  --dry-run
```

## Publication warning

The new selector preserves all eight scopes of `nz-rulespec-2026-07-25`
unchanged and adds only the new NZ policy scope. Existing source files and
release selectors are untouched.

**Merging this selector to main triggers external publication through
`publish.yml`. Do not merge as an inert documentation or data update.**
Publication stages, signs, and registers a new immutable release; it does not
activate serving. No publication, activation dispatch, environment change,
toolchain pin change, or `certified=true` claim was made in this preparation.

Activation still requires a reviewed takeover preview and a deliberate
approval. At the operational check on 2026-08-29, the live
`release-activation` environment restricted the branch to `main` but did not
contain a required-reviewer rule. Do not assume that
`request_activation=true` merely requests an approval; it can execute
immediately under that configuration. Changing the protection rule is outside
this source-package preparation.
