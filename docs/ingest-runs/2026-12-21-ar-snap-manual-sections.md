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
  `section_outline_labels: true` the PDF outline also opens the 11 numbered
  sections that print no revision line.
- `snap-policy-manual`: 589 page units become 890 section units
  (`.../snap-policy-manual/<label>`, for example `.../4860`, `.../1621.1`).
  Each unit's text starts with its printed revision line.
- The other 7 documents (appendices, final filing, quick reference, basis of
  issuance, nutrition waiver, its FAQ, time-limit rules) are re-extracted with
  the same settings: 224 rows, the same paths and the same text. The 3 HTML
  documents now record `content_type: text/html` without the charset, as every
  retained copy does.
- Scope total: 1,114 provisions (813 - 589 + 890).

## Sources

No fetch. Every document is read from the retained bytes of the 2026-09-11
scope (`local_path`), restored from the local content cache with
`corpus fetch --no-r2`; all 8 sha256 values equal the 2026-09-11 inventory.
The manual's bytes also equal the Internet Archive capture of
2026-10-23 (`SNAP-Policy-Manual-07.01.2026.pdf`, SHA-1 base32
`7CFLM5T4A7DHHX6KNRYLTLDY2Z5263QK`). The manifest has no browser
impersonation setting.

## Checks on the manual

- Labels against the PDF outline: 880 of the 883 outline labels are section
  units. The other 3 have no text of their own: 100 is a chapter title (it
  stays in the `context_headings` of 110, 120 and 121), 430 is a deleted
  section named only in a table on page 17, and 3780 is the end of the
  deleted range in 3700's text ("Sections 3700-3780 deleted"). 10 section
  units are dated sections the outline does not list.
- No label opens two sections.
- Text, checked against the raw PDF text with no label rule: every PDF line
  except the running header is in a body, a heading or `context_headings`,
  except the two `Section 430` lines of a deleted-section table, which the
  shared PDF line filter drops for every PDF cut (`^Section \d{3}$`). No body
  holds the running header or another section's heading. Every word in the
  cut is in the PDF; two headings keep the missing space of the PDF text
  layer (`6524 AnticipatingMonthly ...`, `6528 DocumentationofMedicalDeductions`),
  and one date line keeps its spaced digits (`SNAP MANUAL 0 4/ 01/ 202 4`,
  11200).
- One dated sub-heading has no number (`Medicare-Part D` under 6524, page
  297); it stays in 6524's text.
- Independent review: a fresh agent compared 30 sampled sections (labels,
  headings, date lines, complete bodies, no neighbour text) with the PDF.
  It found one defect, a page-top cross-reference (`4602.`) dropped from
  4420. The fix (the label lookahead and the repeated-label rule above)
  restored text in 14 sections and opened 7200 and 11700, whose text had
  gone to 7100 and 11660.
- Citation-path ratchet: no change (the new paths add no irregular path).

## Size against the encode limits

Floor 150 characters, manual limit 3,000 characters per unit:

| Class | Sections |
|---|---|
| unit (150 to 3,000) | 766 |
| too_small (under 150) | 67, of them 43 deleted-section stubs |
| needs_split (over 3,000) | 57 (longest 16,969) |

## Classification carry

The PDF has no front matter or contents pages: page 1 opens sections 100 and
110, so no section unit is front matter. The queue's `unit-classes.jsonl`
excludes 95 page units. Carried by page: 153 sections lie only on excluded
pages (6 of them only on `heading_or_toc` pages, which are deleted-section
stubs: 2800, 2805, 2900, 2910, 2920, 6628), 44 lie partly on excluded pages,
and 693 lie on no classified page. The queue classifies the section units
again before any pool; a page class is not a section class.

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
