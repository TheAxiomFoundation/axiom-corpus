# eCFR paragraph units

Status: **adopted 2026-12-03** as an amendment to the granularity policy
([`granularity-policy-proposal.md`](./granularity-policy-proposal.md) §6).
Signing, publication and the release selector still follow the normal ingest
path.

An eCFR section row holds the whole section. 7 CFR 273.11 is 70,728
characters, 273.9 is 56,681 and 273.10 is 51,633. The encoder encodes one
corpus unit per run, so a paragraph that has no row of its own can only be
reached by slicing the section text inside the encoder. This document
describes publisher-confirmed paragraph rows below eCFR sections:
`src/axiom_corpus/corpus/ecfr_paragraphs.py` builds them, and
`scripts/repro/ecfr_paragraph_successors.py` writes them into successor
scopes.

## Relation to the granularity policy

[`granularity-policy-proposal.md`](./granularity-policy-proposal.md) §4 kept
eCFR at the section, because a paragraph tree read from typography is a guess,
and a guess must not become identity. Its §6 amendment (2026-12-03) admits the
rows this document describes. Two facts changed the case for eCFR:

1. eCFR publishes paragraph structure. The renderer page for a section prints
   every paragraph it recognizes as a nested block with an id
   (`<div id="p-273.11(c)(1)">`), and the text inside each block.
2. The corpus already carries inferred eCFR paragraph rows. The July recovery
   scope has 380 rows under 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9,
   written by `scripts/recover_ingest_batch.py` for the paths a plan
   requested.

No paragraph boundary here comes from a label parser. Each row's start, own
text and end are the places where eCFR's own blocks are found in the section
body by their text (rules 1-3). The section row is kept unchanged beside its
paragraphs, so nothing is split and nothing that cites the section moves.

## Rules

1. **Evidence.** `scripts/fetch_ecfr_paragraph_ids.py` reads the renderer page
   as markup. Only real `id` attributes of `div` elements in the section's own
   block count; comments and `data-id` do not. Attribute values are decoded
   once. A paragraph id must be exactly (a full match) `p-`, this section's
   number, and one or more labels of letters and digits only
   (`p-273.11(c)(1)(ii)`), on a `div` that is not self-closing. The `id`
   attributes of every element inside the section are checked, void and
   self-closing elements included, and so are those of the section's own
   block. Any other `p-` id in the section (a label such as `(a/b)`, an
   entity, a trailing newline, another section's number, a `p-` id on a
   `br`, a `p-` id on or inside a skipped element such as an editorial note
   or a citation) and any element with two `id` attributes, the section's
   block included, is recorded as an id error. An id error is part of the digested
   evidence and refuses every paragraph of the section. Each piece
   of text belongs to the innermost paragraph block that holds it, so closing
   tags decide ownership. The page's section heading, source citation and
   editorial notes are not section text. The evidence keeps, per section, the
   ids in document order, each block's parent block, the blocks that hold a
   flush paragraph, any id errors, and the text as *runs*: maximal stretches
   with one owner (an id, or the section itself). Per run it keeps the length
   and a 128-bit SHA-256 digest of the normalized text (NFKC per character,
   white space and `|` removed), a second digest with `|` kept when the page
   prints a `|`, and the run's table cells (each cell's range of normalized
   characters, with its table and row). Separately, it records every `table`
   element in the section's text with its owner, position, rows and cells,
   whatever text they hold (empty tables, empty cells and cells holding only
   `|` included), so any change of table structure changes the evidence
   digest. It also records `structure_sha256`, a digest of the section
   element's markup skeleton (every element in document order with its depth,
   tag name and `id` values, opened and closed; no text, no other
   attributes). So a change of publisher markup with no text change also
   changes the evidence and stops a rerun for a section with rows, by design.
   No source text is stored.
2. **Alignment.** The section body, up to its first section note, is
   normalized the same way. Each top-level paragraph's runs are checked in
   order at their place: right after the verified block before it, or else at
   the one place where its first run's digest matches (more than one place
   refuses it). A top-level paragraph is admitted only if every run in it
   matches, the text right after it is verified as the start of the next block
   or the end of the section text, no id in it is printed twice, and every
   block nests as its id says. Otherwise the whole top-level paragraph gets no
   rows, and the outcome says why (`text_differs_from_publisher_block`,
   `text_after_paragraph_not_verified`, `start_not_found_in_body`,
   `start_found_more_than_once`, `ecfr_publishes_an_id_twice`,
   `block_nesting_differs_from_id`, `paragraph_printed_in_separate_places`,
   `block_has_no_text`, `boundary_does_not_map_to_one_place_in_body`,
   `renderer_page_has_an_invalid_paragraph_id`, `paragraph_holds_a_table`).
   A top-level paragraph whose block holds any `table` element is refused,
   whatever the table holds: the stored body's `|` cell separators are not
   checked against the cells (fail closed). "Policy knobs" below has the two
   exceptions: a table that a key names, and an id printed twice.
   Every character the comparison leaves out, other than white space, must
   belong to exactly one own span, or the top-level paragraph is refused. A
   `|` is any character whose NFKC form holds one (U+FF5C, for example). A
   block boundary that falls inside one original character (a ligature such
   as `ﬁ`, which normalizes to two characters), or that has a `|` next to it,
   refuses the top-level paragraph. Inside a run, a `|` in the body must be
   one the page prints (checked with the second digest); any other `|`
   refuses the top-level paragraph.
3. **Rows.** An admitted block's row body runs from its first run to the last
   run of its subtree. `metadata.own_char_spans` lists the block's own runs.
   Closing text after a subparagraph is a later own span of the parent, as
   eCFR prints it, so it is in the parent's row and not in the subparagraph's.
   `metadata.own_char_end` is the end of the first own span, given only when
   the block's text starts with its own run (eCFR prints `(ii)(A)` as one
   block, for example, so `(ii)` has no own lead-in).
4. **Section notes.** Text from the first block that starts with `Editorial
   Note:`, `Effective Date Note:` or `For Federal Register citations affecting
   §` to the end of the body belongs to the section. Alignment stops before
   it, so no row holds it.
5. **Flush text** follows eCFR's blocks, because the runs do. A row whose
   block holds an unlabeled flush paragraph sets
   `metadata.contains_flush_paragraph`. Tables: see rule 2.
6. **No change to existing structure.** A section that already has any row
   below it keeps exactly that structure. A new path never names an existing
   row, and every successor row keeps its predecessor's id and body. In a
   scope whose ids are made from its version (a key marked `version_ids`),
   every id moves with the version instead.
7. **Existing paragraph rows are bound to their inputs.** A row below a
   section is one of these rows when it carries any key only they carry
   (`paragraph_unit_rules`, `paragraph_evidence`, `own_char_end`,
   `own_char_spans`, `contains_flush_paragraph`, or a `corpus:span_of`
   identifier). Such a row must name a known `paragraph_unit_rules`
   (`ecfr-paragraph-units/1.0.0`); otherwise materialisation, `generate_anchors`, `generate_anchors_for_provision`, `generate_asserted_descendant_anchors`, the Supabase projection and the query client's row reader fail instead of
   treating it as an ordinary row. The query client's reader checks the
   projected `corpus:span_of` and `corpus:paragraph_unit_rules` identifiers
   the same way: if either key is present, both must be non-empty strings and
   the rule version must be known. Before any section is examined, every such row in the scope
   must lie below the eCFR section its `assertion_frontier` names (and its
   `corpus:span_of`, when present, must name the same section); a row
   anywhere else fails the run. `parent_body_sha256`, `char_start` and
   `confidence` do not mark these rows, because the July recovery scope's 380
   inferred rows carry them too. Each row records the
   section body digest (`parent_body_sha256`) and the digest of the section's
   evidence without its retrieval date (`paragraph_evidence.content_sha256`).
   A later run fails if the section body changed, if no evidence is supplied
   for a section that has such rows, if the supplied evidence differs from
   what the rows were made from, or if any row differs in any field (path, id,
   parent path and id, level, ordinal, labels, body, span metadata) from the
   row that evidence gives now. Only the evidence retrieval date may differ.
8. **Formulas that eCFR prints as images** (2026-12-27). The renderer page
   has no text for them, so no run can confirm one. A section body may hold a
   reviewed transcription in the one form that the eCFR adapter writes, a
   block of its own: `Formula (<image>, verified official image): <text>`.
   The section must name each image in `metadata.formula_images`, with its
   SHA-256. The alignment leaves the blocks of these images out and then puts
   them back: a formula belongs to the own span of the text that it follows.
   All other text must match as before. A block whose image the section doesn't
   name is text that the page lacks, so its paragraph gets no rows. Each
   paragraph row names the images of the formulas in its body in the same
   field, so a reader can tell the transcription from the publisher's words.
   The eCFR adapter writes the blocks but not the field: whoever builds the
   scope adds it after a check of the images
   (`scripts/repro/ecfr_273_10_formula_text.py` does). No row made before has
   such a block, so the rule version stays `1.0.0`.

Bodies overlap by design: a row holds its subparagraphs, and the section row
holds everything. A reader that needs the lead-in of `(d)` to read
`(d)(6)(iii)` takes it from the `(d)` row's own spans. Offsets are character
offsets into the section body (Python string indices), not byte offsets.

`content-check` reports one `navigation_body` finding in the snap-273
successor: `7/273/2/j/4/iii/D`, whose body is the heading-only paragraph
"(D) Residency.". It is a real paragraph. The repository records such
findings in `manifests/release-content-baseline.json` when a scope is
locked (`content-check <scope> --update-baseline`), so the entry belongs to
the signing step; a baseline entry for an unlocked scope would fail the
baseline check. In the successor built on the re-rendered section text
(below) that row's source is eCFR XML, not the renderer page, and the scan
reports no finding.

In 7 CFR part 273 thirteen top-level paragraphs are refused on the scopes
as locked: 273.2(i) and 273.21(j) (the stored body lacks a flush paragraph
that eCFR prints; those bodies were extracted before the adapter rendered
`FP`), 273.4(a) and (c) (the stored body prints footnote text between the
paragraphs), 273.8(e) (eCFR prints `(e)(2)(iv)` twice), and 273.8(h) and
273.18(b), (c), (d), (e), (f), (g) and (k) (they hold tables; the stored
273.8 body also lacks the table, which an extractor before 2026-06-15
dropped).

Section bodies now place footnotes as eCFR prints them (a reference is
`[1]`, the footnote text follows the last body block and stands before an
editorial note that ends the body; see `_place_footnotes` in
`src/axiom_corpus/corpus/ecfr.py`), and
`scripts/repro/ecfr_273_section_text_successors.py` writes successors of the
two part 273 scopes that re-render only 273.2, 273.4, 273.8 and 273.21 from
eCFR XML of the same date. On those successors (keys `snap-273-text` and
`recovery-text` of `scripts/repro/ecfr_paragraph_successors.py`) only
273.8(e) and the eight table paragraphs are refused. A section whose body
changes cannot keep paragraph rows made from its old body (rule 7), so the
paragraph rows of these sections are built on the re-rendered successors,
not added to the scopes built before.

Downstream effect. A RuleSpec module that pins a section's body hash goes
stale when its repository's corpus pin moves to a release that selects the
new body. At rulespec-us `main` (2026-12-03), one module does:
`us/regulations/7-cfr/273/4.yaml` (with its encoding manifest) pins the old
273.4 body, `846140bd…601b3`; the new body is `d2f3e592…378aa`. That module
cannot be carried over the changed body, and it has no replacement yet.

So the snap-273 scope has a second section-text successor (key
`snap-273-2-8`, version suffix `r2026-12-14-ecfr-273-2-8-text`) that
re-renders only 273.2 and 273.8 and keeps the stored 273.4 body, and a
paragraph successor built on it (key `snap-273-2-8-text`) that adds no row
below 273.4. That successor keeps 273.4 and the rows around it as the
module's attestation saw them: a source attestation carries to a successor
file only when no row is added, dropped or changed at, above or below the
section it cites. (On the stored body only 273.4(b) would be confirmed
anyway, as (a) and (c) print footnote text between paragraphs.) It adds
1,302 rows, against 1,374; every other row equals the `snap-273-text`
successor's row.

A release that uses it selects the
`…-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs` scope instead
of the `snap-273-text` successors, and selects no other scope of the
`us/regulation` pair that holds 273.4: not the `snap-273-2-8` section-text
scope and not the self-contained scope it is built on. Two selected holders
of the 273.4 citation make the downstream carry refuse it as ambiguous.

When the module is re-encoded as a replacement (the planned path for the
federal SNAP core), a release can select the `snap-273-text` successor
again, and 273.4(a) and (c) then have paragraph rows to encode against. No
module pins the body hash of 273.2, 273.8 or 273.21. Modules that cite them
without a hash (for example `us/regulations/7-cfr/273/2/j.yaml` and
`us/regulations/7-cfr/273/8.yaml`) do not go stale; the text they cite is
unchanged, as only 273.2(i), the table in 273.8(h) and 273.21(j) gain text.

26 CFR 1.1411-3 (undistributed net investment income of estates and trusts)
is the first section with these rows outside 7 CFR. Its key,
`title-26-part-1`, starts from the 26 CFR part 1 scope that the rulespec-us
pin line selects. Paragraphs (a), (b), (e) and (f) and the paragraphs below
them have rows; (c) and (d) hold tables and are refused. eCFR gives the
examples in (e)(5) no blocks of their own, so they stay in the (e)(5) row.

## Identity changes

A paragraph row's id derives from its path (and, in some scopes, the version). If eCFR changes its paragraph ids,
or an amendment re-designates paragraphs, a path can stop naming the same
text, and that change needs a path-mapping event
([`provision-identity.md`](./provision-identity.md) §4). Rule 7 makes a run
stop in that case. No code here writes path-mapping events; that stays
deferred.

## Policy knobs

`ParagraphPolicy(min_section_chars=0, max_depth=None)`. The defaults take
every size and depth. A row is cheap and the encoder picks its targets, so a
size floor would only make the set of citable paragraphs depend on an
arbitrary number.

Two exceptions admit paragraphs that rule 2 refuses. Only a key of
`scripts/repro/ecfr_paragraph_successors.py` has them (`page_exception`), for one
recorded page and one result (`provisions_sha256`):

- `evidence_sha256` is the hash of the section's stored evidence, and
  `provisions_sha256` that of the finished rows' file. Another page or another
  result stops the build before it writes anything: "look at the page and at the
  table again, then renew the two hashes". A key with only one of
  `page_exception` and `provisions_sha256` stops before the first fetch.
- The build reads the recorded page from its file and hashes what it reads. No
  public function of `axiom_corpus.corpus.ecfr_paragraphs` takes an exception, so
  each of them refuses these paragraphs, on this page too. The run report prints
  the exception that ran.
- `table` names one table: the id of the paragraph that holds it, its rows and
  its columns. Every other table refuses its paragraph. The stored body has to
  write the table's cells in one plain form: ` | ` between two cells of a row,
  one line feed between two rows, an empty line before and after the table.
- `merge_repeated_ids`: an id below a top-level paragraph that eCFR prints
  twice names no single text. It gets no row, and neither do the paragraphs
  below it. Their text belongs to the own spans of the nearest paragraph
  above. The run report names the repeated id in the section's `detail`. A
  top-level id printed twice stays refused.

The evidence doesn't record `rowspan` or `colspan`, so a merged cell may change
neither hash. A person or a reader reads the grid on eCFR's page when a key is
made or a hash is renewed.

`--report` has to name a new file. It can't lie in the corpus's `provisions`,
`inventory`, `coverage` or `sources`, or among its locks, and what exists above it
has to be a folder. Any other path is refused before the first fetch.

A key can also name a file of start days (`start_days`), such as
`sources/start-days/title-7-part-273.json`. Each entry has a row's path, its start
day, what gives that day, and the SHA-256 of the row's text. The build writes the
day as `effective_date` and what gives it as `effective_basis` into the metadata of
the row and of its inventory item. It stops at a path without a row, at a row that
the scope below has already, and at another text. No other row changes.

In that file 27 rows have the first day of their present words: the day on which
the rule that last changed them came into force. For the other twelve that day isn't
known. They have January 1, 1997, the day of the earliest annual edition that was
checked. It shows the same words, which may be older, and `effective_basis` begins
with "At least since". Where a row prints a date itself, its `effective_basis` says
that this is another day.

eCFR prints no start days, so the check of rows that a scope already holds doesn't
know them. A later build starts from the scope below, as this one does, and not from
the finished scope.

Both exceptions serve 7 CFR 273.8 (key `snap-273-8-e-h`). There eCFR prints the id
`(e)(2)(iv)` twice, for "Any other retirement plan or arrangement" and "Any
other retirement account", and (h)(4) holds a table of six rows and two columns.
The key builds on the same section-text scope as `snap-273-2-8-text` and adds 65
rows, for (e), (h) and the paragraphs below them. Every row of the
`snap-273-2-8-text` successor keeps its path, id, text and spans.

`ordinal` counts the paragraph rows of a section from 0, so rows that stand
after new ones move: in 273.8 the 18 rows of (f) and (g) by 56, for (e), and the
three rows of (i) by 65, for (e) and (h). A release selects this successor in
place of the other one.

## Row shape

Rows follow the recovery scope's paragraph rows: ids of the same form as the
section's id (path-only, `uuid5("axiom:" + path)`, or made from the path and
the scope version, as `scripts/consolidate_release_scopes.py` writes them),
`kind: paragraph`, the last id label as
`citation_label`, the parent paragraph or section as `parent_citation_path`,
the section's source fields, and under `metadata` the section's metadata
(without any of the keys below, which are always derived here) plus
`assertion_frontier` (the section), `char_start`, `char_end`,
`own_char_spans`, `own_char_end` (when defined), `contains_flush_paragraph`
(when true), `confidence` (`machine_asserted`: the span is a boundary the
publisher prints), `paragraph_unit_rules` (`ecfr-paragraph-units/1.0.0`),
`parent_body_sha256` and `paragraph_evidence` (renderer URL, retrieval date
and evidence digest). They carry `legal_identifier` (`7 CFR 273.11(c)`) when
the section path has the CFR form, and `identifiers["ecfr:paragraph"]` when
the section row has identifiers.

## Consumers

- `generate_anchors` and the default `generate-anchors` command do not parse a
  paragraph row as if it were a section; `generate_anchors_for_provision`
  refuses one. `generate_asserted_descendant_anchors(section, rows)` anchors
  the rows from their recorded spans, as `machine_asserted`.
- `corpus.provisions` has no metadata column, so the Supabase projection adds
  the span facts to a paragraph row's `identifiers` (`corpus:span_of`,
  `corpus:char_start`, `corpus:char_end`, `corpus:own_char_spans`,
  `corpus:own_char_end`, `corpus:confidence`, the rules version and the
  evidence fields).
- The query client's `get_section_with_children` and `get_section_deep` leave
  paragraph rows out by default, so a caller gets the rows it got before
  such rows existed; `include_spans=True` returns them. A deep request now
  pages past the server's 1,000-row cap. With `include_spans=True`,
  `Section.full_text` and `get_section_deep` skip a paragraph row whose
  section, or a paragraph row of the same section that contains it, is shown
  with its body anywhere in the result, so no text is repeated.
- `search` leaves paragraph rows out by default before `limit` applies: it
  reads further pages until it has `limit` other rows or the matches end.
  So a `limit` above the server's 1,000-row cap can now return more than
  1,000 rows; that is intended.
  `include_spans=True` makes the same request as before. The other query
  methods either take these rules (`get_by_citation` calls
  `get_section_with_children`) or return one exact row (`get_section`) or
  counts (`get_stats`, whose counts include paragraph rows once a release
  serves them).
- Exact-path lookup of a paragraph that has no row returns nothing. There is
  no automatic fallback to the section; a caller asks for the section row
  itself.

## Commands

```bash
# 1. Record eCFR's paragraph blocks (no credentials; digests only, no text).
#    Sections already in the file are kept with their own retrieval date.
uv run python scripts/fetch_ecfr_paragraph_ids.py \
  --provisions data/corpus/provisions/us/regulation/<version>.jsonl \
  --prefix us/regulation/7/273/ \
  --output sources/ecfr-paragraph-ids/title-7-part-273.json
#    Add --refresh to fetch every section again and record what changed,
#    or --check to compare without writing (exit 1 if a section changed or
#    is missing from the file). A section in several inputs is read once.

# 2. Build a successor scope (reads the fetched predecessor; writes data/corpus).
uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273 \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json --report <report.json>

# Part 273 with re-rendered 273.2, 273.4, 273.8 and 273.21: first the
# section-text successors (the snap-273 one adds eCFR's XML of part 273 as of
# 2026-04-29, fetched from the versioner API), sign and lock them, then build
# the paragraph rows on them.
uv run python -m scripts.repro.ecfr_273_section_text_successors --key snap-273 \
  --xml <title-7-part-273 XML as of 2026-04-29>
uv run python -m scripts.repro.ecfr_273_section_text_successors --key recovery
uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273-text \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json
uv run python -m scripts.repro.ecfr_paragraph_successors --key recovery-text \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json

# The same, with 273.4 kept as stored (see "Downstream effect"): build the
# snap-273-2-8 section-text successor, sign and lock it, then build its
# paragraph rows.
uv run python -m scripts.repro.ecfr_273_section_text_successors --key snap-273-2-8 \
  --xml <title-7-part-273 XML as of 2026-04-29>
uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273-2-8-text \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json

# The same, with rows for 273.8(e) and (h).
uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273-8-e-h \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json

# 26 CFR 1.1411-3, on the 26 CFR part 1 scope of the rulespec-us pin line.
uv run python -m scripts.repro.ecfr_paragraph_successors --key title-26-part-1 \
  --evidence sources/ecfr-paragraph-ids/title-26-part-1.json
```

The builder neither signs, locks nor uploads. Signing, `corpus push`, the
release selector, publication and the rulespec-us pin follow the normal ingest
path.
