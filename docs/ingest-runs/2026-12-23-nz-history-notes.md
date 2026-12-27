# New Zealand legislation with the publisher's history notes

This run adds the amendment notes that the publisher prints under each provision to the
stored rows of six New Zealand legislation scopes. `docs/nz-history-notes.md` says what
the keys mean and which row holds a note. It made no publisher request: every row is read
again from the XML that its scope already retains.

Each new scope succeeds the `-r2026-12-22-publisher-spans` scope of the same capture. Its
version is the capture's version followed by `-r2026-12-23-history-notes`.

| Capture | Rows | Rows with a body | Rows with notes | Notes in the XML | Notes on rows | Notes left out |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `nz/statute/2026-06-16-rulespec-nz-pco` | 9,519 | 9,273 | 5,658 | 29,137 | 27,514 | 1,623 |
| `nz/regulation/2026-06-16-rulespec-nz-pco` | 652 | 568 | 276 | 955 | 938 | 17 |
| `nz/statute/2026-07-19-rulespec-nz-pco` | 463 | 442 | 90 | 215 | 207 | 8 |
| `nz/regulation/2026-07-19-rulespec-nz-pco` | 44 | 39 | 18 | 45 | 43 | 2 |
| `nz/statute/2026-07-25-rulespec-nz-pco` | 51 | 49 | 0 | 0 | 0 | 0 |
| `nz/statute/2026-10-23-rulespec-nz-pco` | 26 | 21 | 0 | 0 | 0 | 0 |
| All | 10,755 | 10,392 | 6,042 | 30,352 | 28,702 | 1,650 |

Every row holds `metadata.publisher_history_notes`, which can be an empty list, and
`metadata.document_first_valid_date`. The XML of the last two captures prints no history
notes.

The notes stand on these rows:

| Kind of row | Notes |
| --- | ---: |
| Section | 25,022 |
| Regulation | 769 |
| Schedule clause | 1,276 |
| Schedule | 534 |
| Part or subpart of a schedule | 362 |
| Document | 739 |

## Notes left out

Each document row counts them in `metadata.publisher_history_notes_left_out`.

| Reason | Notes |
| --- | ---: |
| `not_current_law`: in an element marked repealed, revoked or expired | 1,628 |
| `provision_without_row`: in the end matter, which reprints provisions of amending Acts | 17 |
| `no_text`: the note prints no text | 5 |

## Notes without an amendment date

28,665 notes have `amendment_date`. These 37 keep only their text. All are in
`nz/statute/act/public`:

| Row | Notes | Why |
| --- | ---: | --- |
| `1994/0166/section/3` | 1 | a remark stands inside the marked date |
| `2001/0049/section/6` | 1 | the date is marked as an amended provision |
| `2001/0084/section/5`, `15` and `43` | 3 | a remark stands inside the marked date |
| `2007/0097/section/dg-16` | 2 | only the date of effect is printed |
| `2007/0097/section/ej-20d` | 1 | only the date of effect is printed |
| `2007/0097/section/ex-21e` | 9 | only the date of effect is printed |
| `2007/0097/section/ex-58` | 2 | only the date of effect is printed |
| `2007/0097/section/ey-11` | 1 | the date isn't marked |
| `2007/0097/section/ez-32d` | 2 | only the date of effect is printed |
| `2007/0097/section/ra-10` | 1 | no date is printed |
| `2009/0051/section/78`, `86`, `378` and `380` | 12 | `the close of 15 May 2023` isn't one day |
| `2009/0051/section/100` and `104` | 2 | the note says `not yet in force` |

## What stays the same

`scripts/repro/nz_history_notes_successors.py` compares every file of a predecessor with
its lock, then runs today's extractor over the retained XML. It stops unless the extractor
gives the same rows in the same order, with every field equal but the new keys, publisher
spans included. It also stops unless the notes on rows and the notes left out add up to
the notes in the bytes of the XML.

A new row is the predecessor's own row with three changes: the new keys, `version`, and
the folder in `source_path`. Its citation path, id, parent id, body, heading, order, dates,
source address and publisher spans are the predecessor's. The inventories change in
`source_path`, and in `version` where they have it. The retained XML is copied byte for
byte.

## Release

`scripts/repro/nz_rulespec_2026_12_23_history_notes.py` prints the selector
`nz-rulespec-2026-12-23-history-notes`. It is `nz-rulespec-2026-12-22-publisher-spans` with
the six scopes replaced; the two guidance scopes and the district plan scope are unchanged.
It is a publish-only pin release for `rulespec-nz`: publish and mirror it, and never
activate it.

## Reproduction

```bash
uv run python -m scripts.repro.nz_history_notes_successors
uv run python -m scripts.repro.nz_rulespec_2026_12_23_history_notes \
  > manifests/releases/nz-rulespec-2026-12-23-history-notes.json
```

The first script fetches the locked predecessors. It refuses to write over an existing
scope, so remove the six new scopes from a scratch copy before running it again.
