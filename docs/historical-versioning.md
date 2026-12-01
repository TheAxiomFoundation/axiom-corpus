# Historical versioning (`as_of`)

## Current behavior

- **Statute lookups.** SQLite and PostgreSQL raise
  `axiom_corpus.storage.base.UnsupportedAsOfError` when a lookup supplies
  `as_of`. `AxiomArchive.get()` propagates the error. The section and
  subsection routes under `/v1/sections/` and the full-citation route under
  `/v1/citation/` return HTTP 422 with
  `{"detail": "Omit as_of for statute lookups."}`. Omit `as_of` to retrieve the
  stored section.
- **eCFR regulations.** `axiom_corpus.converters.ecfr.ECFRConverter` passes
  `as_of` through to the eCFR API, which serves historical snapshots. Calls
  like `fetch("26/1.32", as_of=date(2020, 1, 1))` fetch the eCFR snapshot for
  that date.

## Known gaps

1. **No versioned schema.** `sections` has `enacted_date` and
   `last_amended` columns but stores a single row per `(title, section)`.
   There is no `valid_from` / `valid_to` or history table.
2. **No amendment-aware ingest.** Parsers (`parsers/uslm.py`, state
   parsers, CLML/LIMS) extract the text as of the XML they were given
   and discard prior versions.
3. **No snapshot archive.** Axiom Corpus does not retain USLM/CLML XML from
   prior downloads. The corpus R2 bucket stores the most recent crawl
   only (R2 versioning is not enabled on source prefixes).

## What "full support" would require

A minimum viable implementation, roughly in order:

1. **Schema migration**: add `valid_from DATE NOT NULL`, `valid_to DATE`
   to `sections` (and mirror on subsections). A NULL `valid_to` means
   "currently in force". Index on `(title, section, valid_from,
   valid_to)`.
2. **Ingest rewrite**: on re-ingest, diff the incoming section against
   the latest row. If the text changed, close the prior row
   (`valid_to = today`) and insert a new row (`valid_from = today`,
   `valid_to = NULL`). Carry an optional `effective_date` when the
   source XML provides one (USLM `sourceCredit`, CLML enactment
   metadata).
3. **Storage query**: update `SQLiteStorage.get_section` /
   `PostgresStorage.get_section` to filter
   `valid_from <= as_of AND (valid_to IS NULL OR as_of < valid_to)`.
4. **Source snapshots**: preserve each upstream download as a dated
   artifact in R2 (`corpus/<jurisdiction>/<date>/...`) so versions can be
   reconstructed if the DB is lost.
5. **Public law provenance**: for federal statutes, link amendments to
   their enacting public law numbers (already parsed into
   `public_laws_json`) so we can answer "what did 26 USC 32 look like
   after Public Law 117-169?".
6. **Tests**: round-trip tests that ingest two versions of the same
   section and verify `as_of` returns each.
