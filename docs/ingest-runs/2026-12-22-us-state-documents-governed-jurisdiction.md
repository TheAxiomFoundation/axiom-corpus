# Federal documents about one state: `governed_jurisdiction`

Date: 2026-12-22
Branch `claude/state-plan-governed-jurisdiction`, stacked on `claude/pl-119-21-enacted-date`
(axiom-corpus#1108), which adds the builder.

State plan amendments, one-state section 1115 documents, FNS responses to one state's SNAP
time-limit waiver request and a POMS section on one state's supplement are filed under `us/`. A
reader that takes the layer from the first path segment puts them in the federal layer. This run
builds a metadata-only successor of the five scopes that hold them. Each row and inventory item of
such a document gets `governed_jurisdiction` (`us-<state>`), `state` and `state_abbr` from its path.

| Scope (`us/…`) | One-state documents | Their rows | All rows | `state` before |
| --- | --- | ---: | ---: | --- |
| `policy/2026-07-05-cms-chip-fcep-spa` | 36 CHIP state plan amendments: a summary page each, and 40 PDFs (four Oregon amendments have two) | 2,347 | 2,347 | on every row |
| `policy/2026-10-06-w6-federal-cms-state-plans` | 1 CHIP and 5 Medicaid state plan amendments, 4 section 1115 documents | 654 | 654 | on no row |
| `guidance/2026-12-18-hhapi-allstates` | 24 FNS responses | 125 | 128 | on none of the 125 |
| `guidance/2026-03-10-cms-original-medicare-part-a-b-r2026-12-20-ui-hhapi-consolidated` | 8 FNS responses | 39 | 240 | on none of the 39 |
| `guidance/2026-07-03-dc-ossp-ssa-poms` | 1 POMS section, on the District of Columbia | 20 | 72 | `DC` on every row |

The successor versions add `-r2026-12-22-governed-jurisdiction`. Bodies, citation paths, source
bytes and the paths after the version do not change. In the consolidated guidance scope, row ids are
made from the path and the version, so `id` changes on all 240 rows and `parent_id` on 223. No publisher traffic.

The build fails if a row already names another state. Where the row named none, it fails if the
document's title does not name the state of its path. The other rows of the `us/guidance` scopes keep
their metadata. In the POMS scope, `state` is `DC` on an all-states section too, so only
`governed_jurisdiction` is added there. Three of the four section 1115
documents are not rules in force: an annual report, a state's amendment request, and the page of an
expired demonstration. The field says which state a document is about, not its legal status.

```bash
uv run --extra dev python scripts/repro/us_state_documents_governed_jurisdiction.py
```

## Which CHIP scope is the predecessor

`2026-07-05-cms-chip-fcep-spa` has another locked successor, `-r2026-10-13-hollow-roots`, which
corrects 36 summary bodies. No selector in
`manifests/releases/` selects it; two draft selectors in `docs/ingest-runs/` do. This run starts from the original, which
the current US release selects, so that the swap changes no body. A release can select only one
successor of a scope. A cut that takes the corrected bodies needs a governed successor of the
hollow-roots scope: add that version to `SOURCE_SCOPES`
and to the counts in the test, then build, sign and lock it and record its content baseline.

## Not covered

Absence of the field does not mean that a document is federal. The regional POMS
documents in the current US release do not carry it:

- 352 regional POMS documents (`us/manual/ssa/poms/si/<region>…`). Some name several states, so the
  path does not give the answer.

Also not covered:

- `scripts/build_program_bundle.py` takes the layer from the citation path and reads manifests, not
  provision rows. A separate change must give it this field. It moves these documents from the
  federal layer to state layers.
- The source manifests do not hold the field, so a new extraction from them loses it.
- No selector changes. A later cut swaps each scope for its successor and never selects both.

## Content baseline

The CHIP scope has 40 recorded content findings (20 hollow summary roots and 20 navigation blocks, all on the HTML summary pages). The
bodies are the same, so its successor has the same findings, recorded in
`manifests/release-content-baseline.json`. The consolidated guidance scope
has 2, also carried over and recorded. The other three scopes have none.

## Checks run

- `tests/test_us_state_documents_governed_jurisdiction.py` and `tests/test_metadata_successor.py`
  (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 45 passed. They compare every row with its predecessor and the
  build with the locked bytes.
- `moved_rows` of the five successors against their predecessors: none.
- `validate_release` on a scratch selector of the five successors: 0 errors, 0 warnings.
- `guard-ingested`, `corpus verify --attest`, `content-check --check-baseline` on the five scopes, ruff
  and mypy: clean.
- Guard carry dry run on a local test release (verifier axiom-encode 207f6e06): 0 new refusals for
  four scopes, 1 for the CHIP scope. See "Release limit".
- Not run: `validate-release` on a full selector with the swap.

## Release limit

The rulespec-us module `us/policies/cms/chip-spa/ca/ca-21-0032/summary/block-1` goes from carried to
unit-changed when a release takes the CHIP successor. The carry compares row metadata whole, so the
new keys change the unit although its body is the same. The module is to be re-encoded on the
release that first holds this successor.

No release selector may select these successors until the encoding coordinator confirms that the
re-encode is queued for that release. They do not go into the 2026-12-23 release.
