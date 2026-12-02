# Historical versioning (`as_of`)

## Current behavior

- **Statute lookups.** SQLite and PostgreSQL raise
  `axiom_corpus.storage.base.UnsupportedAsOfError` when a lookup supplies
  `as_of`. `AxiomArchive.get()` propagates the error. When a request reaches
  a statute lookup with a well-formed `as_of` date, the section and subsection
  routes under `/v1/sections/` and the full-citation route under `/v1/citation/`
  return HTTP 422 with `{"detail": "Omit as_of for statute lookups."}`.
  FastAPI returns a validation 422 with a list in `detail` for a malformed
  date. With valid query parameters, the full-citation route returns HTTP 400
  if it cannot parse the citation. Omit `as_of` to retrieve the stored section.
- **eCFR regulations.** `axiom_corpus.converters.ecfr.ECFRConverter` sends
  the `as_of` date to the eCFR API. For example,
  `fetch("26/1.32-1", as_of=date(2020, 1, 1))` requests § 1.32-1 from the
  January 1, 2020 snapshot. Until the converter matches exact section numbers
  ([issue #1024](https://github.com/TheAxiomFoundation/axiom-corpus/issues/1024)),
  a request for a section number that is a prefix of another section number
  can return the other section, such as `1.32-10` for `1.32-1`.

## Known gaps

1. **No versioned schema.** `sections` has `enacted_date` and `last_amended`
   columns. The unique section key is `(title, section)` in SQLite and
   `(title, section, jurisdiction, doc_type)` in PostgreSQL. There is no
   `valid_from` / `valid_to` or history table.
2. **No reconstruction of section history.** The
   [USLM statute parser](../src/axiom_corpus/parsers/us/statutes.py) reads the
   XML it receives. The [CLML parser](../src/axiom_corpus/parsers/clml.py)
   extracts amendment metadata from substitutions and their referenced
   commentaries. The
   [New York statute parser](../src/axiom_corpus/parsers/us_ny/statutes.py)
   converts sections from Open Legislation API responses.
3. **No effective-date selection.** Corpus locks record source captures across
   versions and identify their bytes by digest. Archive statute lookups do
   not select among stored versions by effective date. See
   [Corpus storage outside git](corpus-storage.md).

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
4. **Source snapshot dates.** Record which effective dates the locked source
   snapshots cover so ingest can reconstruct section histories.
5. **Public law provenance**: for federal statutes, link amendments to
   their enacting public law numbers (already parsed into
   `public_laws_json`) so we can answer "what did 26 USC 32 look like
   after Public Law 117-169?".
6. **Tests**: round-trip tests that ingest two versions of the same
   section and verify `as_of` returns each.
