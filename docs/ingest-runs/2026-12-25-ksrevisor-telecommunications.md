# Kansas Statutes: chapter 66, article 20, Telecommunications

Date: 2026-12-25. Scope: `us-ks/statute/2026-12-25-ksrevisor-telecommunications-us-ks-chapter-66-article-20` (23 rows). New
documents only. Issuer: Kansas Office of Revisor of Statutes.

## Source

The whole article, 21 sections: K.S.A. 66-2001 to 66-2020, with 66-2005a. K.S.A. 66-2006 is the Kansas lifeline service program.
Read from the root page, the page of chapter 66 and one page a section at https://ksrevisor.gov/, 23 files, 617,651 bytes.
Downloaded 2026-12-25 between 03:18 and 03:23 UTC with a plain client named axiom-corpus. HTTP 200 each, no refusal, no
Last-Modified given.

- Path: `us-ks/statute/<section>`, below `us-ks/statute/chapter-66/article-20`, as chapter 44 article 7 and chapter 79 article 32
  are held.
- Edition: the root page prints "These statutes include amendments and new laws enacted during the 2026 legislative session."
- `expression_date` is the day of the capture, because no page prints a date for the text. Each section's history line gives its
  last amendment (`metadata.source_history`); for 66-2006 it is L. 2013, ch. 110, § 9; July 1.

## Reading

The printable part of each page has the same letters as its row (number, heading, text, history): 19,168 words. Four sections are
repealed (66-2005a, 66-2012, 66-2013, 66-2016) and one has expired (66-2018); their pages print only the history, and the reader
takes the heading "Repealed" or "Expired" from the list of the chapter. The pages' side column (council meetings) changes from day
to day and isn't in the rows. The reader leaves a space before a comma or a bracket that follows a linked section number ("K.S.A. 66-2006 ,", "66-2008 (c)(4)").

66-2006 prints no amount. The state discount is set by the Kansas Corporation Commission.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-state-statutes --base data/corpus --manifest manifests/us-ks-statute-ksrevisor-telecommunications.yaml
```

The manifest's `source_dir` is the scope's own kept pages, so the rebuild sends no request. The hashes stand in
`tests/fixtures/new_documents/us-ks-statute-ksrevisor-telecommunications.json`.
