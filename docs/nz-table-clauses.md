# New Zealand clauses printed as table rows

Schedule 4 of the Social Security Act 2018 sets the benefit rates. In most of its parts
the Parliamentary Counsel Office (PCO) prints the numbered clauses as the rows of one
table, inside one provision without a number. The XML names no clause there, so the
extractor gives the whole table one row, such as
`nz/statute/act/public/2018/0032/schedule/4/part/7/clause/lms118453`. The Act itself and
the publisher's amendment notes cite the clauses: "Schedule 4 Part 7 clause 7".

`extract-nz-legislation --label-lines own --table-clauses LMS118453` also gives each clause of that table a
row: `…/schedule/4/part/7/clause/1` to `…/clause/8`. Repeat the option for each provision.
The library call is `extract_nz_legislation(table_clauses=[...], own_lines=True)`.
Nothing is guessed: a table that no one names stays one row, and other New Zealand scopes don't change.

## What a clause row holds

- **Path and parent:** `clause/<number>` below the schedule part, in lower case. The parent
  is the part, as for a clause that isn't in a table.
- **Body:** the clause's own table rows, one line for each row, with cells joined by ` | `.
  The clause number isn't in the body. (The row of the whole table runs a row into the line
  above it where that line starts with "(", unless the scope was extracted with
  `--label-lines own`.)
- **Heading:** the italic line directly above the clause, if there is one. The publisher's
  notes call it the clause's heading.
- **`identifiers["corpus:table_row"]`:** the path of the row that holds the whole table.
  No other row has this key. It is an identifier because the database keeps no metadata.
- **Notes:** the publisher's notes that name the clause (docs/nz-history-notes.md). The
  table's row keeps them too. A note that names several clauses stays on that row only.
- **Link:** the publisher has no anchor for the clause, so `source_url` and
  `metadata.source_element_id` are those of the table's provision.

The row of the whole table stays as it was. **A clause row is a second view of the same
law, so don't count or search both.** `axiom sb … --deep` and `SupabaseQuery` leave the
clause rows out, as they leave out paragraph rows of the Code of Federal Regulations. A
caller gets them with `include_spans=True`, or one of them by its own path. Any other
reader of the corpus database gets both, and the identifier above tells them apart.
Definitions and conditions in other clauses of the part apply to a clause as they do in the
printed Act.

## Which tables qualify

The extraction stops, and names the provision, unless all of this holds:

1. The provision stands directly in a numbered part of a schedule, because the publisher's
   notes name a clause by the number of its part. It has no number and no heading of its
   own. A part that has only a heading doesn't count.
2. It holds one table with one set of columns, and prints no text outside the rows of that
   table. The publisher's hidden description of a table's size isn't printed text.
3. Each cell of the first column that has text starts with a clause number: the cell holds
   the number alone, or the number is the label at the start of the cell's text. (In Part 2
   of Schedule 4 one cell holds the whole clause, with such a label.) A cell belongs to the
   column that it names or to the next free one, two cells never share a column, and a cell
   that runs over several rows fills its column in the rows below. So "(b)" at the start of
   a continued row isn't read as a clause number.
4. The numbers start at 1 and go up by one. The clauses inserted after 6 are 6A, 6B and so
   on. Every clause prints some text.
5. Every other row belongs to the clause above it. The one exception is a row directly
   above a number whose only text is one cell in italics: that is the next clause's heading.
6. No other provision of the part has the same clause number.
