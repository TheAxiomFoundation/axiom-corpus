# New Zealand publisher spans

The Parliamentary Counsel Office (PCO) XML says which numbers are structural
labels and which are references to other law: `<label>1</label>`,
`<intref>section 72</intref>`. The stored body keeps only the text, so a reader
sees `1` and `section 72` and has to guess (TheAxiomFoundation/axiom-corpus#822).

New Zealand rows therefore carry `metadata.publisher_spans`: where the
publisher's own labels, headings and references sit in that row's body. The body
itself is unchanged. `src/axiom_corpus/converters/nz_pco.py` places the marks
while it renders the text, and `src/axiom_corpus/corpus/nz_publisher_spans.py`
decides what a row may carry.

## Format

```json
{"body": "1\nThe rate is $1 under section 7 .",
 "metadata": {"publisher_spans": [[0, 1, "label"], [23, 32, "citation"], [23, 32, "intref"]]}}
```

- Each entry is `[start, end, kind]`, half-open. Offsets are Unicode code points
  into the row's stored `body` (Python string indices), not bytes or UTF-16 units.
- The list is sorted by start, then end, then kind.
- `kind` is the element's tag: `label`, `heading`, `citation`, `extref`, `intref`
  or `leg-title`.
- Spans of different kinds nest as the XML does: a `citation` usually holds an
  `intref`. Two spans never cross.

| Row metadata | Meaning |
| --- | --- |
| `publisher_spans` with entries | Checked: these are all of them. |
| `publisher_spans: []` | Checked: the body holds no such element. |
| `publisher_spans_refused: <reason>` | Not usable: read the row as unchecked. |
| neither key | Not checked, or a row with no body. |

## Rules

1. **Positions come from rendering.** Each join moves the marks with the text it
   places. No code searches the body for a label, because `1` can occur many
   times.
2. **All or nothing.** A row gets its whole list or none, because a partial list
   would read as "nothing else here is a label". Before the list is written, the
   stored body must equal the rendered text, each span's text must equal the
   text its element rendered to, and no two spans may cross.
3. **One span per kind.** An element inside another of its own kind (an amended
   citation often holds a new one) adds no entry, since the outer span covers it.
   So spans of one kind never overlap.
4. **An element with no text gives no entry**, such as `<label/>`, or one whose
   whole content is amendment history.
5. **A mark that contradicts itself refuses the row.** PCO sometimes marks an
   amount or a date with these elements. A reader that trusts such a mark would
   skip a legal value without a trace.

| Reason | When | Example in the saved XML |
| --- | --- | --- |
| `positions_not_confirmed` | A check in rule 2 fails. | none |
| `label_is_not_an_enumerator` | A label states an amount or a date, or holds a digit but doesn't read as a number or a list of numbers, after at most one capitalized word (`2A`, `Part 1`, `(4), (5)`). | the formula term `next 40 years` |
| `reference_states_an_amount_or_date` | A `citation`, `extref`, `intref` or `leg-title` states an amount or a date. | `<citation>1 December 2020</citation>` |

An amount or a date is recognized by its form: `$`, `£`, `€` or `%`; a fraction
character (`½`); a thousands comma (`1,000`); a number, in digits or words,
before a unit (per cent, cents, dollars, minutes, hours, days, weeks, fortnights,
months, quarters, years, times, hundred, thousand, million), with "working",
"consecutive", "continuous" or "calendar" between them if present; a month beside
a number, in full or short (`1 Jan`); or `1/4/2020`. The line around the mark
counts too, so `<extref>28</extref> working days` refuses the row.

## What a reader may conclude

- A number inside a `label`, `citation`, `extref`, `intref` or `leg-title` span
  is one the publisher marked as a label or a reference.
- A number inside only a `heading` span may still be an amount ("Combined income
  not more than $569.40 for week").
- A number outside every span is not thereby an amount. PCO leaves some
  references unmarked, prints table row numbers as plain cells, and marks no
  amounts at all.
- Rule 5 looks for amounts, periods and dates by their form. It can't see one
  that looks like an enumerator, such as a formula term `40`, `0.25` or `Age 65`
  marked as a label, a bare number in a section title that a citation quotes, or
  a marked number with another word before its unit (`28 sitting days`). The
  saved XML has no such label.
- A row built from part of another row's body must not copy these keys. The
  offsets are only valid for the body they were stored with.

## Which rows

`extract_nz_legislation` writes the keys on every row that has a body:

| Row | How its body is built |
| --- | --- |
| Section, regulation or clause, schedule clauses included | The provision's `prov.body`. A provision without one has the body `""` and an empty list. |
| Schedule, part, subpart and head | The paragraphs and tables the node holds directly, one after the other. An element around such a paragraph is marked whole. |
| Schedule definition outside any provision | The definition on one line. This body keeps struck-out words, as it did before. |

The document row, and a schedule or part that only contains other rows, has no
body and gets neither key. `label`, `heading` and `citation_label` on the row are
separate fields with no positions. New Zealand guidance and district plan rows
come from other extractors and get neither key.

Scopes extracted before this change have neither key.
`extract_nz_legislation(publisher_spans=False)` reproduces their bytes, and
`nz_amendment_markers` follows the scope it starts from. The `corpus.provisions`
table has no metadata column, so the keys are in the released provision files and
not in Supabase.

## Elements considered

Counts are over the 36 saved XML files of versions `2026-06-16-rulespec-nz-pco`,
`2026-07-19-rulespec-nz-pco` and `2026-07-25-rulespec-nz-pco`: the elements the
stored bodies are rendered from, and how many hold a digit in their own text (one
more file is a byte-identical copy).
The XML has no element for an amount and no namespaced element.

| Element | Count | With a digit | Decision |
| --- | --- | --- | --- |
| `label` | 84,326 | 29,126 | Kind. |
| `citation` | 47,373 | 17,641 | Kind. |
| `intref` | 26,370 | 25,536 | Kind: a link into the same document. |
| `extref` | 11,423 | 11,198 | Kind: a link to another document. |
| `leg-title` | 2,055 | 2,049 | Kind: the title of an Act or instrument, with its year. |
| `heading` | 166 | 29 | Kind, but it can state an amount. |
| `subprov.crosshead`, `label-para.crosshead`, `crosshead`, `ird-crosshead`, `subheading` | 10,894 | 721 | Left out. They act as headings, which never settle a number. |
| `def-term` | 8,875 | 155 | Left out. A term can state a quantity (`6-month employment test`). |
| `insertwords`, `amend.in`, `quote.in` | 15,075 | 4,814 | Left out. They mark amended or quoted text, amounts included. |
| `entry` | 26,933 | 2,278 | Left out. A table cell can hold a row number or an amount. |
| `text`, `eqn-line`, `variable`, `emphasis`, `subscript`, `superscript` | | | Left out: running text, formulas and typography. |

`cf`, which cites the old law a section comes from, sits beside a provision's
body and never inside a stored one. Amendment history (`history-note` and its
children) holds references too, but no body renders it.

`label` also has a `denominator` attribute (`no` where the publisher prints no
brackets). It doesn't separate formula terms from numbers, since plain numbered
labels carry `no` as well, so rule 5 reads the label's text instead.
