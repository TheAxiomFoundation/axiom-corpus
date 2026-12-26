# 2026-12-26: Colorado Amendment 87 of 2026, graduated income tax

Scope: `us-co/statute/2026-12-26-co-amendment-87`, 21 rows, 13 of them with text. Manifest:
`manifests/us-co-initiated-measure-amendment-87-2026.yaml`.

Source: final text of Initiative 2025-2026 #195, Colorado Secretary of State,
`https://www.sos.state.co.us/pubs/elections/Initiatives/titleBoard/filings/2025-2026/195Final.pdf` (246,911
bytes, 7 pages, sha256 `d08086dae40c7ba3ba70ae265a097976d42e7c0ab1235f0bf2940d10cdb36802`).

## It is law, not a ballot text

- **Number.** The Secretary of State's page of the 2026 ballot lists "Amendment 87" as "Initiative #195 -
  Graduated Income Tax" and links this file.
- **Vote.** The statewide abstract of votes, certified by the Secretary of State on November 27, 2026, says
  "Amendment 87 (PASSED)", Yes 1,372,882 (51.72 %), No 1,281,592 (48.28 %), on file page 47:
  `https://www.coloradosos.gov/pubs/elections/Results/2026/2026GeneralStateAbstractofResultsCast.pdf` (sha256
  `c06d706ca799776278401abaefd15d20512bd8fa2f869ed5c005538801bc4549`).
- **Majority.** The state's ballot information booklet, page 10, says "Passes with a majority vote". The 55
  percent rule for constitutional amendments does not count for a measure that only repeals constitutional text.
- **Current law.** The Legislative Council Staff's forecast of December 2026, page 9, is "based on current law"
  and counts the amendment from tax year 2027.

## Commencement

The new rates count "with respect to taxable years commencing on or after January 1, 2027". That day stands in
the text and is the `commencement_date` of the rows of the new rates. The measure has no effective date of its
own. Under article V, section 1(4)(a) of the constitution an approved measure takes effect from the Governor's
declaration of the vote, not later than thirty days after the vote has been canvassed. The declaration was not
found on a site that could be read, so no row names its day.

## The rows

| Document of the scope | Rows | Changes | Date |
| --- | --- | --- | --- |
| `.../amendment-87` | `section-1-1`, `section-1-2` | nothing: legislative declaration | none |
| `.../amendment-87-section-2` | `8-a` | constitution, article X, section 20(8)(a) | none |
| `.../amendment-87-section-3-flat-rate` | `1.7-c` | C.R.S. 39-22-104(1.7)(c) | none: from 2022, before 2027 |
| `.../amendment-87-section-3` | `1.8-a`, `1.8-b` | C.R.S. 39-22-104(1.8) | January 1, 2027 |
| `.../amendment-87-section-3-income-modifications` | `2` | C.R.S. 39-22-104(2) | none: the measure prints no day |
| `.../amendment-87-section-4-flat-rate` | `1-d-i-k` | C.R.S. 39-22-301(1)(d)(I)(K) | none: from 2022, before 2027 |
| `.../amendment-87-section-4` | `1-d-i-l` | C.R.S. 39-22-301(1)(d)(I)(L) | January 1, 2027 |
| `.../amendment-87-section-5` | `1`, `2`, `3-a`, `3-b` | C.R.S. 24-77-103.3, new | none: fiscal years from January 1, 2026 |

All documents stand below `us-co/statute/initiated-measures/2026/`, because the measure is not in a volume of the
session laws yet.

- **No date.** Where the table says "none", the `expression_date` is the day of the capture, which proves no
  start, and there is no `commencement_date`. The `expression_date_note` gives the years of the text.
- **The flat rate stands apart.** The measure adds "BUT BEFORE JANUARY 1, 2027" to the old rate of 4.40 percent.
  With the `commencement_date` of the new rates, the old rate would seem to begin on the day on which it ends.
- **So does subsection (2).** It says that federal taxable income is modified before a rate applies. The rule
  exists already for the rates of (1), (1.5) and (1.7), and the old rate names it. The measure adds the new rates
  of (1.8) to it and prints no day. With the `commencement_date` of the new rates, the whole rule would seem to
  begin in 2027. For the older rates the codified wording counts: subsection (2) in
  `us-co/statute/39/39-22-104`, which holds the whole section of the 2025 edition.
- **Section 5** counts for state fiscal years commencing on or after January 1, 2026, and compares with the rate
  that existed as of December 31, 2026.
- **No rows by page.** Reading by page can mark struck words, but it cannot leave out the running page number,
  which then stands in the middle of a sentence. So each section has rows of its own.
- **Struck words** are left out, so the rows read as the law does after the change. There are three: "at one
  rate, excluding refund tax credits or voter-approved tax credits," and "tax or" in the constitution, and "or"
  in 39-22-104(2). The `text_note` of the rows quotes them.
- **New words** are in capitals, as printed. The page does not underline them.
- **In no row's text:** the stamp of receipt, the title line, the enacting clause and the heading of section 1.
  The enacting clause is "Be it Enacted by the People of the State of Colorado:". It is in `enacting_clause` of
  the document `.../amendment-87`, word for word. The instruction of each other section is in `amends`, word for
  word, and the heading of the changed C.R.S. section in `printed_section_heading`.
- `amendment_targets` names the changed parts and not the whole section, because the measure says nothing about
  the other parts. Section 2 names none, because the constitution is stored by page.

## Comparison

Every printed word of the seven pages stands in a row or in one of the places named above, in order. All words of
the measure agree with the text in the ballot information booklet, pages 80 to 85, which writes its
deletions out in words. They are the same three.

Rebuild: `extract-official-documents` with the manifest above.
