# CMS state documents: `governed_jurisdiction`

Date: 2026-12-22
Branch `claude/state-plan-governed-jurisdiction`, stacked on `claude/pl-119-21-enacted-date`
(axiom-corpus#1108), which adds the builder.

State plan amendments and one-state section 1115 documents are filed under `us/policy/cms/`. A
reader that takes the layer from the first path segment puts them in the federal layer. This run
builds a metadata-only successor of the two scopes that hold them. Each row and inventory item gets
`governed_jurisdiction` (`us-<state>`), `state` and `state_abbr` from the state segment of its path.

| Scope (`us/policy/…`) | Documents | Rows | `state` before |
| --- | --- | ---: | --- |
| `2026-07-05-cms-chip-fcep-spa` | 36 CHIP state plan amendments, each a summary and a PDF | 2,347 | on every row |
| `2026-10-06-w6-federal-cms-state-plans` | 1 CHIP and 5 Medicaid state plan amendments, 4 section 1115 documents | 654 | on no row |

The successor versions add `-r2026-12-22-governed-jurisdiction`. Bodies, citation paths, source
bytes and the paths after the version do not change. No publisher traffic.

The build fails if a row already names another state. In the second scope, where no row named one,
it fails if the document's title does not name the state of its path. Two of the four section 1115
documents are not rules in force: an annual report and a state's amendment request. The field says
which state a document is about, not its legal status.

```bash
uv run --extra dev python scripts/repro/us_cms_state_documents_governed_jurisdiction.py
```

## Not covered

- 352 regional POMS documents (`us/manual/ssa/poms/si/<region>…`) also state facts of one or more
  states. Some name several states, so the path does not give the answer. They are left as they are.
- `scripts/build_program_bundle.py` still takes the layer from the citation path. Reading this field
  there moves these documents from the federal layer to state layers in the bundles, a separate change.
- No selector changes. A later cut swaps each scope for its successor and never selects both.

## Content baseline

The CHIP scope has 40 recorded content findings (20 hollow PDF roots and 20 navigation blocks). The
bodies are the same, so its successor has the same findings, recorded in
`manifests/release-content-baseline.json`. The other scope has none.

## Checks run

- `tests/test_us_cms_state_documents_governed_jurisdiction.py` and `tests/test_metadata_successor.py`
  (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 36 passed. They compare every row with its predecessor and the
  build with the locked bytes.
- `moved_rows` of the two successors against their predecessors: none.
- `validate_release` on a scratch selector of the two successors: 0 errors, 0 warnings.
- `guard-ingested`, `corpus verify --attest`, `content-check --check-baseline` on both scopes, ruff
  and mypy: clean.
- Not run: `validate-release` on a full selector with the swap, and the guard carry against the
  pinned release.
