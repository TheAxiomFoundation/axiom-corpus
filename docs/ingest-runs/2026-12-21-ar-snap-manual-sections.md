# 2026-12-21: Arkansas SNAP manual cut by section

Scope `us-ar/manual/2026-12-21-ar-snap-manual-sections`, manifest
`manifests/us-ar-snap-manual-sections-2026-12-21.yaml`. It succeeds
`2026-09-11-ar-snap-manual-supersede`; that version is not changed.

## Why

The 2026-09-11 scope cut the SNAP Certification Manual (07.01.2026 edition)
into 589 page units. A page holds up to seven numbered sections and records
none of their numbers, so an encoder that cites the manual has no section
identifier and no per-section revision date. Units refused only for
section-heading numbers, and pages with no rule, came from this cut.

## What changed

- New PDF segmentation `dated_sections` (documented in
  `docs/corpus-pipeline.md`). A numbered heading opens a section only when the
  revision line (`SNAP Manual MM/DD/YY`) follows it; page-top breadcrumbs and
  parent headings are recorded as `context_headings`, not text. With
  `section_outline_labels: true` the PDF outline also opens the 9 numbered
  sections that print no revision line.
- `snap-policy-manual`: 589 page units become 888 section units
  (`.../snap-policy-manual/<label>`, for example `.../4860`, `.../1621.1`).
  Each unit's text starts with its printed revision line.
- The other 7 documents (appendices, final filing, quick reference, basis of
  issuance, nutrition waiver, its FAQ, time-limit rules) are re-extracted with
  the same settings: 224 rows, the same paths and the same text. The 3 HTML
  documents now record `content_type: text/html` without the charset, as every
  retained copy does.
- Scope total: 1,112 provisions (813 - 589 + 888).

## Sources

No fetch. Every document is read from the retained bytes of the 2026-09-11
scope (`local_path`), restored from the local content cache with
`corpus fetch --no-r2`; all 8 sha256 values equal the 2026-09-11 inventory.
The manual's bytes also equal the Internet Archive capture of
2026-10-23 (`SNAP-Policy-Manual-07.01.2026.pdf`, SHA-1 base32
`7CFLM5T4A7DHHX6KNRYLTLDY2Z5263QK`). The manifest has no browser
impersonation setting.

## Checks on the manual

- Labels against the PDF outline: 878 of the 883 outline labels are section
  units. The 5 others are parent titles or deleted entries with no text of
  their own (100, 430, 3780, 7200, 11700). 10 section units are dated
  sections the outline does not list.
- No label opens two sections.
- Text: every word of every non-heading line of the PDF is in a section body,
  except the two `Section 430` lines of a deleted-section table, which the
  shared PDF line filter already drops for every PDF cut (`^Section \d{3}$`).
- One dated sub-heading has no number (`Medicare-Part D` under 6524, page
  297); it stays in 6524's text.
- Citation-path ratchet: no change (the new paths add no irregular path).

## Former page paths

`data/corpus/migrations/us-ar/snap-policy-manual-pages-to-sections-2026-12-21-ar-snap-manual-sections.json`
maps each of the 589 page paths to the sections that hold its text (1 to 7 per
page), built by `scripts/build_ar_snap_page_section_migration.py`
(`--check` verifies it). RuleSpec-US main (cabb10782) cites 6 page paths in
12 files:

| Page | Sections |
|---|---|
| page-120 | 2610, 2620 |
| page-371 | 8540 |
| page-383 | 8830 |
| page-393 | 8981 |
| page-514 | 15200, 15210 |
| page-527 | 15535 |

Those files move to the section paths in a separate RuleSpec-US pull request,
merged only after this scope is in a release.

## Not done here

- No R2 upload and no release selector change. The release that swaps
  `2026-09-11-ar-snap-manual-supersede` for this scope also updates the
  `superseding_scope` entries in `manifests/state-snap-manual-agent-queue.yaml`
  and `manifests/snap-completion-agent-queue.yaml`.
