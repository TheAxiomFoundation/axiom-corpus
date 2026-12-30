# SNAP eligibility and deductions in 7 U.S.C. 2014 and 2015: the units below five paragraphs as rows

Scope: `us/statute/2026-12-27-usc-7-snap-subparagraphs`, 35 rows below `us/statute/7`:

| Paragraph | Rows |
| --- | --- |
| 2014(e)(6), excess shelter expense deduction | (A) to (E), (C)(i) to (iv), and (C)(iv)(I) to (IV) |
| 2014(k)(4), third-party energy assistance payments | (A), (B) |
| 2015(o)(4), waiver of the work requirement | (A) to (C), and (A)(i) and (ii) |
| 2015(o)(6), exemptions | (A) to (J) |
| 2015(o)(7), exemption for noncontiguous States | (A) to (E) |

Script: `python -m scripts.repro.us_usc_7_snap_subparagraphs`

## Why

`2026-07-22-rulespec-title-7-consolidated` stores no row below a paragraph. The encoder then cuts a unit out
of the paragraph's text at run time. Of the 35 units here, it refuses nine: (e)(6)(C)(ii), (k)(4)(B), (o)(6)(G)
and the six deepest units. Encoders before axiom-encode #3399 (December 27, 2026) also cut two too long:
(e)(6)(C)(i) came with the text of (ii), and (k)(4)(A) with the text of (B). A row of its own ends both: the
encoder takes the row before it cuts.

The six deepest rows have another reason. Below their clause and subparagraph, Public Law 119-21 changed only
(e)(6)(C)(iv)(I) and (o)(4)(A)(ii). A record of a start day counts for the stored row that a request is read
from. Without rows here, a request for (iv)(II) or (A)(i) would be read from the row above it and get the day
of a change that didn't touch it, as soon as the corpus holds a record for the change.

## Source

The scope copies the file that the consolidated scope stores for chapter 51: the House's title 7 at release
point 119-100. Nothing was downloaded. The reader's text of the five paragraphs equals the released rows.

The rows hold the law's text only. Two footnotes of the House's editors, in (o)(6)(F) and (o)(6)(G), are in
`metadata.footnotes`. The released paragraph rows still have them in the text.

The reader puts a space beside some cross-references and before a ".—" in the headings of (k)(4), as in the
released rows. A row whose parent stands in the other scope is a root of this one, and
`metadata.detached_parent_citation_path` names the parent. The clauses and
subclauses have their parent here. The scope repeats no citation, so a
release takes both.

## Later law

Read on 2026-12-27 at uscode.house.gov, in the browser, without a download:

- The site says that its text is current through Public Law 119-162, except for Public Law 119-155.
- The letters and digits of each of the texts on its pages of the two sections are the same as in the rows.
  The one difference is the number of the footnote in (o)(6)(G), which the row keeps beside the text.
- The House's classification tables cover the laws through Public Law 119-164. In the second session of the
  119th Congress they list no change of a section from 7 U.S.C. 2011 to 2039. In the first session they list
  only Public Law 119-21, which the stored file has.
- The tables don't cover the Farm, Food, and National Security Act of 2026 (H.R. 11270), signed on December
  23, 2026. Its enrolled text at govinfo.gov changes other sections of the chapter, and neither 2014 nor 2015.

## Dates

`expression_date` and `source_as_of` are June 26, 2026, as in the consolidated scope. No row has an
`effective_date`. The notes of the two sections print days for older amendments, each of a part of a unit, and
none for the amendments of 2025.

- **This scope doesn't say when the changes of Public Law 119-21 began.** They are in (e)(6)(C)(iv)(I), (e)(6)(E),
  (k)(4)(A) and (B), (o)(4)(A)(ii) and (C), and (o)(7). The act prints no effective date for them. Rows of the
  act with a start day are separate work. They make the encoder offer the act as context for every title 7
  provision of the consolidated scope, and so 23 landed rules whose text didn't change would have to be made again.
- Until then, nothing in the corpus stops a rule on one of these units from starting on June 26, 2026, the day through
  which the file is current (release point 119-100). That is later than the change: (e)(6)(E), (k)(4)(A) and (B),
  (o)(4)(A), its (ii), (o)(4)(C), and (o)(7)(A), (B), (C) and (E). **Hold these units by name.** For (k)(4)(B) and (o)(4)(A)(ii) this is new, because
  the encoder couldn't read them before. The others could take that day already.
- (e)(6)(A), (C)(i) to (iii), (C)(iv)(II) and (III), (o)(4)(A)(i) and (B), and (o)(6)(B), (G) and (I) can start a rule
  on that day too. An earlier start needs a reviewed record.
- (e)(6)(B), (e)(6)(C) and its (iv) and (iv)(I), (e)(6)(D), (o)(7)(D) and the rest of (o)(6) print years or days in
  the text, and the encoder reads a date in (C)(iv)(IV) too, so June 26, 2026 is barred for them. The encoder
  accepts a day that the text prints, also where it is no start: December 31, 2028 in (o)(7)(D) is the last day of
  an exemption. A rule on these units needs a reviewed record of its start.
