# US Uniform Guidance (2 CFR Part 200) and NSF PAPPG Chapter X / GC-1 corpus ingest (2026-12-19)

Date: 2026-12-19

## Scopes added

1. **`us/regulation/2026-12-19-uniform-guidance-title-2-part-200`** (19 provisions, complete; 0 missing, 0 extra):
   - Source: eCFR Versioner API Title 2 Part 200 (`titles.json` reported Title 2 up to date as of `2026-12-17`, latest amended `2026-08-17`, latest issue `2026-11-19`), `title-2-part-200.xml` (`710,427` bytes, `sha256: 8d8c6e6557cec215425c6f5aaa0b5ed6823080d19e7ce1acb2804c84d9c3ee7d`).
   - Sections extracted (14 sections + part and 4 subpart containers): `200.1` (definitions including MTDC), `200.204` (notices of funding opportunities), `200.205` (Federal agency review of merit of proposals), `200.308` (revision of budget and program plans, including 90-day pre-award costs), `200.344` (closeout and 120-day liquidation deadline), `200.403`–`200.406` (allowability, reasonableness, allocability, applicable credits), `200.414` (indirect costs including 15% de minimis rate in `200.414(f)`), `200.430` (compensation — personal services), `200.453` (materials, supplies, and computing devices), `200.472` (termination and standard closeout costs), and `200.475` (travel costs and Fly America).
   - Supersedes the narrower two-section `2026-09-24-nsf-slice-title-2-part-200` (`200.204`–`200.205`) for future release selectors; selectors must not combine both scopes.
   - Commands:
     - `uv run axiom-corpus-ingest inventory-ecfr --base data/corpus --version 2026-12-19-uniform-guidance --as-of 2026-12-17 --only-title 2 --only-part 200`
     - `uv run axiom-corpus-ingest extract-ecfr --base data/corpus --version 2026-12-19-uniform-guidance --as-of 2026-12-17 --expression-date 2026-12-17 --only-title 2 --only-part 200 --section 200.1 --section 200.204 --section 200.205 --section 200.308 --section 200.344 --section 200.403 --section 200.404 --section 200.405 --section 200.406 --section 200.414 --section 200.430 --section 200.453 --section 200.472 --section 200.475 --workers 1`

2. **`us/guidance/2026-12-19-nsf-pappg-ch10-gc1`** (68 provisions: 2 documents + 15 HTML blocks + 51 PDF pages, complete; 0 missing, 0 extra):
   - Governing version check (verified live on `https://www.nsf.gov/policies/pappg` on `2026-12-19`): NSF 24-1 remains the active PAPPG (proposed Guidance on Financial Assistance remains under OMB review for early 2027). PAPPG 24-1 Chapters II and III plus NSF 26-506 PESOSE are already locked in `us/guidance/2026-09-24-nsf-pappg-pesose`.
   - Sources (`manifests/us-nsf-pappg-ch10-gc1-2026.yaml`):
     - PAPPG 24-1 Chapter X (Allowability of Costs): `https://www.nsf.gov/policies/pappg/24-1/ch-10-allowability-of-costs` (`92,663` bytes, `sha256: 6bcfc5cbdc03112be102ed5858c14580a4c44e64cc074c7bc3b02ccfd0cf07f7`), extracted with the same layout-builder selectors as Chapters II and III (`chapter-x/block-3` holds X.A.2 pre-award costs and maximum obligation).
     - NSF Grant General Conditions (GC-1), effective July 31, 2026: `https://nsf-gov-resources.nsf.gov/files/gc1_7_31_2026.pdf` (`501,892` bytes, `sha256: 75e1f12ea35f58776046c14aa2044d823a00c559c5af510b0e478ea48a8d4652`; `page-7` holds Article 5 Pre-award Costs).
   - Command:
     - `uv run axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-19-nsf-pappg-ch10-gc1 --manifest manifests/us-nsf-pappg-ch10-gc1-2026.yaml`

## Citation-path grammar ratchet

`schema/citation-path.v1.json` raises:
- `block_n` by +15 (`110352 -> 110367`: `us/guidance/nsf/pappg/24-1/chapter-x/block-1` through `block-15`),
- `page_n` by +51 (`215228 -> 215279`: `us/guidance/nsf/gc-1/2026-07-31/page-1` through `page-51`), and
- `uppercase_segments` by +3 net new (`20840 -> 20843`: `us/regulation/2/200/subpart-A`, `subpart-D`, `subpart-E`; `subpart-C` is already held in locked scope `2026-09-24-nsf-slice-title-2-part-200`).

All other irregular families and identity-drift counts are unchanged (+0).

## Not in this change

- No named release cut, Supabase load, or activation (the two scopes are signed, locked, and uploaded to R2 for inclusion in the next `us-rulespec` release cut).
