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

1. eCFR publishes paragraph identity. The renderer page for a section gives
   every paragraph it recognizes an id (`<div id="p-273.11(c)(1)">`), the same
   ids `tests/fixtures/provision_anchors/` already uses as ground truth for the
   anchors parser.
2. The corpus already carries inferred eCFR paragraph rows. The July recovery
   scope has 380 rows under 42 CFR 435.601-603 and 7 CFR 246.7 and 247.9,
   written by `scripts/recover_ingest_batch.py` for the paths a plan
   requested.

A row is made here only where the parse and eCFR's ids agree on the
paragraph's label and on the label of the next paragraph outside it. The check
compares labels in order, not character offsets, so it assumes the parser
found each label at the same place eCFR did (see the limits below). The
section row is kept unchanged beside its paragraphs, so nothing is split and
nothing that cites the section moves. The section row is also the fallback
for every paragraph that is not confirmed.

## Identity changes

A paragraph row's id derives from its path. If eCFR changes its paragraph ids,
or an amendment re-designates paragraphs, a path can stop naming the same
text, and that change needs a path-mapping event
([`provision-identity.md`](./provision-identity.md) §4). The successor builder
does not detect or write such events. It only adds rows, refuses to change any
predecessor row's id or body, and leaves a section that already has rows below
it as it is. Each row records `parent_body_sha256` and its evidence's renderer
URL and retrieval date, so a later successor can compare them.

## Rules

1. **Parse.** `generate_anchors_for_provision` (`provision-anchors/2.0.0`)
   reads the paragraph tree. Nothing about the parse changes.
2. **Confirm.** A parsed paragraph becomes a row only if eCFR publishes its id
   once, the next paragraph outside it is the same in the parse and in eCFR's
   id order and is not an id eCFR publishes twice, and its parent paragraph
   became a row. Otherwise the outcome
   records why (`not_published_by_ecfr`, `next_paragraph_differs_from_ecfr`,
   `ecfr_publishes_this_id_twice`, `ancestor_not_confirmed`).
3. **Section notes.** Text from the first block that starts with `Editorial
   Note:`, `Effective Date Note:` or `For Federal Register citations affecting
   §` to the end of the body belongs to the section. A row ends before it, and
   a label inside it is never a row.
4. **Own text and lead-in.** A row's body is the paragraph with all of its
   subparagraphs, the span the anchors layer and the encoder already use.
   `metadata.own_char_end` marks where the paragraph's own text (heading and
   lead-in) ends. It is left out when the parsed and published direct
   subparagraphs differ, because then the lead-in is not confirmed. A reader
   that needs the lead-in of `(d)` to read `(d)(6)(iii)` takes it from the
   `(d)` row. It is not copied into the child, so a section's text is stored
   once in its paragraphs and an edit to a lead-in changes one row.
5. **Flush text.** eCFR prints an unlabeled flush paragraph inside the block of
   the paragraph before it (7 CFR 273.2(i)(4)(i)(B), 273.21(j)(1)(vii)(B)(2)).
   The row follows eCFR and sets `metadata.contains_flush_paragraph`, because
   such text often governs the parent.
6. **Tables.** A table stays in the paragraph whose block holds it. Labels
   inside table cells (7 CFR 273.18) have no eCFR id, so they are not rows.
7. **No change to existing structure.** A section that already has any row
   below it keeps exactly that structure. A new path never names an existing
   row, and every successor row keeps its predecessor's id and body.

Limits. The text alone cannot show where unlabeled text after the last
paragraph of a level belongs. Such text (a footnote, an undesignated closing
block at section level) stays in the last paragraph's row, and the
confirmation rule cannot see it, because that paragraph has no next paragraph
in either order. In part 273 this affects footnote text in three 7 CFR 273.4
rows (`a/1`, `a/6/i/G`, `c/3/v`). Flush paragraphs are assigned to the last
paragraph id before them in the renderer page; for 7 CFR 273.2(i)(4)(i)(B) the
page nests the flush text inside (B)'s block, which was checked by hand.

Round trip: for every section of 7 CFR part 273, the section's preamble, each
parsed paragraph's own text and the section notes are the whole body, with
only white space between them; and each confirmed row whose subparagraphs are
all confirmed equals its own text plus its subparagraphs' rows
(`tests/test_ecfr_paragraphs.py`).

## Policy knobs

`ParagraphPolicy(min_section_chars=0, max_depth=None)`. The defaults take
every size and depth. A row is cheap and the encoder picks its targets, so a
size floor would only make the set of citable paragraphs depend on an
arbitrary number. eCFR publishes ids to the sixth level, and the confirmation
rule applies at every level.

## Row shape

Rows follow the recovery scope's paragraph rows: path-only ids
(`uuid5("axiom:" + path)`), `kind: paragraph`, the printed label as
`citation_label`, the parent paragraph or section as `parent_citation_path`,
the section's source fields, and under `metadata` the section's metadata plus
`assertion_frontier`, `char_start`, `char_end`, `own_char_end`, `confidence`
(`label_inferred`), `extractor_version`, `paragraph_unit_rules`
(`ecfr-paragraph-units/1.0.0`), `parent_body_sha256` and `paragraph_evidence`
(renderer URL and retrieval date). They also carry `legal_identifier`
(`7 CFR 273.11(c)`) and `identifiers["ecfr:paragraph"]`.

## Commands

```bash
# 1. Record eCFR's paragraph ids (no credentials; ids only, no text).
uv run python scripts/fetch_ecfr_paragraph_ids.py \
  --provisions data/corpus/provisions/us/regulation/<version>.jsonl \
  --prefix us/regulation/7/273/ \
  --output sources/ecfr-paragraph-ids/title-7-part-273.json

# 2. Build a successor scope (reads the fetched predecessor; writes data/corpus).
uv run python -m scripts.repro.ecfr_paragraph_successors --key snap-273 \
  --evidence sources/ecfr-paragraph-ids/title-7-part-273.json --report <report.json>
```

The builder neither signs, locks nor uploads. Signing, `corpus push`, the
release selector, publication and the rulespec-us pin follow the normal ingest
path.

If the paragraph rows are not published, the same module still gives the
anchors layer a confirmation step.
