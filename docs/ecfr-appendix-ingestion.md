# Opt-in eCFR appendix ingestion

The eCFR inventory and extraction commands include parts, subparts, and sections
by default. Add `--include-appendices` to both commands when a new ingestion run
should also contain supported part, subchapter and subpart appendices:

```bash
axiom-corpus-ingest inventory-ecfr --base /tmp/ecfr-604 \
  --version 2026-08-30 --as-of 2026-08-27 \
  --only-title 45 --only-part 604 --include-appendices
axiom-corpus-ingest extract-ecfr --base /tmp/ecfr-604 \
  --version 2026-08-30 --as-of 2026-08-27 \
  --only-title 45 --only-part 604 --include-appendices
```

Use a separate run/version when changing the intended scope of an existing
artifact. These commands write local artifacts; publication is a separate step.
The Python functions `build_ecfr_inventory`,
`build_ecfr_inventory_from_structures`, `iter_ecfr_title_provisions`, and
`extract_ecfr` expose the same keyword, `include_appendices=False` by default.

Traversal preserves source order without converting a provision twice.

## What a run leaves out

A named-section run takes only those sections and their ancestors. A whole
part skips appendices by default. To take supported appendices, extract the
whole part under a new version with `--include-appendices`, omitting
`--section` and `--source-xml`.

Both commands report the count and first 20 omitted live appendices in JSON
and warn on stderr with up to five names. The list covers parts with an
inventory row, including unsupported identifiers and appendices inside
reserved subparts. Unparented appendices count only on runs without part,
section or limit filters.

The extraction coverage file records the full `appendices_left_out` list and
the distinct `section_selectors` in request order. Empty lists mean none.
`complete` still measures rows against this run’s inventory. A complete
section run can leave out much of the part.

- Online runs compare against the structure. An appendix found only in XML
  can still be skipped silently. Saved-file runs read the selected part’s XML.
- `coverage --write` recomputes coverage and drops both lists. So do scripts that
  compute coverage for a new scope, such as `scripts/compose_scope_versions.py`.
- Older scopes lack both keys. Missing keys give no information about omissions.

## Part appendices

A part appendix names its part. The adapter makes the part row its parent, at
level 1, wherever the appendix sits in the part: directly, in a subject group, or
inside a subpart.

| eCFR identifier | Citation path |
| --- | --- |
| `Appendix A to Part 604` | `us/regulation/45/604/appendix-a` |
| `Appendix 12 to Part 604` | `us/regulation/45/604/appendix-12` |
| `Appendix II to Part 200` | `us/regulation/2/200/appendix-ii` |
| `Appendix to Part 720` (unnumbered) | `us/regulation/5/720/appendix` |
| `Appendixes to Part 50` (a collective note) | `us/regulation/10/50/appendixes` |
| `Appendix to Part 60-20` (a hyphenated title 41 part) | `us/regulation/41/60-20/appendix` |

Designators follow the subpart-appendix grammar below: a number, a single letter,
or an uppercase roman numeral, which the path lowercases. The legal identifier reads
`2 CFR part 200, appendix II` (`5 CFR part 720, appendix` and
`..., appendixes` for the unnumbered and collective forms). A hyphenated part
(title 41) takes every form: `Appendix A to Part 60-300` maps to
`us/regulation/41/60-300/appendix-a`, and the legal identifier of `Appendix to
Part 60-20` reads `41 CFR part 60-20, appendix`. The eCFR of 2026-10-08 has no
live collective part appendix; the adapter accepts the form so that part and
subpart appendices share one grammar.

Part appendices sort after the part's sections and subparts, by the subpart rule
below with the part as the container. When the part's lettered designators all
read as roman numerals and one has more than one character, the adapter treats
them as numerals and sorts them by value (2 CFR 200's Appendices I–XII sort
1–12). Otherwise a letter sorts by `ord` and a number by its value. An unnumbered or collective appendix sorts at
1,000,000: before every letter, numeral and number above 0, and tied with an
`Appendix 0`, which the citation path then orders. A part appendix counts toward
its part's classification when it sits in the part it names, reserved or not. A
multi-character designator
among letters (`II` beside `A`) fails validation.

A number, or a letter among letters, keeps the path, ordinal, legal identifier,
identifiers and metadata it had before the adapter read roman and unnumbered part
appendices: its metadata carries `appendix` (the lowercased designator) and
`appendix_identifier`, and no `appendix_numbering`. A roman-numbered,
unnumbered or collective part appendix also carries `appendix_numbering` (`roman`,
or null), from which a structure-only placeholder takes its ordinal. By design, a
live single letter (`I`, `V`, `X`, `L`, `C`, `D`, `M`) reads as a numeral in a part
whose other lettered appendices read as roman numerals, including a reserved
multi-character one. No eCFR part had that shape on 2026-10-08.

The adapter matches part appendix identifiers as ASCII only, as it does subpart
appendix identifiers. Case-insensitive Unicode matching would read look-alikes by
case folding: the Kelvin sign as `appendix-k`, a dotless `ı` as `appendix-ı`, which
the citation-path grammar rejects. Such identifiers, and a no-break space between
words, fail validation. No eCFR appendix identifier of 2026-10-08 contains a
non-ASCII character other than `§`, and none of those parse as part appendices.

The eCFR title structures of 2026-10-08 list 1,588 nonreserved part appendices with
a number or single letter, 82 roman-numbered ones in 28 parts and 60 unnumbered
ones, and the adapter parses all three forms. With `--include-appendices`, 80 of the
parts that hold roman or unnumbered appendices pass inventory validation. The other
8 fail on another node in the part: `Figure 1 to Part 1213`, `Table 1 to Part 150`, `Policy Statement to Part 145`,
`Figures to Part 38`, `Appendix I(F) to Part 13`, or a nonreserved
`Appendix IV to Part 261 [Reserved for Radioactive Waste Test Methods]`. These
counts leave out hyphenated title 41 parts, whose appendices the adapter also
parses.

## Subchapter appendices

The eCFR places 41 CFR chapter 101's `Appendix to Subchapter D` in that
subchapter's last part, part 101-21, at reader path
`.../subchapter-D/part-101-21/appendix-Appendix%20to%20Subchapter%20D`. The
2026-10-12 eCFR differential, which read the 2026-10-08 eCFR, found no other live
appendix to a subchapter in all 49 titles, and it found three reserved ones in
title 41. The adapter reads an appendix to a subchapter only inside the subchapter
it names, and one that names another subchapter fails validation. The adapter makes
the part that holds the appendix its parent, at level 1. The path segment names the
subchapter, so the appendix never takes a part appendix's path:

| eCFR identifier | Citation path | Legal identifier |
| --- | --- | --- |
| `Appendix to Subchapter D` (in part 101-21) | `us/regulation/41/101-21/appendix-to-subchapter-d` | `41 CFR chapter 101, subchapter D, appendix` |

It sorts with unnumbered appendices (ordinal 1,000,000). Its metadata carries
`appendix_subchapter`, `appendix_identifier`, `appendix: null` and
`appendix_numbering: null`, and the adapter adds `ecfr:subchapter` to its
identifiers. The adapter reads only the unnumbered form, so
`Appendix A to Subchapter D` fails validation. An appendix directly under a
subchapter, outside any part, fails too. No live appendix took either shape on
2026-10-08.

## Subpart appendices

Supported subpart appendix identifiers name the subpart and the part. Their parent
is the subpart row, at level 2:

| eCFR identifier | Citation path |
| --- | --- |
| `Appendix II to Subpart C of Part 404` | `us/regulation/20/404/subpart-C/appendix-ii` |
| `Appendix 1 to Subpart P of Part 404` | `us/regulation/20/404/subpart-P/appendix-1` |
| `Appendix A to Subpart C of Part 910` | `us/regulation/2/910/subpart-C/appendix-a` |
| `Appendix to Subpart B of Part 404` (unnumbered) | `us/regulation/20/404/subpart-B/appendix` |
| `Appendixes to Subpart C of Part 404` (the note before a subpart's appendices) | `us/regulation/20/404/subpart-C/appendixes` |

A designator is a number, a single letter, or an uppercase roman numeral, and the
path segment lowercases it (`Appendix a ...` and `Appendix A ...` are the same
appendix, and classify the same way). The legal identifier reads
`20 CFR part 404, subpart C, appendix II` (`..., appendix` and `..., appendixes` for
the unnumbered and collective forms). Metadata carries `subpart`, `appendix` (the
lowercased designator, or null), `appendix_identifier` and `appendix_numbering`.

Appendices sort after their subpart's sections (ordinal 1,000,000 plus the
designator's value). Whether `I` and `V` are numerals or letters depends on the
other appendices of the same subpart: when every non-numeric designator is a roman
numeral and one has more than one character (`I`, `II`, ... `VII`), they are
numerals and sort by value; otherwise single letters keep the part-appendix ordinal
(`ord` of the letter). A multi-character designator among letters (`CC` beside
`A`) has no unambiguous order and fails validation. Only appendices that sit in the
subpart they name count toward its classification, so a misplaced appendix, selected
or not, never changes how its named siblings sort; reserved appendices do count.
`extract-ecfr` classifies designators from the retained structure, so a
structure-only placeholder and the XML record it stands in for get the same
ordinal; extraction skips an appendix that only the XML has because it falls
outside the inventory. The adapter classifies part appendices the same way, with the
part as the container. A caller of `iter_ecfr_title_provisions` can pass
`appendix_numbering` from a structure dated differently from the XML. If the XML
holds a designated part or subpart appendix that the structure lacks, and no
allowlist leaves that appendix out, the iterator fails closed with `designator order
is ambiguous`. `extract-ecfr` takes the allowlist and the numbering from the same
structure, so it skips an XML-only appendix instead.

A subpart appendix must sit inside the subpart and part it names. One that does
not (for example `Appendix A to Subpart F of Part 2520`, which the eCFR places
outside any subpart) fails validation, as a part appendix that names another part
does.

Opted-in inventory construction rejects unsupported nonreserved identifiers,
including hyphenated, alphanumeric or lowercase multi-character designators
(`Appendix D-1 to Part 208`, `Appendix M1 to Part 226`, `Appendix A-1 to Subpart I
of Part 550`, `Appendix C1 to Subpart B of Part 430`, `Appendix ii to Part 604`), a
collective note with a designator (`Appendixes A to Part 604`), identifiers that cite the title (`Appendix B to Subpart A of 10 CFR Part
51`, `Appendix to 19 CFR Part 0`), and nodes other than appendices to a part,
subpart or subchapter (`Figure 1 to Part 1213`, `Appendix A to Chapter I`). A parsed part that
contradicts the enclosing part also fails validation. These errors do not imply full appendix coverage.
Both commands reject `--section` together with `--include-appendices`.
The Python functions accept both and exclude appendices before validation. The lower-level
iterator likewise applies an explicit citation allowlist before converting an
appendix; selected unsupported identifiers still fail closed.
Appendix validation errors (`EcfrAppendixError`, a `ValueError`) from either CLI
command print a diagnostic to stderr and exit with status 2 before writing run
artifacts and preserve an existing run. That holds for contradictions only the XML
shows, too, in multi-title runs as well: before writing anything, `extract-ecfr`
reads or fetches every pending title's XML (staging fetched XML outside the corpus
base, so the command fetches it once) and converts its selected appendices in
memory; it writes sources, images, structures, inventory, provisions and coverage
only after every title passes. If the command cannot fetch a title's XML there, it reports a
title error and skips that title, so no unchecked XML reaches the run. Other
parsing or I/O failures can still occur after source capture and surface as title
errors.

For included appendices, extraction archives official PNG bytes for source
images, retains image references in the body, and keeps HD1–HD3 heading text.
Image-only forms therefore retain a nonempty body pointing to the captured
source. Existing SHA-256-bound formula transcription checks still apply. Image
references are source evidence, not OCR text or an executable formula.

Appendix and section bodies keep table captions as a block before the table's
rows (`Table No. 1—Residual Functional Capacity: ...` in appendix 2 to subpart P
of part 404, `Table 1—For Employees` in 20 CFR 404.1592). The shared renderer wraps
each caption in `[Table caption: …]`. The anchor scanner masks the complete
marked line with equal-length spaces before finding paragraph heads, so caption
labels never create paragraph anchors and offsets still refer to the original
body. Plain body text gives the scanner no way to distinguish a caption's
paragraph-like label from a paragraph head. A prefix alone cannot exclude labels after dashes or sentence
punctuation inside a caption. The marker preserves the source text of the caption.

An image caption, `TCAP` above an image or `BCAP` below one, becomes
`[Image caption: …]`, and the scanner masks it the same way. 29 CFR 2530.210
captions a diagram `(i) Comprehensive diagram. (No. 6)` right after paragraph
(h), where an unmarked `(i)` would read as paragraph (i). The image itself gets
an `[Official source image: …]` marker in appendices only.

The renderer reads a `<br/>` as a word break, so `means<br/>less` becomes
`means less`. A break directly after a hyphen preserves the join and the hyphen:
`Occupa-<br/>tion` becomes `Occupa-tion`, and `1954-<br/>Apr.` becomes `1954-Apr.`.
Adjacent block children (`P`, `FP`, any `FP-*`, `PSPACE`, `HED`, `HD1`–`HD3`, `LI`,
`DIV` and every block element listed below) separate words, while inline markup
still joins (`FEV<sub>1</sub>` becomes `FEV1`).

Sections and appendices keep these blocks in document order.

- Paragraphs include `P`, `PSPACE`, `FP` and their indent and flush variants,
  such as `FP-2`, `FP1-2`, `FP2-3`, `P-3`, `P1`, `P-DASH`, `FRP` and `FRP0`.
- Headings include `HED`, `HED1` and `HD1`–`HD5`, plus `SECHD`, `PARTHD` and
  `DOCKETHD` in some appendices and forms.
- Codified notes include section and paragraph authority citations
  (`SECAUTH`, `PARAUTH`), OMB approval statements (`APPRO`) and the names that
  sign an extract (`NAME`).
- Leader-dot worksheets (`LDRWK`) put each entry on its own line and separate
  the label (`FL-2`) and figures (`LDRFIG`) with ` | `. In 26 CFR 1.661(c)-2
  one entry reads `Dividends | $10,000`.
- Two-column lists (`SCOL2`) put each item (`LI`) on its own line.
- Image captions use the markers above.

An unfamiliar element acts as a container. Its own text and inline markup
form a block wherever a child block interrupts them. A newly supported element
that contains a paragraph, table, formula or image also acts as a container.
A caption inside a formula (`MATH`) appears beside the formula's transcription
or marker, as in 49 CFR 178.705.
Restored headings and compound image captions mark lines that could start
paragraphs as `[Heading: …]` or `[Image caption: …]`. A section-level heading
between publisher paragraphs can verify the intervening text without becoming
part of either row.

A superscript followed by an empty footnote reference, `<SU>1</SU><FTREF/>`,
prints as `[1]` even in a list or a run of bare text. Ordinary superscripts
stay plain. A leading superscript in a footnote's first paragraph gets brackets
only when its number matches a reference. Footnotes (`FTNT`) follow the last
body block in source order, before trailing editorial notes (`EDNOTE`).
Footnotes inside flattened blocks stay in place. In
7 CFR 58.148 the approval statement keeps its `[1]` reference and the matching
footnote gets its own block.

The renderer leaves out the provision's heading (`HEAD`), its bracketed source
note (`CITA`) and a standalone `XREF`'s own text. A flattened paragraph can
still retain nested link text. An `XREF` is the eCFR's notice of a
pending amendment, correction or delay ("Link to an amendment published at 91 FR
15772, Mar. 30, 2026."): it is not codified text and changes whenever an
amendment is pending. Block elements inside an `XREF` still render. Authority
citations and approval statements are agency text codified with the section, so
they stay, as the editorial notes (`EDNOTE`, `EFFDNOT`) already did. These
rendering rules also apply to part appendices and preserve their path, parent,
level, ordinal and metadata.

Locked scopes retain the text of their original extraction. Older sections
can lack captions or join words across `<br/>`. The part 404 appendices from
#828 keep plain captions. Scopes missing blocks restored in #942 need
successor extractions to include them.

When an inventory lists a supported appendix absent from the retained XML,
the existing structure-only fallback preserves its source identity with
`body=None`, `structure_only=True`, and `body_status=not_in_ecfr_full_xml`.
Inventory coverage alone does not imply that every provision has extracted text.

The offline recovery scripts `scripts/recover_ingest.py` and
`scripts/recover_ingest_batch.py` support section-only eCFR recovery. They cannot
replay an appendix-enabled run's inventory scope and archived graphics. Both
refuse `include_appendices: true`, appendix citations (including descendants) in
`covers_citation_paths`, or replacement of a destination inventory containing
appendices. This preflight runs before artifact writes, including in dry runs;
the batch also checks before reusing a previous success report and aborts without
rewriting that report. XML containing excluded appendices remains valid for
ordinary section-only recovery. Preserve appendix artifacts and use an
appendix-aware inventory/extraction workflow for a separate run instead; these
recovery scripts do not certify an appendix replay as complete.

By default, sections capture only formula images, even in an appendix-enabled run.
Appendices also capture and mark non-math images. Standalone `MATH` elements
keep their transcription or marker even when a paragraph or cell inside
`MATH` holds the image. A formula inside a flattened paragraph,
heading or table cell still has no marker.

With `--mark-section-images`, non-formula pictures in sections leave address markers.
Markers for pictures inside paragraphs and tables follow the block, once per address.
Supplying `--graphic-transcriptions` as well lets the reader save a listed picture,
verify its SHA-256 and print `Picture (<ID>, verified official image): <text>` at
each occurrence, in brackets inside sentences and table cells. A picture beside a table's
cells follows the table, unless the table already prints its text. The reader accepts
eCFR `/graphics/<ID>.gif` paths, including HTTPS addresses on `www.ecfr.gov` and
`ecfr.gov`, and exact `https://img.federalregister.gov/<ID>/<ID>_original_size.png`
addresses. Other references keep a marker and trigger no section picture download.

With `--keep-empty-cells`, each table value stands in its column, in sections and
appendices. An empty field is a cell without text, a further column of the cell before it,
or a place that a cell of an earlier row covers. A cell that holds only a formula picture,
or another picture without a verified text, counts as a cell without text. A line ends with
the last cell of its own row. Entirely empty rows are still omitted. Both rendering switches
default to off.

A run with `--keep-empty-cells` records its rendering options and the SHA-256 of the
provision file in the coverage file, and reuses saved rows only if both fit. One of the
options is the number of the table layout, so rows of an older layout are read again. Every other
run writes the same coverage bytes as before, because signed scopes pin them. A run
without any of the three options reuses saved rows unless a row holds text that only an
option writes: a section's picture marker, a verified text or an empty cell. Section
selections, runs supplying transcriptions and runs that only mark pictures always reparse.

The retained 20 CFR 416 source remains a 622-entry inventory by default, and its
approved 14-record deeming slice reproduces the prior producer's bytes. The
[baseline manifest and replay instructions](validation/us-cfr-416-deeming-baseline.md)
distinguish that replay from the older published July provisions file.
