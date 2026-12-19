# Federal trust income tax corpus ingest and pin-line release cut (2026-12-19)

Date: 2026-12-19
Authorization: Max ruling `d4451` (`68de45b3`, 2026-12-19T14:36:50Z)

## Scopes added and updated

1. **`us/guidance/2026-12-19-irs-rev-proc-2026-35`** (33 provisions, complete):
   - Source: `https://www.irs.gov/pub/irs-drop/rp-26-35.pdf` (`sha256: 87b383c6ce6e616fd006a61f5eed46fe67099b9c23fb1e1c42ff5359474513b8`, matching the `d4451` expected SHA-256).
   - Command: `uv run axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-19-irs-rev-proc-2026-35 --manifest manifests/us-irs-rev-proc-2026-35.yaml`
2. **`us/guidance/2026-10-12-w7-federal-guidance`** (already signed and locked on `main`, 61 provisions):
   - Holds `us/guidance/irs/rev-proc-2021-45` (`sha256: 405535647b6287103f5392258d4342cdb70535bf07ff05d89eebc71768083627`, matching the `d4451` expected SHA-256), alongside `Rev. Proc. 2022-38` and the ACF CCDF plans page, all with zero citation-path overlap against `us-rulespec-2026-12-15-ecfr-273-4-stored-text`.
3. **`us/statute/2026-12-19-trust-income-tax-title-26`** (155 provisions, complete):
   - Source: `https://uscode.house.gov/download/releasepoints/us/pl/119/162not155/xml_usc26@119-162not155.zip` (`8,302,604` bytes, `sha256: 5e82ba623490f938d52fd4e189f73c8550e3555e3f8456e6a28c26c829d2a708`, current through Public Law 119-162 excluding 119-155).
   - Sections extracted: 26 U.S.C. §§ 641, 642, 643, 651, 661, 662 (§ 652 is already held by `us/statute/2026-10-06-w6-federal-usc-closure-title-26`; §§ 1, 67, 1411 are already held by `us/statute/2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup`).
   - Detached 6 out-of-scope `us/statute/26` parent links via `scripts/self_contain_usc_scope.py`.
4. **`us/regulation/2026-12-19-trust-income-tax-title-26-part-1`** (4 provisions, complete) and consolidated successor **`us/regulation/2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated`** (377 provisions, complete):
   - Source: eCFR Title 26 Part 1 as of `2026-12-17`, sections `1.643(a)-3`, `1.652(c)-4`, `1.661(c)-2` (26 C.F.R. § 1.1411-3 is already held in the base consolidated 26 CFR Part 1 scope).
   - Consolidated with `2026-07-24-1401-coordination-repair-title-26-part-1-r2026-09-13-closure-sections-consolidated-r2026-10-07-w6-1-414-consolidated` via `scripts/consolidate_release_scopes.py` so `us/regulation/26/1` remains unique in the release selector.

## Citation-path grammar ratchet

`schema/citation-path.v1.json` raises `page_n` by +32 (`179727 -> 179759`, `us/guidance/irs/rev-proc-2026-35/page-1` through `page-32`) and `uppercase_segments` by +68 net new (`20235 -> 20303`, 70 USLM subparagraph paths under 26 U.S.C. §§ 641–643/651/661–662 minus 2 already held in locked scope `us/statute/2026-09-23-tax-statute-policybench-title-26`). All other irregular families and identity-drift counts are unchanged (+0).

## Release selector

`manifests/releases/us-rulespec-2026-12-19-trust-income-tax.json` succeeds `us-rulespec-2026-12-15-ecfr-273-4-stored-text` (437 → 440 scopes). It keeps the base selector's three withdrawn ME, MI, and MN 2026-07-13 recovery scopes under recorded `manifests/withdrawn-scopes.yaml` exceptions for the same reason (`rulespec-us#1365` closed unmerged, checked 2026-12-19). Publish-only pin release for `rulespec-us`; do not activate.
