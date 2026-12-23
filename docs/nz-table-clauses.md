# New Zealand clauses printed as table rows

Schedule 4 of the Social Security Act 2018 sets the benefit rates. In most of its parts
the Parliamentary Counsel Office (PCO) prints the numbered clauses as the rows of one
table, inside one provision without a number. The XML names no clause there, so the
extractor gives the whole table one row, such as
`nz/statute/act/public/2018/0032/schedule/4/part/7/clause/lms118453`. The Act itself and
the publisher's amendment notes cite the clauses: "Schedule 4 Part 7 clause 7".

`extract-nz-legislation --table-clauses LMS118453` also gives each clause of that table a
row: `…/schedule/4/part/7/clause/1` to `…/clause/8`. Repeat the option for each provision.
The library call is `extract_nz_legislation(table_clauses=[...])`. Nothing is guessed: a
table that no one names stays one row, and other New Zealand scopes don't change.

## What a clause row holds

- **Path and parent:** `clause/<number>` below the schedule part, in lower case. The parent
  is the part, as for a clause that isn't in a table.
- **Body:** the clause's own table rows, in the form that the whole table has: cells joined
  by ` | `, one line for each row. The clause number isn't in the body.
- **Heading:** the italic line directly above the clause, if there is one. The publisher's
  notes call it the clause's heading.
- **`metadata.table_citation_path`:** the path of the row that holds the whole table. No
  other row has this key.
- **Notes:** the publisher's notes that name the clause (docs/nz-history-notes.md). The
  table's row keeps them too. A note that names several clauses stays on that row only.
- **Link:** the publisher has no anchor for the clause, so `source_url` and
  `metadata.source_element_id` are those of the table's provision.

The row of the whole table stays as it was. **A clause row is a second view of the same
law, so don't count or search both.** Definitions and conditions in other clauses of the
part apply to a clause as they do in the printed Act.

## Which tables qualify

The extraction stops, and names the provision, unless all of this holds:

1. The provision has no number of its own, holds one table, and has no text outside it.
2. The first column holds clause numbers only. A cell belongs to the column that it names
   or to the next free one, and a cell that runs over several rows fills its column in the
   rows below. So "(b)" at the start of a continued row isn't read as a clause number.
3. The numbers start at 1 and go up by one. An inserted clause adds letters to the number
   before it, as 6A does after 6.
4. Every other row belongs to the clause above it. The one exception is a row directly
   above a number whose only text is one cell in italics: that is the next clause's heading.
5. No other provision of the part has the same clause number.
