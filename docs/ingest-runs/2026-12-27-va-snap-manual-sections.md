# 2026-12-27: Virginia SNAP Full Manual cut by section

Scope `us-va/manual/2026-12-27-va-snap-manual-sections`, manifest
`manifests/us-va-snap-manual-sections-2026-12-27.yaml`. It succeeds
`2026-07-21-va-snap-manual`; that version is not changed.

## Why

The 2026-07-21 scope cut the VDSS SNAP Full Manual (Volume V, Transmittal 36,
effective 10/01/2025) into 677 page units. A page can end one section and
open the next, and records no Part, section or subsection label, so an
encoder that cites the manual has no section identifier.

## What changed

- New PDF segmentation `volume_part_sections` (documented in
  `docs/corpus-pipeline.md`). The running header names the Part and the page;
  a lettered section (`A.`) and a numbered subsection (`3.`) open with the
  label at the left margin and the title indented beside it. Each Part's
  printed contents page limits the labels where it lists them.
- `full-manual`: 677 page units become 746 units under the same document:

| `unit_kind` | Units | Paths (examples) |
|---|---|---|
| section | 445 (167 lettered, 278 numbered) | `part-vii/f`, `part-vii/f/3` |
| item (`a.`, `b.`, … of a section over 3,000 characters) | 109, in 18 sections | `part-iv/c/6/a` |
| container | 17 (a section with no text before its first subsection or item) | `part-ii/i` |
| contents (the Part row: its printed contents pages) | 26 | `part-vii` |
| appendix | 20 | `part-xx/appendix-ii` |
| table (one per page of Part XXIII.B) | 90 | `part-xxiii/b/table-page-1` |
| form (Part XXIV) | 36 | `part-xxiv/form-032-03-1100-40` |
| front_matter (pages before Part I) | 3 | `table-of-contents`, `definitions`, `abbreviations-acronyms` |

- Scope total: 747 provisions (the document row and 746 units).
- `unit_kind` is a fact about the manual, not a decision about encoding.
  Every unit, the 36 forms and the 90 table pages included, goes to the
  queue's unit classification like any unit: classification decides, with a
  class and a reason per unit.

## Titles that hold text, and sections that were not cut

Checked on 2026-12-27 on the printed lines of every section title (its left and right edge, and
the space under it), and on the numbers that each outline skips:

- 11 titles have the start of the text on their line (`4. Medical Expenses - Households that incur
  and verify medical expenses of more than $35 a`, next line `month are allowed …`): I.E.1 to
  I.E.4, XIII.B.1 to XIII.B.4 and XXI.B.1 to XXI.B.3. The first builds left that text in the
  heading, so the body lacked it. The title now ends at the dash, and the text is in the body and
  in `section_lead_in` of the items of XIII.B.4. The dash itself is not kept.
- 4 titles in capitals end inside a parenthesis and go on in the next line: V.D, V.F, XI.D and
  XIX.O. The end of the title stood at the start of the body; it is in the heading now.
- 5 numbered sections stood in the text of the unit before them: XI.E.3 and XI.E.4 (two kinds of
  unearned income, a title only), XI.F.14 (money in an individual development or HUD escrow
  account), XIX.G.1 and XIX.G.2. The rules for a title refuse them (too long, an end mark, or the
  next label at once), so the manifest lists their titles as `read_titles`. A section with a title
  only has the title as its body too.
- XVII.F.10 (refund of an overpaid claim) stood in XVII.F.9. The contents page prints this entry
  with its label and title in one text line, which the reader did not see, so it took 10 for a
  number that the contents page doesn't list. It reads such entries now.
- XXV.K.1 has no title, only a sentence, and stays in XXV.K, as XIX.G.4 and XIX.G.5 stay in XIX.G.3.
- A footer printed as `TRANSMITTAL 35#` (PDF page 212, in XII.D) and a header printed as
  `10/24 OLUME V` (PDF page 560, in form 032-03-0148-03) stood in the text and are left out now.
- The instruction pages 557, 612 and 629 print a page number of the next form's range. The
  manifest gives them to their forms by `form_pages`: the first two print the form's number, the
  third (its number is blank) prints the form's name.

No other printed word is lost or added by this, but the 11 dashes.

Text at the margin of a lettered section, under its last numbered subsection, stays in that
subsection. Read these with it in mind: XI.D.3 also holds the exclusion of combat-zone pay for all
of XI.D; XI.C.6 and XI.E.12 hold the verification lists for all earned and all unearned income;
XIX.G.3 holds four paragraphs on all of XIX.G.

## The items of long sections

A first cut of this scope (version `2026-12-21-…`, on this branch only, never in a release)
stopped at `1.`. With today's main merged in, the reader gave its 632 rows again, byte for
byte. `split_sections_over: 3000` then gives the items of 18 long sections a unit each. No
other row changes in its text, and a section and its items together have the same words in
the same order as before.

57 sections have more than 3,000 characters:

- 18 are cut at `a.`, `b.`, ….
- 22 have no lettered list.
- 1 has a list of examples, which would read like rules: II.G.4.
- 10 have a list that isn't one plain list, because the letters start again or a number or
  other text follows: V.F, VI.C, VII.E.2, VIII.B.4, IX.C, IX.D, XV.B, XVI.B, XX.L, XXV.H.
- 6 have a paragraph at the indent of the letters, which need not belong to the item before (in
  VII.F.1 it speaks of "items a-e"): II.G.2, VII.F.1, XIII.D.2, XXV.D.2, XXV.D.4, XXV.E.2.

An item often depends on the words before `a.`. They stay in the section, and
`metadata.section_lead_in` of the item repeats them. Read both. Examples: the
items' own text doesn't say that XIII.B.4 is for medical expenses of $235 or more a month, that X.A.5 is for elderly or disabled members, and that X.A.4
leaves out vendor payments.

An independent review read all pages of the cut sections: every item starts and ends where
the page shows it. It named these places for a reader:

- II.G.3.c ends with a paragraph on work registration that speaks of all categorically
  eligible households. The page prints it at the indent of item c.
- II.F.1.b points to "items 1-4 above", which stand in II.F.1.a, and X.A.5.b to the costs
  "listed above", which stand in X.A.5.a.
- X.A.5.a 4) breaks off in the PDF after "lump sum settlements for death", under
  "Allowable expenses include". Compare it with 7 CFR 273.9(d)(3) before use.
- 16 items and 5 of the shortened sections have fewer than 150 characters. Some items are
  whole rules (VIII.A.1.a: the ages that are exempt), so size alone is no reason to leave
  one out.

## Which edition

The PDF was fetched on 2026-07-21. On 2026-12-27 the State's manual page still links the same
file as the full manual, and Transmittal 36 is the newest one it lists. **The amounts are those
of fiscal year 2026**: don't encode amounts for October 1, 2026 or later from this scope. The
page also links one PDF per Part under names without a date. They were not compared; they can
be newer.

## Sources

No fetch. The manifest reads the retained bytes of the 2026-07-21 scope
(`local_path`); the sha256 (`9868c25c…`) equals the 2026-07-21 inventory.
The manifest has no browser impersonation setting.

## Checks on the manual

- Labels against the Part contents pages: every one of the 406 lettered and
  numbered entries that the 26 contents pages list is a unit. 56 units are
  subsections in Parts whose contents pages list letters only (Parts XI, XIX
  and XXV list no numbers for some sections).
- No path opens two units; no body holds a running header
  (`VOLUME V, PART`) or a `TRANSMITTAL #` footer.
- Part II.H.5: the contents page prints `Drug Addict/Alcohol Treatment
  Centers` and the body `Drug Addict/Alcoholic Treatment Centers (7 CFR …)`;
  the contents rule compares the first two words of a title, so it is a unit.
- Part VII.F.2: the contents page prints the label without its period; a
  contents entry counts with or without it.
- PDF page 112 (Part VI.B.2) and 6 other pages (238, 258, 682, 689, 693, 695): the text stream gives a table
  or a chart after the page footer. Such a block goes back before the first
  line that sits lower on the page. On PDF page 238 this puts the income
  limit charts, printed at the top of the page before label `2.`, in XIV.A.1.
- Part XXIV: each form's pages follow the printed page ranges of the Part's
  contents pages, else the form number printed on the page. All 36 listed
  forms have pages.
- Independent review (a fresh agent, PyMuPDF word diff against the PDF): 10
  sections that cross a page break and 30 random units (sections, forms,
  tables, appendices, contents). The 10 page-crossing sections were complete,
  in order, with only the running header and footer removed. Two defects were
  found and fixed above (VII.F.2 not cut; the table order on PDF page 112).
  Parts II, VII and XII matched their contents pages after the fix.
- Notes from the review, not changed: a contents unit's heading repeats its
  first line (`PART V EXPEDITED SERVICES`); `form-032-03-0051-43` takes its
  number from the contents page, while the form prints `-44`; table headings
  (`table page 68`) are counters, not printed text.

## Allotment tables (Part XXIII.B)

The 90 table pages give the allotment for each net-income band and household
size from 1 to 10. The first row equals the federal FY 2026 maximum
allotments for the 48 states and DC (298, 546, 785, 994, 1183, 1421, 1571,
1789, then +218), which rulespec-us encodes in
`us/policies/usda/snap/fy-2026-cola/maximum-allotments.yaml`. Every one of
the 7,465 cells equals the federal formula: maximum allotment minus 30% of
the top of the net-income band, rounded up, with the $24 minimum for
households of 1 and 2. The tables hold no Virginia-specific values.

## Size against the encode limits

Floor 150 characters, manual limit 3,000 characters per unit:

| Class | Sections | Items | Other units |
|---|---|---|---|
| unit (150 to 3,000) | 383 | 87 | 128 |
| too_small (under 150) | 22 | 16 | 2 (contents) |
| needs_split (over 3,000) | 40 (longest 12,453, XX.E) | 6 (longest 5,651, XIV.A.3.d) | 45 (27 forms, 16 appendices, 2 front matter) |

## Former page paths

`data/corpus/migrations/us-va/snap-full-manual-pages-to-sections-2026-12-27-va-snap-manual-sections.json`
maps each of the 677 page paths to the units that hold its text (1 to 9 per
page; containers are not listed), built by
`scripts/build_va_snap_page_section_migration.py` (`--check --no-excerpts`
verifies it). Its `cited_excerpts` map each excerpt that RuleSpec-US main
(9826a1167) cites from a page unit to the one unit that holds it:

| Page | Excerpts | Unit |
|---|---|---|
| page-354 (PDF 369) | 5 | `part-xx/appendix-ii` |
| page-369 (PDF 384) | 2 | `part-xx/appendix-vi` |

Those modules move to the unit paths in a separate RuleSpec-US pull request,
merged only after this scope is in a release.

## Queue hold list

`docs/ingest-runs/2026-12-27-va-snap-page-units-queue-hold.txt` lists the 677
page paths that the encoding queue should not take once a release selects
this scope (566 of them are in queue batch lists today).

## Not done here

- No R2 upload and no release selector change. The release that adds this
  scope keeps `2026-07-21-va-snap-manual` as the incumbent (the cited
  page-354 and page-369 rows stay byte-identical), and also updates the
  Virginia entries in `manifests/state-snap-manual-agent-queue.yaml` and
  `manifests/snap-completion-agent-queue.yaml`.
