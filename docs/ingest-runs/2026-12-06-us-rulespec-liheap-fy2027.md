# US RuleSpec pin selector with the FY 2027 LIHEAP scopes

Date: 2026-12-06 (America/New_York).

Selector: `manifests/releases/us-rulespec-2026-12-06-liheap-fy2027.json`, digest
`82435aeeb149078731f4748834f2ecfecc50b3be74135d0fcf61f06b3db2749d`.

Predecessor: `us-rulespec-2026-12-05-ecfr-273-paragraphs` (432 scopes), the
newest cut of rulespec-us's corpus pin line on `main` on 2026-12-06.

## What the cut does

It keeps all 432 scopes of the predecessor and adds the 60 signed scopes of
axiom-corpus#1031 (`docs/ingest-runs/2026-12-06-liheap-fy2027.md`), 492 scopes
in all:

- 55 FY 2027 LIHEAP Detailed Model Plans,
  `us-xx/policy/2026-12-06-liheap-plan-fy2027` (50 states, DC, AS, GU, MP, PR),
  21 rows each.
- 5 FY 2027 refreshes, version `2026-12-06-liheap-fy2027-refresh`: `us-mi/manual`
  (97 rows), `us-mt/manual` (159), `us-ne/guidance` (7), `us-nm/policy` (2),
  `us-wi/manual` (179).

It replaces and removes nothing. The predecessor selects no FY 2026 LIHEAP plan
and none of the `2026-09-14-liheap-benefit-matrix` scopes these refreshes
follow; its only LIHEAP policy scopes are Kansas's, which stay. The refreshed
pairs' other versions in the predecessor (the Michigan Bridges manual, the
Montana SNAP and Medicaid manuals, the Wisconsin FoodShare and health manuals)
are other documents; no citation path of an added scope is selected twice.

Reproduce it with `uv run python scripts/repro/us_rulespec_2026_12_06_liheap_fy2027.py`;
`tests/test_us_rulespec_2026_12_06_liheap_fy2027.py` checks it.

## Withdrawn scopes

The predecessor keeps the three withdrawn ME, MI and MN 2026-07-13 recovery
scopes that rulespec-us still cites. This cut keeps them for the same reason:
rulespec-us#1365, which re-points those modules' citations, is closed without
a merge (checked 2026-12-06). `manifests/withdrawn-scopes.yaml` records the
digest and an exception for this selector on each of the three.

## Local checks

- The reproducer prints the committed selector byte for byte.
- `corpus fetch --release us-rulespec-2026-12-06-liheap-fy2027`: 22,320 locked
  files, 0 failed.
- The 60 added scopes validate together under `complete-expression-dates-v1`.
- `publish_corpus.py --release ... --dry-run` on the committed tree (result in
  the pull request).

## Not done here

- No publication, no Supabase staging, no activation. The publish rule in
  `AGENTS.md` allows `publish.yml` and `mirror-release.yml` only after this
  selector merges on this repository's gates.
- rulespec-us does not pin this selector. A re-pin, and any LIHEAP RuleSpec
  encodings for FY 2027, are rulespec-us work.
