# Corpus Pipeline

The durable corpus contract is source-first:

1. snapshot official source material
2. build an independent source inventory
3. extract normalized provision records with provenance
4. compare inventory coverage to normalized provisions
5. load Supabase/search/reference indexes from normalized provisions
6. publish corpus-specific JSONL or database exports from normalized provisions

## Source Eligibility

Default corpus inputs are primary official sources: enacted statutes, adopted
regulations, agency manuals, state plans, waiver approvals, policy memoranda,
and other documents issued by the authority responsible for the policy.

Compiled or analytical secondary sources, including federal or third-party
reports that summarize state choices, should not be ingested as corpus sources
by default. They can be used as QA checklists or gap-finding references outside
the corpus contract. If a compiled source becomes necessary, add it deliberately
as its own document class with explicit provenance and do not let it substitute
for available primary documents.

External model repositories and citation lists can also be used for discovery,
but not as pipeline dependencies. For example, PolicyEngine-US references are a
useful offline checklist for finding official policy documents; corpus
ingestion must still re-fetch primary official sources directly and preserve
only the external citation path as discovery provenance. See
`docs/source-discovery-checklist.md`.

## Storage

The artifact root is designed to map directly to R2:

```text
sources/{jurisdiction}/{document_class}/{run_id}/...
inventory/{jurisdiction}/{document_class}/{run_id}.json
provisions/{jurisdiction}/{document_class}/{version}.jsonl
coverage/{jurisdiction}/{document_class}/{version}.json
exports/{format}/{jurisdiction}/{document_class}/{version}/...
analytics/{version}.json
objects/sha256/{prefix}/{artifact_sha256}
releases/{release}/{release_content_sha256}.json
```

R2 should hold official source snapshots, source inventories, normalized
provision JSONL, coverage reports, analytics snapshots, and corpus exports.
Supabase should hold derived indexes such as `corpus.provisions`,
`corpus.provision_references`, search functions, embeddings, and count views.

Do not put generated interchange XML in the main source/provision path. Format
conversion belongs outside `axiom_corpus.corpus`; corpus ingestion should depend
only on source snapshots, inventories, normalized provisions, coverage, and
derived database/search indexes.

Artifact sync is explicit and dry-run first:

```bash
axiom-corpus-ingest sync-r2 \
  --base data/corpus

axiom-corpus-ingest sync-r2 \
  --base data/corpus \
  --prefix sources \
  --prefix inventory \
  --jurisdiction us-co \
  --document-class policy \
  --version 2026-04-30 \
  --apply
```

Use `artifact-report` to compare local artifacts, optional R2 objects, coverage,
and Supabase count snapshots by `jurisdiction + document_class + version`:

```bash
axiom-corpus-ingest artifact-report \
  --base data/corpus \
  --supabase-counts data/corpus/snapshots/provision-counts-2026-04-30.json \
  --include-r2 \
  --output data/corpus/analytics/artifact-report-2026-04-30.json
```

Bare named selector plans resolve only to the tracked
`manifests/releases/<name>.json`; callers may instead pass that explicit path.
Selectors must use an immutable name and `current` is reserved. Use
`--release <name>` for a selected diagnostic report or `--all-scopes` for an
exhaustive report. Production selection comes only from the signed database
pointer.

The publication controller accepts only the canonical selector in a clean,
fully committed checkout. It creates the only authoritative release object
after exact source-reference validation, conditional content-addressed R2
writes and readback, and comparison of canonical provision/navigation
projection digests against direct database evidence:

```bash
python scripts/publish_corpus.py \
  --release manifests/releases/nz-rulespec-2026-07-10.json \
  --dry-run
```

Before promoting or publishing a release, validate the release against local
artifacts, optional R2 presence, Supabase count snapshots, persisted coverage,
and basic provision invariants:

```bash
axiom-corpus-ingest validate-release \
  --base data/corpus \
  --release nz-rulespec-2026-07-10 \
  --supabase-counts data/corpus/snapshots/provision-counts-2026-05-02.json \
  --include-r2
```

That command is a diagnostic preflight. Optional count snapshots do not
authorize publication. The protected publisher signs the complete artifact
inventory, including every referenced source file, and requires live exact
row counts and projection digests before signing and again during activation.

See `docs/named-release-publication.md` for the signing and transactional
activation contract.

## Federal eCFR

The eCFR adapter uses structure JSON for independent inventory and full title
XML for official source snapshots plus normalized provision extraction.

```bash
axiom-corpus-ingest inventory-ecfr \
  --base data/corpus \
  --version 2026-04-29 \
  --as-of 2024-04-16

axiom-corpus-ingest extract-ecfr \
  --base data/corpus \
  --version 2026-04-29 \
  --as-of 2024-04-16 \
  --expression-date 2024-04-16 \
  --workers 2 \
  --allow-incomplete
```

Use an eCFR date that the public API actually serves. The corpus version can be
the local build or release date; the source `as_of` date remains provenance.

The Versioner API's full-XML endpoint requires response compression (it answers
`406 Not Acceptable`, support code 11, to a request without an `Accept-Encoding`
header); the adapter offers gzip and deflate and decodes the reply itself.

Title 26 numbers many sections after the Code subsection they implement
(`1.401(k)-1`, `31.3121(a)(1)-1`, `31.3121(a)-1T`). Parentheses are not legal in a
citation-path segment, so the adapter folds each parenthesised group into hyphens in the
path (`us/regulation/26/1/401-k-1`, `us/regulation/26/31/3121-a-1-1`) while the
citation label, legal identifier, `ecfr:section` identifier, metadata and reader URL keep
the official form. `--section` selectors take the official form (`--section '1.401(k)-1'`).
Before 2026-09-13 such identifiers were skipped by the inventory and truncated by the XML
pass, so no earlier scope contains one.

Title 41 numbers each part within its chapter: part 60-20 is part 20 of chapter 60, and
its sections are 60-20.1, 60-20.2, and so on (`us/regulation/41/60-20/1`). The identifier
alone cannot say whether a hyphenated prefix is a part, because 14 CFR part 241 numbers
its own sections 19-8.1 to 19-8.10, so the adapter reads a hyphenated part only inside
that part; every other identifier parses as before. `--only-part 60-20` and
`--section 60-20.1` take the official form, and lettered or numbered part appendices take
the same part grammar (`Appendix A to Part 60-300` is
`us/regulation/41/60-300/appendix-a`). Before 2026-10-12 the inventory skipped these
sections and the XML pass read `60-20.1` as part 20, section 1; no release selector under
`manifests/releases/` carried title 41 then.

A few live section identifiers break the PART.SECTION form (the eCFR's own reader files
the stray-space and rule-numbered ones as appendices). The adapter reads each only where
the enclosing part confirms it:

| Published identifier | Citation path | Confirmed by |
| --- | --- | --- |
| `105.60.001` in part 105-60 | `us/regulation/41/105-60/001` | the dotted spelling of the enclosing hyphenated part |
| `52. 36`, `1222. 27` | `us/regulation/36/52/36`, `us/regulation/12/1222/27` | another section of the part names part 52, 1222 |
| `3141. 5` in 43 CFR part 3140 | `us/regulation/43/3141/5`, as its sibling `3141.3`; it belongs to part 3140, as below | another section of part 3140 names 3141 |
| `956.1 (Rule 1)` | `us/regulation/39/956/1` (heading keeps "(Rule 1)") | another section names part 956; the rule number is the section number |
| `03`, `1-1`, `19-8.1` in 14 CFR part 241 | `us/regulation/14/241/03`, `.../1-1`, `.../19-8.1` | no section of part 241 names any part; the number is digits joined by `-` or `.` and does not begin with `241` |

No confirmed reading takes a path that another section of the same part would take; a
refused dotted spelling keeps the earlier reading. The inventory reads this evidence
from the title structure, and `extract-ecfr` gives the same evidence to the XML pass, so
the two passes confirm the same sections. Headings drop one designation (`Sec. 1-1`,
`Section 03`, `§ 52. 36`). The inventory records that heading because the eCFR's
`label_description` splits inside `52. 36`. `--section` selectors take the PART.SECTION
form (`241.19-8.1`, `105-60.001`). Before this change the inventory skipped 61 of these 62
sections and filed `105.60.001` under part 105 (`us/regulation/41/105/60.001`), and the
XML pass read `19-8.1` as part 8, section 1. No locked eCFR source contains these parts.

A section may be numbered for a part other than the eCFR part that holds it. The title
43 fixtures in `tests/test_corpus_ecfr_group_part_sections.py` model BLM group part
3800: its subpart 3809 holds 43 CFR 3809.1, and the structure fixture has no part 3809.
Such a section keeps the path of its citation, `us/regulation/43/3809/1`.
It belongs to the part that holds it:

- its parent is `us/regulation/43/3800/subpart-3809`;
- `--only-part 3800` includes it, and `--section 3809.1` selects it;
- its source URL is on part 3800's eCFR page;
- `metadata.enclosing_part` is `3800`.

An inventory that would put two items under one citation path fails, and so does a
retained XML (`--source-xml`) whose selector names two sections. When XML is parsed,
fresh or reparsed, two elements under one selected path are a fatal validation error,
even with `--allow-incomplete`. Complete cached provisions whose pinned source hashes
match are reused as before; their XML is not re-checked for duplicate paths.
A retained-XML rebuild that fails identity validation, or cannot parse the previous
run's inventory or provisions, preserves the previous run's artifacts, including its
source snapshot. Cached graphics are read only after the snapshot is replaced, so a
cached graphic that is unreadable or invalid can leave the new snapshot beside the old
provisions (#934). In the XML, a section numbered for another part is read only from an
identifier the structure grammar reads whole, so an identifier that merely contains
one (`19-3809.1`) cannot take its path.

Source XML and graphic writes wait until every pending title has passed fatal
validation. An ordinary resume reuses cached provisions only when their source
bytes match the inventory's pinned hashes; missing or changed snapshots are reparsed.

Targeted rebuilds are scoped and do not certify the whole source:

```bash
axiom-corpus-ingest extract-ecfr \
  --base data/corpus \
  --version 2026-04-29 \
  --as-of 2024-04-16 \
  --only-title 7 \
  --only-part 273 \
  --graphic-transcriptions manifests/us-snap-ecfr-graphic-transcriptions.json
```

When `--only-title`, `--only-part`, or `--limit` is supplied, the run id is
derived from the base version, for example
`2026-04-29-title-7-part-273`. Part-scoped eCFR extraction snapshots the part
XML endpoint, not a whole-title XML file. Image-only formula graphics are
archived from the official Federal Register image host. A reviewed graphic
transcription manifest binds normalized formula text to the exact image
SHA-256; formulas without a transcription remain explicit source-asset markers
instead of disappearing from the provision body.

## Federal Register Activity

The Federal Register adapter is for regulatory activity, not compiled law. It
uses `document_class=rulemaking` and snapshots FederalRegister.gov API result
pages plus per-document metadata and raw text when available. This covers the
feed Marci Harris's institutional AI proposal calls out: proposed rules, final
rules, notices, guidance-like notices, enforcement-related notices, comment
deadlines, effective dates, agencies, dockets, RINs, and CFR references.

FederalRegister.gov's API does not require an API key. Treat this as the
activity stream that may later amend compiled eCFR text; do not merge it into
the eCFR `regulation` scope.

```bash
axiom-corpus-ingest extract-federal-register \
  --base data/corpus \
  --version 2026-05-15 \
  --start-date 2026-05-01 \
  --end-date 2026-05-15
```

The default types are `RULE`, `PRORULE`, and `NOTICE`. Narrow smoke runs can
use `--document-type`, `--term`, and `--limit`; those filters become part of the
run id so a targeted sample is not confused with a complete daily or monthly
feed.

## Federal US Code

The US Code adapter ingests official USLM XML by title. It snapshots the XML
under `sources/us/statute/{run_id}/uslm/`, derives a title/section source
inventory from the XML identifiers, and writes normalized provision JSONL.

```bash
axiom-corpus-ingest extract-usc \
  --base data/corpus \
  --version 2026-04-29 \
  --source-xml data/uscode/usc26.xml
```

For a new numbered-line capture, pass both `--numbered-lines` and
`--law-text-only` to `axiom-corpus-ingest extract-usc`. The first starts each
nested provision on a line and ends the line when a provision or continuation
closes. Numbering inside quotations, notes and tables does not start a new
line. The second keeps text beside paragraph blocks and moves editorial
footnotes to metadata.
Use the same options with section filters and the release dates. Set
`numbered_lines: true` and `law_text_only: true` on the corresponding XML
recovery plan entry. Leave these keys absent for older captures that used
neither option.

Before the first capture, compare each local House title (12, 20, 26 and 42)
with the rows produced by both options. For example, run

```bash
uv run python scripts/compare_usc_title_rows.py usc20.xml --numbered-lines --law-text-only
```

The script also accepts a single-member House ZIP. It checks each section and
its descendant rows against XML words in order, excluding each row’s own
number and heading. It reports mixed lines as a citation path and a one-based
line number. A word mismatch prevents line alignment for that row. Investigate
any difference or mixed line (exit status 1) before capture.

The title is inferred from USLM `docNumber` or identifiers by default. If
`--source-as-of` and `--expression-date` are omitted, the adapter uses each
USLM file's `dcterms:created` date when present. Targeted smoke runs can use
`--limit`; that produces a scoped run id such as `2026-04-29-title-26-limit-25`
and only certifies coverage for that scoped inventory.

`--source-zip` takes the publisher's single-member release-point zip
(`xml_usc42@119-103.zip`) instead of `--source-xml`. The zip is then retained
byte-for-byte as the inventoried source under `sources/us/statute/{run_id}/olrc/`
(inventory and provision `source_path` and `sha256` point at the zip, and
`metadata.source_archive_member` names the parsed member), which keeps Title 42
scopes under GitHub's 100 MB file limit: the extracted `usc42.xml`
is 113,735,961 bytes (113.7 MB) at release point 119-103.
The zip is refused before parsing if it is over 512 MiB, if any member name is
unsafe (absolute, drive-letter, backslash, NUL, or an empty, `.` or `..`
segment), if a member is a symlink, encrypted or duplicated, or if the member
inflates past 512 MiB or has corrupt compressed data. Release validation reruns
these checks on each retained `olrc/*.zip`.

```bash
axiom-corpus-ingest extract-usc \
  --base data/corpus \
  --version 2026-09-13-wic-statute-1786 \
  --source-zip xml_usc42@119-103.zip --title 42 \
  --source-url https://uscode.house.gov/download/releasepoints/us/pl/119/103/xml_usc42@119-103.zip \
  --section 1786
```

For a historical vintage, pass the prior release point's zip with
`--prior-release-point`. Every inventory item and provision row then takes
`--source-url` (the release point download, required with the flag) as its
`source_url`; without the flag, rows link to the per-section reader page for
the current preliminary edition, which displays the current text rather than
the snapshot's. Give the vintage its own version and set `--source-as-of` and
`--expression-date` to the release point's date, so it stays distinct from
the current-text scope that carries the same citation paths:

```bash
axiom-corpus-ingest extract-usc \
  --base data/corpus \
  --version 2026-09-23-tax-statute-policybench-rp-118-209 \
  --source-zip xml_usc26@118-209not159.zip --title 26 \
  --source-as-of 2024-12-23 --expression-date 2024-12-23 \
  --source-url https://uscode.house.gov/download/releasepoints/us/pl/118/209not159/xml_usc26@118-209not159.zip \
  --prior-release-point \
  --section 67 --section 170
```

For a complete local US Code source directory:

```bash
axiom-corpus-ingest extract-usc-dir \
  --base data/corpus \
  --version 2026-04-29 \
  --source-dir data/uscode
```

That writes combined artifacts at `inventory/us/statute/{version}.json`,
`provisions/us/statute/{version}.jsonl`, and
`coverage/us/statute/{version}.json`.

## Colorado

Colorado statutes are ingested from the official CRS DOCX release:

```bash
axiom-corpus-ingest extract-colorado-docx \
  --base data/corpus \
  --version 2026-04-29 \
  --release-dir data/statutes/us-co/2025-crs
```

Colorado regulations are ingested from current Secretary of State CCR PDFs and
rule-info pages. Use `--download-dir` for a first official snapshot; use
`--release-dir` to rebuild normalized records from a saved snapshot without
re-fetching the state site.

```bash
axiom-corpus-ingest extract-colorado-ccr \
  --base data/corpus \
  --version 2026-04-29 \
  --download-dir data/regulations/us-co/ccr-2026-04-13
```

The SNAP rule manual is part of the CCR source as `10 CCR 2506-1`, so it is
loaded under `us-co/regulation` with rule-manual metadata rather than as a
separate corpus class.

## State Statutes

Production state statute ingestion should be manifest-driven so each active
scope has a reproducible adapter, source path, source date, and corpus version.
The current active state statute batch is tracked at
`manifests/state-statutes.current.yaml`.

```bash
axiom-corpus-ingest extract-state-statutes \
  --base data/corpus \
  --manifest manifests/state-statutes.current.yaml \
  --dry-run

axiom-corpus-ingest extract-state-statutes \
  --base data/corpus \
  --manifest manifests/state-statutes.current.yaml
```

Use `--only-jurisdiction`, `--only-source-id`, and `--limit-per-source` for
smoke runs or targeted rebuilds. Supported state statute adapters are
`dc-code`, `cic-html`, `cic-odt`, `colorado-docx`, `texas-tcas`,
`ohio-revised-code`, `minnesota-statutes`,
`nebraska-revised-statutes`, `washington-rcw`,
`california-codes-bulk`, and `local-state-html`.

The `nebraska-revised-statutes` adapter snapshots the official Nebraska
Legislature statute index, chapter TOCs, and per-section HTML pages. Its
manifest entry can fetch live official sources or rebuild from a saved
`source_dir`; do not add the Nebraska scope to an immutable named selector
until a full run has completed, coverage validates, and its source references
and artifacts are ready for publication.

`local-state-html` snapshots cached official HTML files and converts them into
the same source-first inventory, provision JSONL, and coverage artifacts as the
other adapters. Treat the checked-in
`manifests/state-statutes.local-html-smoke.yaml` manifest as a migration smoke
path only: its cached directories are not presumed to be complete official
state-code releases, so they should not be added to an immutable named selector
until source completeness has been separately established.

Use `state-statute-completion` for the production completion view across all
50 states plus DC. The report compares expected jurisdictions against the
current release, local source-first artifacts, optional R2 objects, Supabase
count snapshots, and the latest `validate-release` output. It distinguishes
productionized states from local-but-unpromoted, Supabase-only legacy, partial,
and missing source-first extractions.

Use `regulation-completion` for the same production completion view across
federal regulations plus every state and DC. This is intentionally broader than
the current release: today it identifies the completed federal eCFR and Colorado
CCR scopes and leaves the remaining state regulation jurisdictions in the
source-first backlog.

Use `docs/agent-ingestion-runbook.md` and
`manifests/state-statute-agent-queue.yaml` when assigning parallel agent work.
The queue separates validated states, release-repair states, and states that
are ready for one-agent-per-jurisdiction source-first adapter work.

```bash
export RELEASE_SELECTOR=manifests/releases/immutable-release-name.json
axiom-corpus-ingest state-statute-completion \
  --base data/corpus \
  --release "$RELEASE_SELECTOR" \
  --supabase-counts data/corpus/snapshots/provision-counts-2026-05-10.json \
  --include-r2 \
  --output data/corpus/analytics/state-statute-completion-current.json

axiom-corpus-ingest regulation-completion \
  --base data/corpus \
  --release "$RELEASE_SELECTOR" \
  --supabase-counts data/corpus/snapshots/provision-counts-2026-05-10.json \
  --include-r2 \
  --output data/corpus/analytics/regulation-completion-current.json
```

Replace `immutable-release-name` with the exact named selector being audited;
completion reports never resolve a mutable release alias.

Primary SNAP policy documents that are not codified in CCR can be ingested from
an explicit official-document manifest. This is for primary sources such as
state plans, waiver approvals, agency memoranda, and agency policy pages. Do not
add compiled State Options Report-style summaries to this manifest.

```bash
axiom-corpus-ingest extract-official-documents \
  --base data/corpus \
  --version 2026-04-30 \
  --manifest manifests/us-co-snap-primary-policy.yaml
```

Each entry of a jurisdiction outside `gh`, `ng`, `nz`, `ug`, `uk`, `us` and
`zm`, and each `us-pr` entry, must state the `language` of the captured text
(`language: es`). Without it the build stops before it downloads anything.
State a language only when the source names the language of the text or someone
has read the text; the country, the OCR setting or a title does not settle it.
Entries that wait for a reader are listed in
`tests/fixtures/manifest_language_unsettled.txt`. An English default does not fit
every document of those countries: a Spanish form of a state needs `language: es`.

A `language` is two or three small letters with at most one further part for
script or region, such as `zh-hant` or `pt-br`. Private codes are not supported.
A manifest that gives one key two values is refused.

### Documents without text

Coverage compares citation paths, not text, so it cannot see that a document gave
none. The run therefore stops, before it writes any row, when no block of a document
holds a letter or digit in its body: a content selector or section pattern that matches
nothing, a scan without OCR, an empty page. It reads every document first and names all
that gave no text.

A document that has no text to keep, such as an index of links or a scan retained only
as a source, says so in its manifest entry:

```yaml
extraction:
  no_text_reason: Index page; it holds only links to separate manual topics.
```

The document then gets its root row alone and is listed under `documents_without_text`
in the command's output. The rows do not record the reason, so adding one to the entry
of a stored capture leaves its rebuilt rows as they were. A reason on a document that
does give text is refused; remove it. JSON read with `segmentation: source_only` needs
no reason. The release content check still asks for a review of each such row
(`manifests/reviewed-empty-nodes.yaml`).

### PDF page filters

The page filters `page_windows`, `start_page`, `end_page`,
`start_after_pattern`, `drop_lines`, `drop_line_patterns` and
`page_header_patterns` work only with the `single_block`, `numbered_sections`,
`labeled_sections` and `dated_sections` PDF segmentations
(`volume_part_sections` reads `drop_line_patterns` only). The default per-page segmentation
writes a row for every page that has text and reads none of them, so
extraction stops with an error that names any page filter set without one of
those segmentations.

Extraction also stops when the `start_at_pattern` of a page window matches no line, and
shows the lines nearest to it, or when a window keeps no text. OCR often misreads signs:
it can print `§` as `8` or `$`, so anchor an OCR window with `^[§$8]\s*20\b` rather than
`^§\s*20\b`.

`drop_lines` and `drop_line_patterns` drop a line they match wherever it sits,
except a bare number (a line of digits only). A bare number goes only where a
page number prints: in the page's margin (no line the filters keep shares its
row, and every kept line on the page lies below it, or every one lies above
it), or in the place matched bare numbers print page after page (the same
height, within 3 points, on at least 30% of the pages with text and on two or
more). So `^\d{1,3}$` removes the page number in the running header or footer,
even beside header text the filters keep, and keeps a table cell, list number
or citation title that is the same kind of number. Position decides, not the
value: a bare number with no kept text beside it and none above (or none
below) still goes, and so does a cell that sits at a page-number height on
that many pages. Where that matters, drop the page number with
`page_header_patterns` instead of a bare-number `drop_line_patterns` entry. A
bare number the page cannot place, OCR text or text that does not run left to
right, is dropped wherever it sits.

### Tables and paragraphs in PDF sections

`labeled_sections` writes the running text of a PDF section as one paragraph. Three opt-in
keys keep more of the printed form. Without them extraction is unchanged.

- `ruled_table_rows` is a list of PDF pages, counted from 1. On these pages each row of a
  table with ruled lines becomes one line, its cells from left to right, and the table is
  a paragraph of its own. A table that goes on over the page end stays together if both
  pages are named, and two tables with nothing printed between them are one paragraph.
  An empty cell before a filled one keeps its place through bars: `1 |  | $20`.
- `place_ruled_tables` is for pages of `ruled_table_rows` that draw their text first and their
  tables after it. Without it such tables stand behind the last line of the page, away from
  their captions and sometimes in the wrong section. It has an entry for each table, with the
  table's last row and the two lines of the page between which the table goes. Its form is
  described below.
- `paragraph_start_pattern` is a pattern for the printed lines that open a new paragraph,
  such as `^\(\d\) ` for `(2) Refundable portion.` It doesn't touch table lines.

```yaml
extraction:
  segmentation: labeled_sections
  paragraph_start_pattern: '^\(\d\) '
  ruled_table_rows: [5, 6, 7]
```

`ruled_table_rows` takes plain grids only. Extraction stops with an error if a named page
has no such table, if cells are merged, if a line reaches over the edge of a row, if the PDF
draws a row in pieces, if a cell lists several bare amounts under one another, if a row
stands before the first section or where a section label needs its heading
(`label_only_requires_heading`), or if `drop_lines` or `drop_line_patterns` matches a row.
It doesn't work with `ocr`, `force_ocr`, `sort_text`, `text_replacements`,
`join_line_end_hyphens` or `section_subdivisions`. A table row is never read as a heading or
a part of one, as a page header, or as the line of a start or stop pattern, whatever the
patterns match. A `paragraph_start_pattern`, `start_at_pattern` or `start_after_pattern`
that matches no line is an error too. Compare each named page with a picture of it, and do
so again after an update of PyMuPDF, whose table finder gives the cells.

**The place of a table (`place_ruled_tables`).** The two entries for page 12 of Rev. Proc.
2025-32, which has two tables:

```yaml
  ruled_table_rows: [12]
  place_ruled_tables:
    - page: 12
      last_row: "Over $384,350 $103,291.75 plus 37% of the excess over $384,350"
      after: "12"
      before: "TABLE 5 - Section 1(j)(2)(E) – Estates and Trusts"
    - page: 12
      last_row: "Over $16,000 $3,851 plus 37% of the excess over $16,000"
      after: "TABLE 5 - Section 1(j)(2)(E) – Estates and Trusts"
      before: '.02 Unearned Income of Minor Children Subject to the "Kiddie Tax". For taxable'
```

Extract the pages with `ruled_table_rows` alone first. The entries of a page stand in the
order in which its tables come out then. `last_row` names the table: it is the whole last
row, as it comes out. The first row wouldn't do, because it is often the same heading in every
table. `after` and `before` are whole lines of text as the PDF draws them, a page number
included, and `before: null` stands for the end of the page. A page without an entry stays as
it is.

The code checks that

- the last rows of the entries and of the page's tables are the same ones in the same order,
  and no two of them are equal;
- both lines stand on the page exactly once, as lines of text and not of a table;
- no other line of text stands between them, or after the first one with `before: null`;
- each table that PyMuPDF finds on the page has a row of its own, and so an entry. A table
  inside a cell of another one has none;
- a second reading without `place_ruled_tables` gives the same sections in the same order,
  the same lines of text in each, page by page, and the same table rows. Only the rows may
  stand elsewhere. So a table that changes what the reader takes for a running header or for
  the rest of a title stops the extraction.

Otherwise the extraction stops with an error that quotes the lines or rows, or says how many
tables have no row. The code doesn't judge whether a table's place is right: whoever writes
the entries compares each table with the printed page. A table above the first line of its
page can't be placed. All rows of a table go to its place together, in the order in which the
page draws them, and so do two tables with the same two lines. `page_header_patterns` looks
for the running header after the tables are in place.

Look for these cases in the comparison:

- A table without full ruled lines on a named page stays running text if the page also has a
  ruled one.
- A cell with amounts in other forms stays one line, for example `$10 a month/$20 a month`,
  `$10 - $19` or `-$10`.
- A cell that the PDF draws from bottom to top reads backwards, and so do whole rows: the
  lines stay in the order in which the page draws them.
- A title inside a ruled box is a table row, so `start_at_pattern` and `stop_at_pattern` pass
  over it. The text can start or stop at a later line, or not at all.
- A running header inside a ruled box stays in the text, because `page_header_patterns` passes
  over table rows.

### Dated sections in PDFs (`dated_sections`)

Some agency manuals open every section with a numbered heading and, right
under it, a revision line, and print the same numbered lines again at the top
of each page as breadcrumbs. The Arkansas SNAP Certification Manual is one:
`4860 Accessibility of Vehicles` then `SNAP Manual 07/01/01`. A page cut puts
several sections in one unit and records none of their numbers;
`segmentation: dated_sections` writes one unit per numbered section instead,
with the number as the path segment and `section_label`.

- `section_label_line_pattern` fully matches a heading line and names a
  `label` group (and may name a `heading` group). End the label with
  `(?![\d.])`: without it, a cross-reference that continues a sentence at a
  page top (`4602.`) reads as label `460` with heading `2.` and is dropped as
  a breadcrumb.
- `section_date_line_pattern` fully matches the revision line; its optional
  `heading` group takes the end of a heading printed on that line.
- A numbered line opens a section only when a revision line follows it within
  `section_heading_max_lines` lines (default 3, counting the numbered line;
  the lines between are the rest of a wrapped heading). The revision line
  stays as the first line of the section text, so the printed date is in the
  text, and is also recorded as `section_date_line`.
- A revision line with no numbered line above it is a sub-heading without a
  number and stays in its section's text.
- The run of numbered lines at the top of a page (breadcrumbs) and numbered
  lines right before a section's heading (parent headings) are not text: they
  are recorded once in the section's `context_headings`. Breadcrumbs name the
  sections printed on that page, so `context_headings` can also name the
  section itself or the next one; it is not a parent chain. The run ends at a
  label it already holds: that line is the section's own heading printed
  again under the breadcrumbs.
- The running header must go wherever it sits in the page's text stream. A
  PDF can emit one breadcrumb before the header, which `page_header_patterns`
  (first lines only) then misses; add the header to `drop_line_patterns` too.
- `section_outline_labels: true` also reads the PDF's outline (bookmarks):
  its labels count as known headings for the page-top rule, and a numbered
  line the outline lists on that page (or the one before or after) opens a
  section with no revision line when the next line is text.
- A label that would open two sections stops the extraction with the pages
  of both.

The page filters above apply. `scripts/build_ar_snap_page_section_migration.py`
maps the Arkansas manual's former page paths to the sections that hold each
page's text (`data/corpus/migrations/us-ar/`).

### Volume, Part and section cuts in PDFs (`volume_part_sections`)

Some agency manuals print a running header that names the Part and the page,
and inside a Part open a lettered section (`A.`) and a numbered subsection
(`3.`) with the label at the left margin and the title indented beside it.
The Virginia SNAP Full Manual is one: `10/24 VOLUME V, PART VII, PAGE 3`.
`segmentation: volume_part_sections` writes one unit per Part, section and
subsection (`part-vii`, `part-vii/f`, `part-vii/f/3`), one per Part appendix
(`part-vii/appendix-ii`), and one per header title for the pages that print
no Part (`table-of-contents`, `definitions`). `metadata.unit_kind` records what the unit is: `contents` (a
Part row: the Part's printed contents pages), `section`, `container` (a
section with no text of its own before its first subsection or item), `appendix`,
`table`, `form`, `front_matter` or `item`. `section_label`, `page_start`,
`page_end` and `printed_dates` (the header dates of the unit's pages) are
also recorded. A section's text stops at its first subsection.

- `part_header_pattern` matches the running header (searched in the first
  `part_header_max_lines` lines from each line of the page, default 6) and
  names a `page` group; it may name `part`, `appendix`, `date` and `title`.
  A page whose `page` is roman is a Part contents page. The header lines are
  not text. `part_header_title_strip_pattern` removes words from the header
  title. `drop_line_patterns` drops other lines (a footer); no other page
  filter is read, and one that is set stops the extraction. A block that the
  text stream gives after the last dropped line (a table drawn last) goes
  before the first earlier line that sits lower on the page.
- A contents-page entry counts with or without its period; without it, the
  next line must sit at the title indent.
- `section_levels` lists the label levels, outer first. Each has a
  `label_pattern` (fully matches the label line and names a `label`
  group), `label_max_left` (default 90
  points), `title_indent_min` and `title_indent_max` (the title's left edge
  minus the label's, default 18 to 54), `title_max_chars` (default 90),
  `long_title_pattern` (a longer title it fully matches is accepted),
  `read_titles` (a list of exact titles, read on the page, that open a unit
  whatever their length, end mark or next line; the order of the labels and the
  contents page's list of labels still hold) and
  `title_upper` (the title must be in capitals; a line right under it goes on
  with it when it is in capitals too or when the title has an open parenthesis).
- When a title's line holds the start of the text (`Averaged - Expenses which`,
  and the next line goes on in lower case), the title ends at the first dash
  with spaces, the dash is dropped and the rest opens the body. This needs a title
  that the contents page or `read_titles` lists. A section with a title only has the title as its body.
- A label opens a unit only when its title starts with a capital, does not
  end in `.`, `,`, `;` or `:` and closes every parenthesis it opens; when the
  next line does not go on in lower case (a sub-label such as `a.` may
  follow) and is not a label of the same level; and when the labels of the
  Part run in order. Where the Part's contents page lists its labels, only a
  listed label opens a unit, and a title that starts with the same two words
  as the listed one admits a label printed without its period and a title
  that is not in capitals.
- `appendix_start_pattern` matches the first line of an appendix that prints
  no appendix in its header.
- `table_page_parts` (`{Part: section letter}`) makes each page of that
  section a `table` unit (`.../table-page-1`); the section is a container.
- `form_parts` lists Parts of forms; each form is a unit
  (`.../form-<number>`). `form_number_pattern` (names a `number` group)
  reads the form numbers from the Part's contents page and from each page. A
  page goes to the form whose printed page range its header page falls in,
  else to the form whose number it prints, else to the form before it.
  `form_pages` (`{PDF page: form number}`) overrides this for a page whose
  printed page number is wrong. A
  form that the contents page lists and that gets no page stops the
  extraction.
- `split_sections_over` (a character count, off by default) gives each item `a.`, `b.`, … of a
  longer section a unit of its own (`part-iv/c/6/a`, `unit_kind: item`). The text before the
  first item stays in the section, and `metadata.section_lead_in` of each item repeats it: it
  can hold a condition or an exception for the item, so read both. A section stays whole
  unless it is one plain list from its first `a.` to its end: at the indent of the letters
  and left of it nothing stands but the next letter. So a list whose letters start again, or
  that has a closing paragraph at that indent, isn't cut, nor is a list directly
  under the word `Example`. What the code can't see: a list of examples that starts after
  some lines of facts, and a closing paragraph, table or centered heading that
  stands right of that indent and so goes into the item before it. Read the pages of each section
  that the option cuts.
- A path that would open two units stops the extraction.

`scripts/build_va_snap_page_section_migration.py` maps the Virginia manual's
former page paths to the units that hold each page's text, and the excerpts
that rulespec-us cites from those pages to the one unit that holds each
(`data/corpus/migrations/us-va/`).

### Page revision stamps in DOCX (`page_revision_stamp`)

The Massachusetts 106 CMR files open each page with a header such as
`Rev. 5/2019 | (2 of 4) | Page | 703.110`. The header of a section's first page is
stored at the end of the section before it, so a stamp found in a body can be the
date of the next section.

`page_revision_stamp`, in DOCX `labeled_sections` only, gives each section the stamps
of the pages that hold its text. `page_start_pattern` matches the first line of a page
header, `stamp_line_pattern` the last one, with the month and year in a `stamp` group.

- `metadata.manual_revision_stamps` lists the stamps as printed, in page order.
- `metadata.manual_revision_date` is the first day of the *next* month (`3/2018` becomes
  `2018-04-01`), because the stamp prints no day.
- `metadata.manual_revision_date_month_only` is the printed month (`2018-03`).
- Both fields are left out when the pages have different months. The day says only that
  this version of the text existed by then. It does not show when the rule began.
- A page header without a stamp, a year outside 1900 to 2099, or a stamp or text
  outside a page stops the extraction.
- A page whose header neither pattern matches is not seen: its text takes the stamp of
  the page before it, without an error. So count the pages of a new file and compare
  the number, as the script below does (`PAGES`).

The option changes stored rows, so use it only for a new scope. Leave it out of a
manifest from which a locked scope is rebuilt;
`scripts/repro/us_ma_tafdc_page_revision_dates.py` is an example.

A manual that prints an *effective* month gets the same pair:
`metadata.manual_effective_date` is the first day of the next month and
`metadata.manual_effective_date_month_only` the printed one.
`metadata.expression_date_month_only` marks a row whose `expression_date` comes from it.
The day is up to a month late, which matters for an amount: give no date to a page that
prints one. `scripts/repro/us_vt_ga_ct_manual_page_dates.py` is an example.

### Numbers split over inline elements (`html_join_inline_text`)

The reader writes a space between any two strings of a web page. Some publishers' pages
print one number or word in several inline elements: the Belgian tax office's
`<span>21.526</span><span>,79</span>` reads `21.526 ,79`. For such a page, also when it is
a field of a JSON file:

```yaml
extraction:
  html_join_inline_text: true
```

Inline pieces then join where the page has no white space between them (`21.526,79`). The
option takes only `true` or `false`, for the whole document; any other value, `"false"` in
quotes too, and the option inside an entry of `anchor_ranges` are errors that name the
document.

An inline element that the page hides, with `hidden` or `display:none`, is left out and parts
nothing: `145`, a hidden `6` and `7` read `1457`. Anything else that is hidden reads as
without the option: a block, such as a section that opens on a click, keeps its text, apart
from the text around it, and a line break parts. Nothing else in a text changes but its
spaces.

With the option, what `html_text_selector` matched is all that is read. If none of it has
text that is read, the document has no text and the run refuses it. Without the option, and
if the selector matches nothing, the reader takes the whole page then.

The patterns of `labeled_sections` and the navigation filter read the joined text, so a row
can appear or drop out:

- a heading pattern that finds a split number behaves differently with the option on. Where
  a page prints `20.` in two pieces, `(?P<label>\d(?: \d)?)\.` finds `2 0.` without the option
  and nothing with it, and section 20 runs on in the row of the section before it. A pattern
  for the whole number (`\d+`) finds it only with the option;
- two links without a space between them, `Accueil` and `Contact`, become the row
  `AccueilContact`.

These still part words:

- a block, a table cell, a line break, an image, and any element that is not a known
  inline element;
- a raised or lowered figure (`sup`, `sub`, `vertical-align`), on both sides: `145` with a
  raised `6` reads `145 6`, as without the option. A raised figure in two pieces is one
  figure, unless one of them is in a link that the other isn't in: the footnotes `1` and `2`
  don't read `12`;
- struck text, and the place of an element that a drop selector removes, unless the page
  hides that element;
- an inline element with a `class`. The reader does not read style sheets, so it cannot see
  whether one raises the class. A number split at such an element stays split;
- an inline element whose `style` has a `display` other than `inline`, a `position`, a
  `float`, a `font-variant-position`, a `visibility` other than `visible`, or a margin or a
  padding that is not zero or that is computed (`var(--gap)`). A border alone does not part,
  nor does `display:inline` or `margin:0`;
- an inline element with a `style` that the reader cannot read whole, such as one with
  brackets in brackets (`rgb(var(--ink))`). It reads as without the option, also when it is
  hidden. Of the declarations with one name the last counts, and one marked `!important`
  before all others. A `text-decoration` with a `var(…)`, of its color too, counts as struck.

Preformatted text is not joined by the option. A `pre` element reads as its source has it,
with the option and without, so `145` with a raised `6` and then `7` reads `14567` there. Only
an element that a drop selector takes out leaves a space there too, with the option on. A
`pre` that is read as a part of something else (a table, a list item, a `blockquote`, an
`anchor_range`, an HTML field that is read as one text) is read like the text around it, with
the option too.

Pieces that only a style sheet or a script keeps apart grow together: `145` with a footnote
link `6` beside it reads `1456`, unless the link is raised by a tag or a style of its own.

The option changes stored rows, so use it only for a new scope. Compare the numbers of the
rows with the page before you sign.

### Dates in Excel files

A date cell of an `.xls` or `.xlsx` workbook reads as `2025-02-01T00:00:00`, whether the
workbook counts its days from 1900 or 1904. Before 25 December 2026 a date cell of an `.xls`
file read as its day number (`45689`). A filter or column name that is a date must have
the same form as the row.

In an `.xls` file only a cell whose format is one date (`d/mm/yyyy`), or one date and `;@` for
text, reads as a date. A format with more parts, for negative numbers and zero, or with a
condition can print a number as something else, so such a cell keeps its number: `45689` stays
`45689` with `0;yyyy-mm-dd` and also with `d/m/yy;#,##0.00`. A negative number stays a number.

In `.xls` and `.xlsx` files alike, a column name that stands twice gets `_2` at its second place.
If a third column is already called that, a row shows its value for both.

### Retained copies (`local_path`)

A manifest entry with `local_path` reads the document's bytes from that file
instead of fetching them, for a publisher that blocks or breaks automated
fetches. A relative `local_path` is relative to the manifest file. The rows
record the official URL, never the file: `metadata.download_url` is the entry's
`download_url`, else the Google Drive direct link, else `source_url` (the URL a
fetch would have requested), and `metadata.content_type` is the media type of
the declared or detected `source_format`. The source snapshot keeps the
retained bytes and their sha256.

`guard-ingested` rejects a new or changed inventory or provisions artifact whose
`source_url` or metadata `url`/`*_url` field holds a `file:` URL, which would
publish a path on the extracting machine. Body text is not checked: a scanned
document can print a `file:` link itself.

Scopes extracted before this rule record such paths.
`scripts/audit_local_file_urls.py [--release <selector>]` lists the locked ones,
and `scripts/repair_local_file_download_urls.py` writes a successor scope from a
locked scope's own bytes, by re-extraction with the committed manifest or, for
recovery-batch scopes, by rewriting only the leaked URL. It then checks that the
successor differs only in those URLs, their media types and the version.

### Tables in PDFs (`table_rows`, and lists of pages)

The default text of a PDF page comes in the order in which the file draws it. So it
can put an amount away from its label: all labels of a table first and then all
amounts, two tables beside each other run together, or a table after the text that is
printed below it. Three opt-in `extraction` keys of an official-document manifest set
the order. Without them extraction is unchanged.

- `sort_text` writes the page printed line by printed line, across all columns. It
  keeps a table without ruled lines together, and it mixes columns of running text.
- `sort_blocks` orders the page's text blocks from top to bottom (see the next
  section).
- `table_rows` names pages whose tables are written row by row, and `table_row_text`
  lists every line of each of these pages. **A named page is stored as listed, or not at
  all.** `sort_text` or `sort_blocks` on the same page orders the text around its tables.

Use `table_rows` for a document that gives one row per page, the default, and
`ruled_table_rows` (see "Tables and paragraphs in PDF sections" above) for one that
`labeled_sections` cuts into sections; each key is refused where the other belongs.

`sort_text` and `sort_blocks` take `true` for every page or a list of pages;
`table_rows` takes only a list. The pages count from 1, as the PDF counts them:

```yaml
extraction:
  sort_text: [220]
  table_rows: [128]
  table_row_text:
    128:
      - "Standard allowances"
      - "Allowance Amount"
      - "Heating $930"
      - "Telephone $50"
      - "Page 128"
```

By default the rows of the document (`page-1`, `page-2`) count only the pages that have
text. After a page without text their numbers are lower than the PDF's. With
`page_citation_prefix` they carry the PDF's own page number.

A page can't be read with both `sort_text` and `sort_blocks`. Lists and
`table_rows` work only with the default per-page segmentation, and `table_rows`
doesn't work with `ocr`, `force_ocr`, `text_replacements` or on a page that
`amendment_markup` marks. A value that isn't such a list, a page named twice, a page
that the PDF doesn't have and a list on a document that isn't a PDF stop the extraction
before the first page is read.

**The lines.** For each page in `table_rows` a person reads the picture of the page, not the
reader's output, and lists every line in reading order: headings, repeated headings, rows,
running text, footnotes and the page number. A line that the page prints twice is listed
twice. Put each line in quotation marks, in this form:

- A row is its cells from left to right with a space between them, and the printed lines of
  one cell are joined with a space: `Heating $930`. If a cell holds several amounts under
  one another, each beside its own label, each printed line of the row is a line.
- Only where an empty cell stands before a filled one, ` | ` parts all cells of the line:
  `2 | $612 |  | $3,607`, with two spaces between the bars, or `| SNAP | TDAP`. A box with
  words in only one of its cells has no bars.
- Text without a table or a blank line of the file in between is one line, headings
  and paragraphs together. In a border with a table inside, each printed line can be a line
  of its own.

The stored text has to have these lines, in this order, nothing more and nothing less. (The
blank lines between its paragraphs aren't listed.) Otherwise extraction stops before it
writes any inventory, provision or coverage file, and names the page and the first line that
differs, with what the reader writes there and what was listed. The list is a check and
never a source: a page that the reader can't bring into the listed order can't be named.

If the error shows only another form of what the page prints, such as two paragraphs in one
line, look at the page again and correct the list. If it shows other words, another amount or
another order, take the page out of `table_rows`. The headings of two tables beside each
other in one line are another order: each belongs above its own table. If a line differs
from the list, the whole run stops before any row is written. If the reader and the person
who made the list make the same mistake, it stays.

### Metadata-only successor scopes

When only row metadata is wrong or missing, build the successor from the locked
scope's own files with
`axiom_corpus.corpus.metadata_successor.write_metadata_successor`. The caller
passes one function that takes a citation path and its metadata and returns the
new metadata. `scripts/repro/us_or_oar_461_rule_dates.py` is an example.

- Bodies, citation paths and source bytes do not change, and each source file
  keeps its path after the version, so `validate-release` reports no
  `successor_source_path_moved` row.
- Fields that name the version are mapped: `version`, `source_path`, ids that
  hold the version, the inventory's own `version`, and metadata values that are
  paths of the scope's own source files. `migration_provenance` keeps its paths.
- The coverage report names the predecessor in `successor_of_version`. Rows get no
  lineage key: the signed units of an encoded rule compare row metadata, so a new key
  would refuse each of them. A key that the predecessor's row has stays as it is.
  `lineage_in_rows=True` rebuilds scopes that were locked with the keys in each row.
- The function runs for the provision row and for the inventory item. The build
  fails if a key it changes ends with different values in the two. The report
  counts items and rows that have no partner to compare with.
- Nothing is written if a locked file differs from its lock, or if the new
  version already holds or locks other content.

The content-check baseline is keyed by scope and digest. If the predecessor has
findings in `manifests/release-content-baseline.json`, the successor needs its
own entry before a release can select it.

### Amended rule text in PDFs

Register orders and agency letters often print amended rule text with deleted
words struck through and inserted words underlined. The strike and underline
are drawn rules, not text, so default PDF text extraction reads both as ordinary
text. Three opt-in `extraction` keys in an official-document manifest handle
such PDFs. Without them extraction is unchanged.

- `amendment_markup` writes the text with GNU wdiff delimiters:
  `[-deleted text-]` for struck-through text and `{+inserted text+}` for
  underlined text. Its value is `true` (every page) or a non-empty mapping with
  `start_page` and `end_page` (inclusive, positive integers) and an optional
  `typographic_underlines` list. Each marked page row carries
  `metadata.amendment_markup`: the notation and its counts of deleted and
  inserted runs.
  - Removing the delimiters gives back exactly the page text extracted without
    the option. Every marked page is checked against that text.
  - Read the delimiters left to right: outside a run only an opener (`[-` or
    `{+`) is a delimiter, and inside a run only that run's closer (`-]` or
    `+}`) is, the first one ending the run. Do not remove every occurrence of
    the four tokens. A struck run that ends in a literal `[` is written
    `[-[-]`, and an underlined run that ends in `{` is written `{+{+}`.
    Maryland prints a deletion in brackets and strikes the brackets where an
    amendment struck it, so 2025 ch. 604 reads
    `the budget bill [-[-]shall[-] MAY-] specify`: the brackets and "MAY" are
    struck and "shall" is not.
  - Limit the page range to the amended text, so that ordinary emphasis
    underlines elsewhere are not marked.
  - List in `typographic_underlines` any exact phrase whose underline is
    citation typography (an underlined case name, say) rather than an
    insertion. A phrase occurs only as whole words ("Jones" does not occur in
    "Jonesboro"). An occurrence counts, and loses its insertion delimiters, only
    where it is exactly an underlined stretch: its first and last characters
    are underlined and the text next to it is not. Words inside it may be plain,
    like the "v." of a case name. An occurrence inside a longer underlined
    stretch reads as part of that insertion, keeps its delimiters and draws a
    warning. Extraction fails if a listed phrase never occurs as an underlined
    stretch in the marked pages.
- `sort_blocks: true` (or a list of pages, see the section above) orders a page's
  text blocks top to bottom, so a boxed note drawn last in the content stream is read
  where it is printed. This is
  PyMuPDF's block sort, not the order `sort_text: true` gives. Each page is
  checked to hold the same characters as the default text.
- `ignore_actual_text: true` extracts the glyphs drawn inside marked content
  that carries an `/ActualText` replacement (an empty one hides the text)
  instead of the replacement. Those glyphs are not necessarily visible on the page. Check
  the result against a rendering. This key works with every PDF segmentation.

`amendment_markup` and `sort_blocks` work only with the default per-page
segmentation and reject `ocr`, `force_ocr`, `text_replacements` and
`sort_text` (a `sort_text` list may name other pages than these two keys). They read
the page's character layer, PyMuPDF's `rawdict`: the
characters with their positions. `rawdict` leaves out some glyphs that
PyMuPDF's plain-text printer prints: a line whose box has no area, and the last
span of a line (a run in its own font, size or colour) when that span's box has
no area. Glyphs drawn with no width, such as a combining mark or a zero-advance
period, make such lines and spans. Where the `rawdict` reading differs from the
page's default text, the page is read again: its text page is walked with the
printer's test for each glyph, and the glyphs `rawdict` left out are added
where the printer prints them; every character of a re-read page is given as
the printer prints it, so a lone surrogate code point, which `rawdict` passes
through, reads as U+FFFD. They never move a block whose text `rawdict` read or
change how its other glyphs are classified. A page whose `rawdict` reading
already matches the default text reads exactly as before. Extraction stops with
an error naming the page if the walk and `rawdict` do not line up, or if the
result still differs from the default text. This needs PyMuPDF 1.26.6 or later.
`amendment_markup` also fails if a page's own text already contains one of the
delimiters, if a character is both struck through and underlined, or if
`start_page` is past the last page. It fails too if the text spells a delimiter
once its zero-width characters are dropped (`[`, U+200B, `-`) and both
characters sit in the same run or the same plain text, so that no written
delimiter separates them.

The strike and underline classifier is geometric. A visible horizontal rule at
most 1.5 pt thick (a rectangle's height plus its stroke width when stroked, or a
line's stroke width) marks a character when its offset from the text baseline,
in multiples of the font size, is from -0.40 to -0.10 (strike) or from 0.05 to
0.22 (underline). White rules and rules with zero opacity are ignored. So a thin
table rule drawn 1-2 pt under 10 pt text reads as an underline. Extraction
warns (`PdfAmendmentMarkupWarning`) about a page with a rule within 0.03 font
sizes of a threshold, or with a rule from 1.5 to 3 pt thick at a strike or
underline position, which is not classified. Check every new use against a
rendering of the pages or the publisher's HTML before ingesting it.
`scripts/compare_pdf_amendment_markup_with_html.py` compares the marked text
with HTML whose inline styles carry the markup. It labels every character,
normalizes typographic spelling (hyphen, dash and quote variants), and compares
the labels character by character in both directions, so labels swapped between
words or inside a word (a struck and an inserted digit) fail, and so does a word
that moves and changes label.

Before changing the classifier or the reader, measure the change on every
fetched PDF with `scripts/sweep_pdf_amendment_markup.py`. It reads every page
twice, with the extractor at a base git ref and with the working tree, both with
and without `amendment_markup: true` on every page, and sorts each page into one
outcome: identical, fixed (the base refuses the page and the working tree marks
it), marks removed, added or changed, other warnings only, refused, or a changed
default text. It
exits 0 only when no page changes in a way that `--allow` does not name, and
lists every page that is not identical in `details.jsonl`:

```bash
uv run axiom-corpus-ingest corpus fetch --all
uv run python scripts/sweep_pdf_amendment_markup.py run \
  --base-ref origin/main --out-dir ~/.axiom/workspace/amendment-markup-sweep --workers 4
```

See `manifests/us-ca-cdss-acl-06-31.yaml` and
`manifests/us-de-register-13-de-reg-1550.yaml`.

## Coverage

Coverage compares expected source inventory citations to normalized provision
citations. It does not depend on any external interchange format.

```bash
axiom-corpus-ingest coverage \
  --base data/corpus \
  --source-inventory data/corpus/inventory/us/regulation/2026-04-29.json \
  --provisions data/corpus/provisions/us/regulation/2026-04-29.jsonl \
  --jurisdiction us \
  --document-class regulation \
  --version 2026-04-29 \
  --write
```

## Supabase

Supabase stores versioned provision and navigation projections for immutable
named releases. R2 artifacts and signed release objects remain the durable
content boundary; the singleton production pointer selects which exact signed
scope memberships the public current views expose. Historical release objects
remain readable after the pointer moves, and rows belonging to any signed scope
cannot be inserted, updated, or deleted.

The ingestion importer maps normalized provision JSONL into
`corpus.provisions`. Direct loading is staging only: it does not publish a scope
or move the production pointer.

The exact row projection is generated with:

```bash
axiom-corpus-ingest export-supabase \
  --provisions data/corpus/provisions/us/regulation/2026-04-29-title-7-part-273.jsonl \
  --output data/corpus/exports/supabase/us/regulation/2026-04-29-title-7-part-273.jsonl
```

The projection includes deterministic `id`/`parent_id`, hierarchy (`level`,
`ordinal`), provenance (`source_url`, `source_path`, `source_document_id`,
`source_as_of`, `expression_date`), and lightweight metadata fields
(`language`, `legal_identifier`, `identifiers`) that can map to ELI and
schema.org Legislation without making either ontology the internal schema.

To load the projected records into Supabase directly from normalized provision
JSONL:

```bash
SUPABASE_SERVICE_ROLE_KEY=... axiom-corpus-ingest load-supabase \
  --provisions data/corpus/provisions/us/regulation/2026-04-29-title-7-part-273.jsonl
```

If `SUPABASE_SERVICE_ROLE_KEY` is not set, the loader can retrieve it through
the Supabase Management API using `SUPABASE_ACCESS_TOKEN`. Use `--dry-run` to
validate row counts and projection without credentials or network writes.
The service role can stage rows and read pre-sign evidence, but it cannot call
`corpus.activate_corpus_release`; activation requires the separate Management
API query path after local Ed25519 verification.

Production count analytics are document-class aware:

```bash
SUPABASE_ACCESS_TOKEN=... axiom-corpus-ingest snapshot-provision-counts \
  --output data/corpus/snapshots/provision-counts-2026-04-29.json

axiom-corpus-ingest analytics \
  --base data/corpus \
  --version 2026-04-29 \
  --supabase-counts data/corpus/snapshots/provision-counts-2026-04-29.json \
  --write
```

`corpus.provision_counts` is a derived-row count surface. It is not a source
completeness claim; use coverage reports for that.
