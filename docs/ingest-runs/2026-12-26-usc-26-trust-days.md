# 2026-12-26: 26 U.S.C. 1, 67, 641, 651, 652, 661 and 662, with a first day for each part

The rules on the income tax of estates and trusts read these sections. The older rows stood in three scopes, went down to the clause at most, and
had no first day.

| Scope | Rows | What it holds |
| --- | ---: | --- |
| `us/statute/2026-12-26-usc-119-162-sections-1-67-641-651-652-661-662-title-26` | 327 | the seven sections, one row for each numbered part |
| `us/statute/2026-07-13-recovery-...-r2026-12-26-without-26-usc-1-24-25b-32-67-151-152` | 2,231 | the older scope without its 51 rows of section 1 and 31 rows of section 67 |
| `us/statute/2026-12-19-trust-income-tax-title-26-r2026-12-26-without-26-usc-641-642-651-661-662` | 60 | the older scope without its 47 rows of these sections; section 643 is left |
| `us/statute/2026-10-06-w6-federal-usc-closure-title-26-r2026-12-26-without-26-usc-652` | 1,405 | the older scope without its 4 rows of section 652 |

Nothing was downloaded. The text is the House's file of title 26 at release point 119-162, stored before in
`2026-12-23-usc-119-162-title-26`, read as for sections 24, 32 and 152.

## The first day of a part

`effective_date` is the first taxable year to which the part's present words apply. `effective_basis` has the House's note on the change and the
sentence that says from when it counts. The script stops when one of those sentences isn't printed in the House's file.

- **A row takes the latest day** among its own words and its parts. So a section or subsection can start later than most of its parts. A rule on the
  whole of it can't start earlier, and the row says so.
- **"Taxable years beginning after December 31"** of a year gives January 1 of the next.
- **"Taxable years ending after"** a day gives January 1 of the calendar year that ends after it.
- **"As if included in"** an earlier act gives the day of that act's provision.
- **Where the House prints no day**, the day is that of the act. That holds for 67(f), 1(g)(7)(B)(ii)(II) and 1(h)(6)(A)(ii)(I) and (II).
- **Estates and trusts** have start rules of their own in two acts, and the rows quote both rules. Section 302(f)(2) of Public Law 108-27 (1(h)(3) and
  (11)) covers their taxable years ending after December 31, 2002, but not dividends received on or before that day. Until 1976 section 683 of the 1954
  Code had the start for the part on estates and trusts, with exceptions that the House's note doesn't print. The days are those of the general rules.
- **An act that writes a provision anew** gives its day to all of it, also to words that it only repeats. So 1(h)(4) has 1998 and 67(c) has 1988 in
  all their parts, though the House's notes show that some of the words were there a year earlier.
- **A year that the text itself names** doesn't move the day. 1(j)(5)(C) speaks of taxable years "beginning after 2018". It has been law for taxable
  years from 2018 on, so its day is January 1, 2018. The rows of 24(i)(2) and 642(b)(2)(C)(iii)(II) are dated the same way.
- **A new number** is no change of a part, and neither is the "and" or "or" or the punctuation between the parts of a list.

| Section | Row of the section | What sets it | Most of its parts |
| --- | --- | --- | --- |
| 1 | January 1, 2026 | (j) and its heading, (j)(1), (j)(3)(B)(i) | (a) to (e) 1993, (h) 1997 to 2017, (j)(2) and (j)(5) 2018 |
| 67 | January 1, 2026 | (b)(13), (g) and (h) | 1987, and (c) 1988 |
| 641 | January 1, 2018 | (c)(2)(E) | (b) and (c) 1997, (a)(1) to (4) 1954 |
| 651 | January 1, 1954 | never changed | the same |
| 652 | January 1, 1977 | (b) | January 1, 1954 |
| 661 | January 1, 1977 | (b) | January 1, 1954 |
| 662 | January 1, 1977 | (b) | January 1, 1954 |

Some days that aren't those of the acts:

- **The words of 1954: January 1, 1954.** By 26 U.S.C. 7851(a)(1)(A) chapter 1 applies to taxable years beginning after December 31, 1953, and ending after
  the date of enactment, August 16, 1954. The calendar year 1954 is the first of them.
- **641(b): January 1, 1997.** The sentence on foreign trusts and estates came with Public Law 105-34 of August 5, 1997, as if it had stood in
  Public Law 104-188.
- **67(e): January 1, 1987.** Public Law 100-647 of November 10, 1988 wrote it anew, as if it had stood in the Tax Reform Act of 1986.
- **1(h)(11)(A): January 1, 2003.** Public Law 108-27 of May 28, 2003 applies to taxable years beginning after December 31, 2002.
- **652(b), 661(b) and 662(b): January 1, 1977.** Section 1906(d)(2) of Public Law 94-455 has that rule for the income tax. It is printed under
  26 U.S.C. 6013. Under other sections the House's notes give February 1, 1977 for the same change, by the general rule of section 1906(d)(1).
- **661(a): January 1, 1954.** The sentence that Public Law 97-248 would have added from July 1983 was repealed before it counted.

## The text

- **1(j)(4)** is repealed. The House prints a note in brackets there. The row says "Repealed.", the note is in `bracketed_notes`, and the row has no
  first day.
- **1(f)(7)(A)** has a footnote of the House. It stands in `footnotes`.
- **Tables:** each row of the ten rate tables has a line of its own.
- **Order:** a part's `ordinal` is its section's `ordinal` and then three digits for its place in the section: 6410 for section 641, 6410001 for
  641(a).
- **Citations:** `references_to` has what the law's own words link to, and holds every U.S. Code citation that the corpus's extractor
  (`axiom_corpus.citations`) reads in the text. The law cites most sections of title 26 as "section 642(c)", without a link and without the title, and
  neither reads that form. What only the House's notes link to stands in `references_in_notes`.
- **Older rows:** the words of the 133 older rows are the same, apart from the footnote's mark, the note on 1(j)(4) and a full stop at the end of
  67(g). No older path is gone.

## Rebuild

```
python -m scripts.repro.us_usc_26_trust_days
```

With `--out FOLDER` it writes elsewhere, with `--scope` only one scope. `tests/test_us_usc_26_trust_days.py` compares every row with the House's file
letter for letter, has the day of every part written out, looks up each quoted sentence in the House's file, and builds the scopes again to the same
bytes.
