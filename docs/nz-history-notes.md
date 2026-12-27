# New Zealand history notes

The Parliamentary Counsel Office (PCO) prints a note under a provision for each
amendment to it: "Section 81B: inserted (with effect on 30 August 2022), on 31 March
2023, by section 156 of the … Act 2023 (2023 No 5)." The stored body leaves these
notes out. The other dates on a row (`version_date`, `assent_date`, `source_as_of`
and `expression_date`) belong to the whole document or to the capture, so none of
them says from when a provision's wording applies.

New Zealand legislation rows therefore carry the notes as metadata. The body is
unchanged. `src/axiom_corpus/converters/nz_pco.py` reads a note, and
`src/axiom_corpus/corpus/nz_legislation.py` decides which row holds it.

## Format

This is `nz/statute/act/public/1985/0141/section/81b`, without its other metadata:

```json
{"document_first_valid_date": "2007-09-18",
 "publisher_history_notes": [
   {"text": "Section 81B: inserted (with effect on 30 August 2022), on 31 March 2023, by section 156 of the Taxation (Annual Rates for 2022–23, Platform Economy, and Remedial Matters) Act 2023 (2023 No 5).",
    "spans": [[0, 11, "amended-provision"], [13, 21, "amending-operation"],
              [58, 71, "amendment-date"], [76, 87, "amending-provision"],
              [95, 179, "amending-leg"]],
    "amendment_date": "2023-03-31"}]}
```

| Key | Meaning |
| --- | --- |
| `publisher_history_notes` | The row's own notes, in the publisher's order, which isn't by date. `[]` means that the XML was read and prints none here. |
| `text` | The whole printed note, each run of blanks as one space. |
| `spans` | What the publisher marks in the note: `[start, end, kind]`, half-open, in Unicode code points into this `text`, sorted. |
| `amendment_date` | The marked date as YYYY-MM-DD. The key is absent where no marked date reads as one day. |
| `publisher_history_notes_left_out` | On the document row only: how many notes of its XML no row holds, by reason. `{}` means none. |
| `document_first_valid_date` | The root's `date.first.valid`, on every row of the document: where the publisher's versions of the whole document begin. `""` where the root has none. |

A row with neither `publisher_history_notes` nor `document_first_valid_date` was
extracted before this change, or by another extractor. New Zealand guidance and
district plan rows are examples.

`kind` is the element's tag:

| Kind | What it marks | Notes that have it |
| --- | --- | ---: |
| `amended-provision` | The provision that changed. The mark often stops before a defined term or a paragraph, so read the text up to the colon. | 28,696 |
| `amending-operation` | The change, such as `amended`, `inserted`, `replaced` or `repealed`. | 28,633 |
| `amending-instruction` | The change, in a few older notes. | 50 |
| `amendment-date` | The date of the amendment. | 28,681 |
| `amending-provision` | The provision that made the change. | 28,298 |
| `amending-leg` | The Act or instrument that made the change. | 28,672 |

An element with no text gives no span. The counts are over the 28,702 notes in the
rows of the six scopes in `docs/ingest-runs/2026-12-23-nz-history-notes.md`, as are
the counts below.

## Which row holds a note

- **A provision's row** holds every note inside the provision, those of its
  subsections and paragraphs included.
- **A schedule, part, subpart, head or definition with a row of its own** holds the
  notes it prints outside any row below it. A row without a body holds its notes too.
- **A part of a schedule** also holds the notes that one of its subparts or heads prints
  but that name a clause of the part, such as `Schedule 4 Part 6 clause 1`, and no
  subpart or head. The publisher can print the notes of a whole part once, after its last
  subpart, so read the part's row for each of its subparts. The six scopes have one such
  part: Schedule 4 Part 6 of the Social Security Act 2018, with 24 notes.
- **The document row** holds the rest: notes on the cover, the title and the long
  title, and on parts and subparts of the body, which have no rows.

A note never stands on two rows, with one exception: a clause that is printed as table
rows can have a row of its own, which repeats the notes that name it
(docs/nz-table-clauses.md). The document row counts the notes that no row holds:

| Reason | Meaning |
| --- | --- |
| `not_current_law` | The note is in an element that the publisher marks as repealed, revoked, expired or not in force. The corpus has no row for it. |
| `provision_without_row` | The note is in a provision without a row. All 17 are in the end matter, which reprints provisions of amending Acts. |
| `no_text` | The note prints no text. |

## Dates

`amendment_date` is read only from an element marked `amendment-date` whose whole text
is a day, a month in full and a year, such as `1 April 2023`, and only if every such
date in the note is the same day. Otherwise the key is absent and the text stays:

- `the close of 15 May 2023` isn't the day itself, so it isn't read as one.
- A remark inside the mark (`1 April 2008 (effective for …)`) stops the reading.
- Some notes print no amendment date, or print it without that mark.

This affects 37 notes. The run note lists them by row.

## What a reader may conclude

- **The amendment date isn't always the date from which the wording applies.** About
  11,600 notes (40%) add a remark such as `(with effect on 1 April 2008)`, `(applying
  for the 2010–11 and later income years)` or `(and see section 6(2) for application)`.
  It stands after the operation, after the date or after the amending provision, and
  it can point to an earlier or a later time. No key holds it: read the `text`.
- **A note speaks only for what it names.** `Section 3(2): replaced` says nothing about
  section 3(1).
- **An empty list isn't proof that the wording is as old as the Act.** Where a whole
  schedule or schedule part is inserted or replaced, the publisher prints the note
  there and doesn't always repeat it on the clauses, parts and definitions inside: 323
  rows with a body have an empty list below such a note. So follow
  `parent_citation_path` up to the document row. In the body the publisher repeats the
  note on each section, with one exception in the saved XML: section FP 15 of the Income
  Tax Act 2007, whose Subpart FP note is on the document row.
- **An empty list doesn't give a start date.** A provision without amendments began when
  its Act commenced, and commencement is in the Act's own text.
- **`document_first_valid_date` isn't commencement.** Twelve Acts of 1955 to 2006 all state
  2007-09-18, and two Acts state a date before their assent.
- The notes are what the publisher prints. Nothing here checks them against the amending
  Acts.

## Reproducing older scopes

`extract_nz_legislation(history_notes=False)` gives the bytes of a scope extracted
before this change, and `nz_amendment_markers` follows the scope it starts from. The
`corpus.provisions` table has no metadata column, so the keys are in the released
provision files and not in Supabase.
