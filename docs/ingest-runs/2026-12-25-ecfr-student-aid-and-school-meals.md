# 2026-12-25: 34 CFR part 668, 7 CFR parts 210 and 220

This run stores three whole parts of the Code of Federal Regulations: the Department of Education's
general provisions for student assistance (34 CFR part 668), and the Department of Agriculture's rules for the school lunch program (7 CFR part 210) and the school
breakfast program (part 220).

## Source

The eCFR's own service, as of December 22, 2026, downloaded on December 25, 2026 (UTC). On that day the
eCFR gave December 22 as the last day to which both titles were up to date, December 21 as the last
amendment of title 7 and December 8 as the last amendment of title 34. `expression_date` and
`source_as_of` are December 22, 2026.

| Scope (`us/regulation/`) | Rows | XML of the part |
| --- | ---: | ---: |
| `2026-12-25-ed-student-aid-title-34-part-668` | 230 | 1,124,944 bytes |
| `2026-12-25-usda-school-meals-title-7-part-210` | 43 | 347,468 bytes |
| `2026-12-25-usda-school-meals-title-7-part-220` | 26 | 135,520 bytes |

Each scope keeps the XML as it was served, the branch of the eCFR's list of sections that leads to the
part, and the pictures of its appendices and formulas. The whole list of title 7 has 12 MB, and nothing
in it says more about these parts. `scripts/repro/us_cfr_student_aid_and_school_meals.py` reads the
saved files again and needs no network.

## What the rows leave out

- **Reserved sections.** Six entries of part 668 are reserved and have no row.
- **Source histories, authority and source lines** of parts, subparts and sections.
- **Later amendments.** In eight places of part 668 the eCFR links to an amendment that isn't in the text
  yet: sections 668.2, 668.14 and 668.16 (91 FR 40280 to 40282, July 1, 2026), 668.43 (91 FR 40282, and
  91 FR 68733, October 30, 2026), 668.91 (91 FR 40282), and the whole of subpart Q (91 FR 40282) and
  subpart S (91 FR 40284). The rows give no sign of them.

## What to know when reading the rows

- **Pictures.** Appendices A, B and C to subpart L of part 668 are 19 pictures. The rows name the saved
  files and hold no words of them. Section 668.172 has one picture, which the row gives as an address.
- **Part 690.** The Federal Pell Grant rules come later. Two formulas of 690.63, in paragraphs (c)(3) and
  (d)(3), stand outside the eCFR's formula markup, and today's reader gives only the address of the picture.
- **Empty table cells.** The reader leaves out an empty cell, so later cells of that line move left:
  appendix C to subpart B of part 668, tables 3, 7 and 9 of 210.10, table 1
  of 210.30 and tables 2 and 5 of 220.8. Read those lines beside the XML.
- **Mixed numbers.** Table 1 of 210.10(c) has six of them, and table 8 of 210.10(p)(2) has one. The reader
  joins the whole number and the fraction: 2 1/2 (twice), 3 3/4 (twice), 1 1/4 and 1 1/2 (twice, once in
  table 8) stand there as `21⁄2` and so on.
