# The printed dates of the Montana and Arizona SNAP manual sections

Date: 2026-12-27.

## Why

Each section of these manuals prints its date once, at its end. Only the last row of the section held
it. The other rows had a date in `expression_date` alone, without the printed words, and that date was
not always the printed one:

- Montana: 28 of the 80 dated sections had another day than the page. Section 201-1 had 2021-05-08; the
  page says "Effective Date: June 1, 2025", and that it supersedes the text of 10/15/2021.
- Arizona: two pages that print an effective date had their revision date.

An encoder reads the start of a rule from a named date field, so these rows get one.

## Source

Nothing was downloaded. The dates come from the rows of the locked scopes. A test compares each Montana
date with the last line of the stored PDF, and with the older dates that the page supersedes.

## Scopes

Made by `scripts/repro/us_az_mt_manual_section_dates.py`. Texts, ids by path and source files are those of the
predecessors.

| Scope | Rows | Dated rows | Effective | Revised only |
| --- | ---: | ---: | ---: | ---: |
| `us-mt/manual/2026-07-17-mt-snap-policy-manual-r2026-12-27-section-dates` | 435 | 411 | 351 | 60 |
| `us-az/manual/2026-11-24-az-des-snap-screener-pages-r2026-12-27-section-dates` | 88 | 74 | 36 | 38 |

A dated row has the printed day in `expression_date` and in one field: `metadata.manual_effective_date`
(kind `section-effective`) where the line says "effective", else `metadata.manual_revision_date` (kind
`section-revision`). `metadata.section_date_text` holds the printed line and
`metadata.section_date_citation_path` the row that prints it. Where an Arizona line has both dates, the
effective one is taken.

55 of the dated Arizona rows (residency, noncitizens, residents of institutions) also had a note of the capture in
`metadata.effective_date_note`, such as "Page says last revised 11/09/2026 at capture". With
axiom-encode#3006, an encoder takes a day in that field for an effective date, and then refuses the revision date of the
19 residency rows. The note moves, word for word, to `metadata.page_date_check_note`. No code reads that field by name.

Not dated:

- Montana 1502-1 (effective February 25, 2026, revised July 1, 2026) and 1704-1 (two "Revised" lines). A
  reader has to say which day holds.
- The Montana table of contents ("Updated: 05.29.2026").
- Seven Arizona pages without a "last revised" line. Five of them print an effective date per table, and most
  more than one; `faa4/na-resources` names the period of a revision; only
  `faa6/self-employment-expense-deduction-current` prints no date.
- Eight Montana rows, because of four landed rulespec-us modules: their sources, 201-6 page 3, 502-1 page 7,
  602-3 page 6 and 1506-1 page 4, and the rows of these four sections. A module's signature covers its source
  row and each row above it, so new fields on either would refuse it. Their `expression_date` already is the
  printed day. They get the fields when the modules are encoded again.

## Limits

- The date is the start or the revision of the whole section. The manuals mostly don't say which rules a
  change touched.
- One dated row prints a later start of its own: Montana 801-1 page 3, "Prior to 11/01/2025 the age was 55,
  effective 11/01/2025 the age is 65 and older". Its section is effective October 1, 2025, and section 800
  gives 10/01/2025 for the same change. An encoder accepts October 1, so a reader has to settle the start of
  that rule.
- Montana's table of contents has an "issued/revised" date per section. For five sections it is later than
  the page: 104-4, 601-1, 705-1, 905-1 and 1501-5. The rows have the date of the page, which is the text we
  hold. The State may have a later edition of those sections.
- `expression_date_kind` and the two `section_date` fields are new names. No code reads them by name.
- PR #1116 also has a successor of the Arizona scope, with the two effective dates alone. This scope holds
  them too, so that one has to leave #1116.

## What a release has to do

A release takes each scope in place of its predecessor, never both.
