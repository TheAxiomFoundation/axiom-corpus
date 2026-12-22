# 42 U.S.C. 1396a(xx) as added by Pub. L. 119-21: `created_date` renamed `enacted_date`

Date: 2026-12-22
Branch `claude/pl-119-21-enacted-date`, cut from `origin/main` (4e2bd38f4).

`us/statute/2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure`
holds 12 rows. Each one carries `metadata.created_date` 2025-07-04, the day Public Law 119-21
was enacted. In the `extract-usc` scopes the same key is the creation date of the USLM file
(`dcterms:created`). This run builds the successor
`…-r2026-11-26-line-structure-r2026-12-22-enacted-date`, which names the date `enacted_date`.

## What changes

| Field | Locked scope | Successor |
| --- | --- | --- |
| `metadata.created_date` | 2025-07-04 on 12 rows | absent |
| `metadata.enacted_date` | absent | 2025-07-04 on 12 rows |
| `metadata.successor_of_version`, `metadata.successor_of_source_path` | the 2026-07-15 scope | the 2026-11-26 scope |
| `version`, `source_path` | the 2026-11-26 version | this version; the path after the version is unchanged |

Every other field is the locked row's: body, heading, ids, identifiers, `expression_date`
2025-07-04, `source_as_of` 2025-08-14 and the rest of the metadata. The ids hold no version, so
they do not change. The inventory metadata changes in the same way. The USLM file is copied byte
for byte (sha256 `762ae9af06640f023ddb9eb6f474ff7cfa275691de338d4fd985cfb04a7b6dea`). No publisher
traffic.

`scripts/extract_pl119_21_medicaid_community_engagement.py`, which first wrote the key, now writes
`enacted_date`. Its output version is locked with the old key, so the script stops with a message
when that lock exists; a new cut needs a new version.

## Build

```bash
uv run --extra dev python scripts/repro/us_pl_119_21_1396a_xx_enacted_date.py
```

The build uses `axiom_corpus.corpus.metadata_successor`, which first checks each file of the locked
scope against its lock.

## Checks run

- `pytest tests/test_metadata_successor.py` (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 27 passed. One test
  compares all 12 rows and 12 inventory items with the locked ones, key for key, and rebuilds the
  scope byte for byte.
- `source_path_succession.moved_rows`, this scope against the locked one: 0 moved rows.
- `validate_release` on a scratch selector with this scope alone: 0 errors, 0 warnings.
- `release_policy.scan_scope` (content check): 0 findings.
- The builder with a one-key revision, in memory, on every locked scope of at most 8 MB held
  locally: 2,386 built, 36 refused. For 33 of them the lock names no source file or no inventory.
  In the other three, a metadata path is not in the lock
  (`us-co/regulation/2026-04-29-10-ccr-2506-1-r2026-07-15-self-contained`), a row cites another
  version's source (`uk/statute/2026-05-29-uk-pe-parity`), and `source_path` starts with
  `data/corpus/` (`us/statute/2026-06-29-pl-119-21-medicaid-community-engagement`).
- Not run: `validate-release` on a full release selector with the swap.

## Release line

No selector changes here. Nine tracked selectors on `main` select the locked scope, up to
`us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources`. A later cut swaps it for this scope and
must never select both.
