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
5. **A mark that may state a quantity needs proof.** PCO marks a few amounts and
   dates with these elements, and a reader that trusts such a mark would skip a
   legal value without a trace. So a mark whose text holds a digit, any other
   numeric character (`½`, `Ⅷ`), a number word or a sign (`$`, `£`, `€`, `¢`, `%`)
   must read, as a whole, as a label or a reference in one of the forms below. If
   it doesn't, the row is refused. A mark with none of these passes, and so does
   every `heading`, because a heading never settles a number. A web address and
   `COVID-19` count as words.

| Reason | When | Example in the saved XML |
| --- | --- | --- |
| `positions_not_confirmed` | A check in rule 2 fails. | none |
| `label_is_not_an_enumerator` | A label fails rule 5. | the formula term `next 40 years` |
| `reference_is_not_a_citation` | A `citation`, `extref`, `intref` or `leg-title` fails rule 5. | `<citation>1 December 2020</citation>` |

## Forms that pass rule 5

The forms are the ones found in the saved XML, with three additions: `SL` numbers,
lists of labels joined by more than a dash, and rule numbers such as `7.43A`. A form
that isn't here refuses its row.

**An enumerator** is a number from 1 to 999 with at most four capital letters
after it (`65`, `2A`). Instead of letters it may have a decimal part of one or two
digits (`21.14`) or two of one digit (`2.1.7`). Neither it nor a decimal part starts
with a zero. So `1965`, `05`, `0.25`, `5c` and `5.30PM` aren't enumerators. In a
reference, one capital letter may also follow the decimal part, as in `rule 7.43A`. In
a label it may not, because `2.5L` may be a volume, so a label `7.43A` refuses its row.

**A label** is one enumerator or a list of them, after the word `Article` or
`Part` if there is one. Each enumerator may follow two capital letters (`EX 99B`),
stand in round brackets, follow an opening quotation mark or end in a full stop.
A list is joined by a comma, a comma with `and` or `or`, an en dash, `and`, `or`
or `to` (`(1), (2), or (3)`). The line or the table cell ends after the label or goes
on with a capital letter, so `3 children` fails. 29,109 labels pass this way, and
27,729 of them are plain numbers.

**A label stands where a label can.** It opens its line or its table cell, after an
opening quotation mark at most. It may also close one, if it follows a full stop, as
`101P` does where an amending act quotes a new section, or if it is a plain number
after a letter, a digit, a fraction sign such as `½` or a closing bracket (a
subheading, then `4`). So the `20L` of `a drum of 20L` isn't a label, and neither is
the `365` of `item a × 365`.

**A reference** is read piece by piece:

| Piece | Forms | Times seen |
| --- | --- | --- |
| Citation word, in any letter case | section, subsection | 48,308 |
| | part, subpart | 4,719 |
| | clause, subclause | 2,960 |
| | schedule | 2,890 |
| | regulation | 2,067 |
| | table 67, form 60, row 35, rule 8, item 4, article 3, column 2, principle 2 | 181 |
| | `s`, `ss`, `cl`, `cls`, `r`, `reg`, `regs`, in small letters | 115 |
| Enumerator | `65` 41,418, `2A` 10,950, `MB 13` 20,843, `EX 99B` 2,881, `O1` 5, with a decimal part 7 | 76,104 |
| | `(1)`, `(2A)` | 22,588 |
| Joiner | comma, and, or, nor, to, en dash | 13,099 |
| Title with its kind and year | `… Act 2007`, `… Act (No 2) 2007`, `the 1964 Act`, `… Act 2009 Amendment Act 2010` | 7,865 |
| | the same with Regulations, Order, Rules or Notice | 337 |
| Year inside such a title | `Annual Rates for 2017–18`, `Budget 2019`, `Increase for 2018`, `2025/` | 113 |
| Series number | `2004 No 35`, `SR 1998/277`, `LI 2014/209`, `SL 2023/6`, `2020–go2811` | 30 |

Times seen covers every passing mark in the stored rows of the 36 files under
"Elements considered". A citation word is counted where an enumerator comes right
after it, and a joiner where it follows an enumerator or a closing bracket. The
other pieces are counted wherever they stand. A year in a title is 1900 to 2099, so
a marked title such as `English Laws Act 1858` refuses its row. The pieces of a
`citation` that holds an `intref` count twice. The citation words may be plural,
except article, column, form, item and principle.

- **An enumerator needs a citation word.** It passes only right after one, or
  after a joiner that follows an enumerator of the same list. It may have one or
  two capital letters before it. One in brackets has at most three letters and no
  decimal part, may follow another directly (`72(1)`), and may lack its closing
  bracket at the end of a mark. A list goes on after words in brackets (`sections
  CB 24 (Disposal of timber) and CB 25`).
- **A short citation word** (`s`, `cl`, `r` and the like) counts only where its
  letters can't end the word before it. The rendering puts a blank at every edge of an
  element, so `officer<insertwords>s</insertwords> 65` reads `officer s 65`, and U+FEFF
  counts as a blank. Such a word therefore counts at the start of a line, after an
  opening round bracket, or after a blank that follows one of these:
  - a comma, a semicolon, a colon or a cell bar
  - and, or, nor, to, of, in, by or under
  - a series number, or a title that ends in its year, as in `2016 No 36 s 32`

  So the `s` of `the partner’s 65 shares`, `the 90s` or `officer s 65` opens no list.
  Neither does the one of `see s 5`, since `sees` is a word.
- **After an enumerator** only a joiner, a bracket, `of`, `in`, `respectively`,
  `for the purposes of`, `.`, `:` or `;` may follow. `section 5 people` fails.
- **The line may open the list or the title.** In `sections 65, 72 and 80` a mark
  on `72` passes, because the line reads as a list up to it. This holds for 6,004
  marks, and 28 marks go on with a title in the same way (`Social Security Act`,
  then `2018` marked). `aged 65 or over` has no citation word, so `65` fails.
- **A number word or a unit from the lists below fails** anywhere in a reference
  that needs proof, in a title too.

**The line around a passing mark is read as well**, because a mark may cover part
of a value. It refuses the row when the marked number belongs to one of these:

- a number after `$`, `£`, `€` or `¢`, with the thousands and the two-digit cents
  that go on after it, even when blanks split them (`$1,` and a marked `500`)
- a number or a range before one of these signs, `%` or `½`
- a number that goes on past the mark (`1,000`, `1 000`, `1 .5`, `1/2`, `5:30`,
  `1/4/2020`, `1-4-2020`), or an ordinal (`1st`)
- a number or a range before a unit, with at most one word between them: per,
  percent, cent, dollar, pound, point, hundred, thousand, million, billion, trillion, times,
  second, minute, hour, day, week, fortnight, month, quarter, year, metre,
  kilometre, litre, kilolitre, gram, kilogram, hectare or tonne
- a month beside a number or after a range, in full or short, in any letter case
  (`may` in small letters only when a number follows)
- `age`, `ages` or `aged` before a number or a range, with only these words between
  them: of, at, about, from, between, over, under, above, below, no, not, more, less,
  than, least, most
- a number before `or` or `and` and one of more, less, fewer, over, older, younger,
  above, below

A range is two numbers joined by an en dash, a hyphen, `to`, `or` or `and`. Either
number may stand in round brackets. The second may have thousands, a decimal part, a
currency sign or a `½` (`1–3`, `1 to 2.5`, `1 to $1,000`). A year starts no range
before a sign, as in `the Example Act 1989 or 100% of the shares`.

Spaces, U+FEFF and other characters that print nothing don't hide these forms when
they stand between two parts of one, with two exceptions. After a comma or a point
they end the number, unless a currency sign stands before it: `1, 000` reads as a
list. Before a closing bracket they mean that the bracket belongs to the words around
the number, as in `(under section 45 ) each year`.

Number words are nil, zero to nineteen, the tens, hundred to trillion, dozen, half,
third, quarter, the ordinals, once and twice.

### What the rule costs

It refuses 64 of the 10,371 stored rows that have a body (0.6%): 50 for a reference
and 14 for a label. The rows hold these marks:

- **13 schedules that list bare section numbers**, most of them comparison tables,
  such as Schedule 52 of the Income Tax Act 2007 and Schedule 12 of the Social
  Security Act 2018. They hold 15,161 of the 15,244 refused marks.
- **19 amending instructions** with a bare number (`replace EX 43 with EX 43B`).
- **13 other rows** with a bare or unusual reference or label, such as `applying
  EX 21E`.
- **4 rows with a date, a period or a number word in a cited title**, one of them
  the definitions section of the Income Tax Act 2007.
- **12 rows whose label follows words on its line**, 11 of them with letters, such as
  `Definition of items in formula 3C`. These are real labels. The words before them
  can't be told from `a drum of 20L`.
- **3 rows with a marked value:** `1 April 2020`, `1 December 2020` and
  `next 40 years`.

## What a reader may conclude

- A number inside a `label`, `citation`, `extref`, `intref` or `leg-title` span
  is one that the publisher marked as a label or a reference and that also reads
  as one in the forms above.
- A number inside only a `heading` span may still be an amount ("Combined income
  not more than $569.40 for week").
- A number outside every span is not thereby an amount. PCO leaves some
  references unmarked, prints table row numbers as plain cells, and marks no
  amounts at all.
- A refused row says nothing about its numbers. Read its text as if it had no
  positions.
- Rule 5 reads the form of the text, so it can't tell these values from an
  enumerator:
  - a label that opens its line or its table cell and stands for a quantity, such as a
    formula term `40` or `1.5`, or `20L`, unless the line or the cell goes on in small
    letters. The rule doesn't read the next cell, so `28` passes beside a cell that says
    `days`
  - a label that closes its line or its table cell, is a plain number and stands for a
    quantity, unless the words before it have one of the forms above
  - a label with letters or a decimal part that closes its line or its table cell after a
    full stop and stands for a quantity. The full stop of an abbreviation counts too, so
    the `20L` of `a drum of approx. 20L` passes
  - a marked number that goes on with a list of references but counts something,
    such as the `100` in "under section 5 or 100 employees", unless the line
    around it has one of the forms above; the `1` in "under section 5 or 1, 2 or 3
    days" passes, because a range has only two numbers
  - a marked number after a citation word that stands for something else, such as a
    variable `r` in a formula, `part` in `is paid in part 65 people`, or the end of
    `counterpart` when markup splits it as `counter<b>part</b>`
  - a marked decimal with one capital letter after a citation word that isn't a rule
    number, such as the `2.5L` of `item 2.5L` (`5.30PM` still fails)

  None of these was found in the saved XML.
- Quantity words outside the list above, such as "double" or "a couple", don't
  refuse a mark.
- A row built from part of another row's body must not copy these keys. The
  offsets are only valid for the body they were stored with.

## Which rows

`extract_nz_legislation` writes the keys on every row that has a body:

| Row | How its body is built |
| --- | --- |
| Section, regulation or clause, schedule clauses included | The provision's `prov.body`. A provision without one has the body `""` and an empty list. |
| Clause that a table prints as rows (`docs/nz-table-clauses.md`) | The clause's own table rows, one line each, without the clause number. |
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
