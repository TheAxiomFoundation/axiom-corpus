# Colorado 8 CCR 1403-1, current edition (ruleVersionId 12754) in sections

Date: 2026-12-09. Branch `claude/co-8-ccr-1403-1-current-edition`, cut from `origin/main` 6ff7ae198.

Scope: `us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754`
(224 rows), a successor of the `-r2026-09-27-ccap-sections` scope (#813). This is follow-up 1 of
`docs/ingest-runs/2026-09-27-co-8-ccr-1403-1-sections.md` and the edition gap left open on #109 and #888.

## Why

A source-staleness triage of rulespec-us (2026-12-09) flagged
`us-co/regulations/8-ccr-1403-1/3.111/h-low-income-eligibility-guidelines.yaml` as number_changed. The
module encodes §3.111 H of the renumbered rulebook ($1,304.17 … $4,512.50, each additional person
$458.33). Every corpus scope on main holds ruleVersionId 11042 (effective 2023-08-14). In 11042 §3.111
is Parent Fees and the income table is §3.105.1 H "Effective October 1, 2022" ($393.33 per additional
person). On lines that select the consolidated scope, `8-ccr-1403-1/3.111` composes to the whole 2023
rulebook; on lines that select the sections scope, it resolves to Parent Fees. Neither holds the
module's values.

## Official source

- Rule-info page (read 2026-12-09):
  `https://www.coloradosos.gov/CCR/DisplayRule.do?action=ruleinfo&ruleId=3397&deptID=26&agencyID=216&seriesNum=8%20CCR%201403-1`.
  It lists ruleVersionId 12754 as the current version: effective 10/15/2026, Permanent Rule, adopted
  08/20/2026, Colorado Register 09/25/2026, eDocket 2026-00298.
- PDF: `https://www.sos.state.co.us/CCR/GenerateRulePdf.do?ruleVersionId=12754&fileName=8%20CCR%201403-1`,
  fetched 2026-12-09T04:39:10Z with a plain client (HTTP 200, `application/pdf`), 718,666 bytes,
  sha256 `17eb0a744114d811501b45266a4b7b38f57e633b46366c2da79194c6a4c0b116`. A second fetch by the
  adapter returned the same bytes. No access control was met.

Version history on the rule-info page (effective date, filing, ruleVersionId):

| Effective | Filing | ruleVersionId |
| --- | --- | --- |
| 10/15/2026 | Permanent (current) | **12754** |
| 08/14/2026 | Permanent | 12658 |
| 07/23/2026 | Emergency | 12646 |
| 12/15/2025 | Permanent | 12277 |
| 09/14/2025 | Permanent | 12138 |
| 03/17/2025 | Permanent | 11878 |
| 01/01/2025 | Emergency | 11775 |
| 09/14/2024 | Permanent | 11613 |
| 12/15/2023 | Permanent | 11196 |
| 10/01/2023 | Emergency | 11133 |
| 08/14/2023 | Permanent | 11042 (held on main) |
| 07/01/2023 | Emergency | 10878 |
| 01/14/2023 | Permanent | 10614 |
| 10/01/2022 | Emergency | 10425 |

12754's editor's notes date the last change to §3.111 to 08/14/2026 (H.2 to H.5 first by the
07/23/2026 emergency rule). The 10/15/2026 version changes 3.103, 3.113 H, 3.114 A, 3.123 B and
3.124 P to T, not §3.111.

## Dated values in §3.111 H

- H.2 "Through September 30, 2026" (the October 1, 2025 table): 100% FPG by family size 1 to 8
  $1,304.17, $1,762.50, $2,220.83, $2,679.17, $3,137.50, $3,595.83, $4,054.17, $4,512.50, each
  additional person $458.33; 85% SMI $5,100.99, $6,683.61, $8,256.22, $9,828.83, $11,401.45,
  $12,974.06, $13,268.93, $13,563.79, each additional person $294.87.
- H.3 "Effective October 1, 2026": 100% FPG $1,330.00, $1,803.33, $2,276.67, $2,750.00, $3,223.33,
  $3,696.67, $4,170.00, $4,643.33, each additional $473.33; 85% SMI $5,347.35, $6,992.69, $8,638.03,
  $10,283.37, $11,928.71, $13,574.05, $13,882.55, $14,191.05, each additional $308.50.

The rulespec-us module's 18 table values (effective 2025-10-01) equal H.2 cell for cell. The module
has no version for H.3.

## Build

`scripts/repro/us_co_8_ccr_1403_1_current_edition.py` runs the official-documents adapter
(`labeled_sections`, `manifests/us-co-ccap-8-ccr-1403-1-rv12754.yaml`: the 11042 manifest with only
the source and edition fields changed) over the pinned PDF, offline, and splices the result into the
predecessor:

- the 54 rows under `us-co/regulation/8-ccr-1403-1` (root and 53 sections of 11042) become 50 rows of
  12754 in the same position: the bodyless root, §§3.100 to 3.147, and `editors-notes`;
- the other 174 rows and inventory items are carried; only `version`, the version segment of
  `source_path`, and the version-derived `id`/`parent_id` change;
- the source tree is the predecessor's, file for file, plus
  `2026-12-09-rv12754/official-documents/us-co-8-ccr-1403-1.pdf` and its provenance record.

Each new row records `rule_version_id` 12754, `rule_effective_date` 2026-10-15, `expression_date`
2026-10-15, `source_as_of` 2026-12-09, `download_url`, `fetched_at` and `superseded_rule_version_id`
11042. The predecessor stays unchanged, so 11042 remains available as history in its own scopes.

```bash
uv run --extra dev python scripts/repro/us_co_8_ccr_1403_1_current_edition.py \
  --base data/corpus --source-pdf <12754 PDF>
```

## Results

- 224 rows, coverage complete, 224 unique citation paths.
- `8-ccr-1403-1/3.111`: before (sections scope) 11,611 characters, Parent Fees, body sha256
  `29579136…`; after 36,831 characters, Low-Income Child Care Eligibility, body sha256 `9e7b1f51…`.
- Provisions sha256 `5d13c81ff140caa1a5a530e98828301c6da8fdb02d2ba7f3eedb44c5db68c9ef`, inventory
  `9a08a3518e4f4a656679acab1d276e12b496147211268c9d8b891bb86f61fb21`, coverage
  `e43ccf41db94ec247b34f325c3b3c3df0949ec1186eda2fbeb63836a4a43bb45`.

## Predecessor objects

The predecessor's inventory (`d7ba4113…`) and coverage (`ffedc1e4…`) objects were not in the object
store, so `corpus fetch` of the sections scope failed. Its repro script rebuilt both byte for byte
from the consolidated scope; this branch's `corpus push` uploads them with the new objects.

## Citation-path ratchet

Measured with `scripts/validate_citation_paths.py` on the predecessor alone and on the predecessor
plus this scope: every irregular family is +0 (the new paths are `3.1xx` sections). No baseline
changes.

## Follow-ups

- rulespec-us: the module's H.2 excerpt starts "Effective October 1, 2025", which 12754 now prints as
  "Through September 30, 2026"; the module also lacks the H.3 table from 2026-10-01. Both are a
  re-encode, not a corpus change.
- A release line picks this scope up by swapping out the scope that holds `8-ccr-1403-1` today
  (consolidated or sections), one for one.
