# 2027 editions that the source-watch series check found

Date: 2026-12-08. Cut from `origin/main` 6ff7ae198.

The source-watch `series` check (axiom-corpus#1030, draft) read the CT DSS TANF
state plan page and six Federal Register API searches on December 8, 2026. Five
listed editions were newer than every edition the corpus held. This run ingests
those five from their official URLs.

| Scope | Manifest | Document | Official URL | Effective | Rows |
|---|---|---|---|---|---:|
| `us/guidance/2026-12-08-medicare-annual-notices-2027` | `manifests/us-cms-annual-notices-2027.yaml` | CY 2027 Part A premiums for the uninsured aged (91 FR 74556, FR doc. 2026-23604) | govinfo HTML | 2027-01-01 | 2 |
| same | same | CY 2027 inpatient hospital deductible and coinsurance amounts (91 FR 74582, FR doc. 2026-23603) | govinfo HTML | 2027-01-01 | 2 |
| same | same | Part B monthly actuarial rates, premium rates and annual deductible beginning January 1, 2027 (91 FR 74570, FR doc. 2026-23601) | govinfo HTML | 2027-01-01 | 2 |
| `us/guidance/2026-12-08-ssa-cola-2027` | `manifests/us-ssa-cola-2027-federal-register.yaml` | Cost-of-Living Increase and Other Determinations for 2027 (91 FR 67380, FR doc. 2026-21796): 3.6 percent | govinfo HTML | December 2026 benefits; SSI from January 2027 | 2 |
| `us-ct/policy/2026-12-08-tanf-state-plan-fy2027-2029` | `manifests/us-ct-tanf-state-plan-fy2027-2029.yaml` | Connecticut TANF State Plan FFY 2027-2029 | portal.ct.gov PDF | 2026-10-01 to 2029-09-30 | 58 |

Each document's `expression_date` is its effective date (the Federal Register
`effective_on`, the COLA's first benefit month, or the plan's first day). The
Federal Register publication date is in `federal_register_publication_date`.
Each entry names the edition it succeeds in `metadata.supersedes`; the older
scopes stay as they are.

Commands (per scope):

```bash
uv run axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version <version> --manifest <manifest>
uv run axiom-corpus-ingest sign-ingest-manifest --base data/corpus \
  --jurisdiction <jurisdiction> --document-class <class> --version <version> \
  --command "<the extract command>" --lock --push
```

No release selector, Supabase load or activation is part of this run.

## Citation-path ratchet

`scripts/validate_citation_paths.py` on the three locked provision files gives
`block_n` 4 (one `block-1` leaf per Federal Register notice, as in the 2026
editions) and `page_n` 57 (pages 1 to 57 of the Connecticut plan, as in the FFY
2024-2026 plan); every other family is 0. `schema/citation-path.v1.json` raises
`block_n` from 105,498 to 105,502 and `page_n` from 178,893 to 178,950. The
full-tree scan needs every locked scope, so PR CI runs it.
