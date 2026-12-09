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
(`labeled_sections`, `manifests/us-co-ccap-8-ccr-1403-1-rv12754.yaml`: the 11042 manifest with the
source and edition fields changed and the two rules below) over the pinned PDF, offline, and splices the
result into the predecessor:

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

## Two extraction rules for this edition

- **Line-break hyphens** (`join_line_end_hyphens: true`, a new opt-in key of PDF `labeled_sections`,
  off for every other manifest). A body line that ends in a letter or digit and `-`, followed by a line
  that starts with a letter or digit, joins with no space; the hyphen is kept. The PDF text layer prints
  every such hyphen as U+002D (67 of 67), so it does not tell a soft hyphen from a hard one; all 67
  breaks fall inside compounds, citations and URLs ("eighty-five", "re-determination", "26.5-4-102",
  "cdec-memo-series"), so keeping the hyphen is right for each. 67 joins, 0 non-words. One join to note:
  "calendar-" + "days", which the same PDF also prints as "calendar-days" inside a line. Two hyphen-spaces
  the PDF prints inside one line stay as printed: "25-4- 902" (3.125) and "State- prescribed" (3.126).
  Without the rule, 50 rows held line-break artifacts such as "eighty- five", which broke rulespec-us
  excerpts.
- **Repeated table header** (`page_header_patterns` 5 to 11). The §3.111 H income tables repeat their
  column header ("Family / Size / 100% Federal / Poverty Guideline / (FPG) / 85% State Median Income
  (SMI) (State / and Federal Maximum Income Limit)") at the top of each continuation page. By position,
  right after the running header, these lines go; this happens on PDF pages 42 and 43 only. H.2 now reads
  "6 $3,595.83 $12,974.06 7 $4,054.17 …", and H.3 ends "Each Additional $473.33 $308.50 person", where
  before the repeated header split "Each Additional" from "person".

## Results

- 224 rows, coverage complete, 224 unique citation paths.
- `8-ccr-1403-1/3.111`: before (sections scope) 11,611 characters, Parent Fees, body sha256
  `29579136…`; after 36,524 characters, Low-Income Child Care Eligibility, body sha256 `5a19e6cb…`.
- Provisions sha256 `e17646b98388117fc85e49095ba1711ec0cc97e1753963cfa72a077e1c27e645`, inventory
  `a3fc57236cc8fbf5cd0b01b02f8022ff94c6c56649bcf1471c476b8cc252b127`, coverage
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
