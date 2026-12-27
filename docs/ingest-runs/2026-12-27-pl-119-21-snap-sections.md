# When the SNAP changes of Public Law 119-21 began

`us/statute/2026-12-27-pl-119-21-snap-sections` holds eight parts of Public Law 119-21, in the act's own words,
and the line that says when the act was approved. The rows stand below `us/statute/public-law/`:

| Row | Changes in 7 U.S.C. | Commencement | Row that prints the day |
| --- | --- | --- | --- |
| `119-21-section-10101/a` | 2012(u), thrifty food plan | October 1, 2025 | itself |
| `119-21-section-10102/a` | 2015(o)(3), exceptions from the work requirement | July 4, 2025 | approval |
| `119-21-section-10102/b` | 2015(o)(4)(A)(ii) and (C), waivers | July 4, 2025 | approval |
| `119-21-section-10102/c` | 2015(o)(7), exemption for noncontiguous States | July 4, 2025 | approval |
| `119-21-section-10103/a` | 2014(e)(6)(C)(iv)(I), standard utility allowance | July 4, 2025 | approval |
| `119-21-section-10103/b` | 2014(k)(4)(A) and (B), energy assistance payments | July 4, 2025 | approval |
| `119-21-section-10104` | 2014(e)(6)(E), internet costs | July 4, 2025 | approval |
| `119-21-section-10108` | 2015(f), noncitizens | July 4, 2025 | approval |
| `119-21-snap-sections-approval` | nothing | none | none |

Script: `python -m scripts.repro.us_statute_pl_119_21_snap_sections`

## What the days rest on

**The law prints no effective date for any of these sections.** This differs from section 82001(f), whose text
says that it takes effect on the date of enactment. Here the day is the one that USDA states in its
implementation memos: "effective upon enactment", and for the thrifty food plan October 1, 2025. The approval
line gives the calendar day of the enactment.

So the days rest on the agency's words and not on words of the law. Each record says so in
`commencement_note`, with the words of the memo, and `commencement_statement_citation_paths` names the page.
The memos are in the corpus already.

- **2012(u), October 1, 2025.** The subsection is law since July 4, 2025. October 1, 2025 is the day from which
  USDA applies it. The new text prints it too, in (u)(3)(C), as the day of the first yearly adjustment.
- **2015(o)(7), July 4, 2025.** The only other day in the text, December 31, 2028, is the last day of an
  exemption.

## What a record doesn't say

A record gives the day of the change that it names. 10103(a) added a few words to one subclause of an older
allowance, and 10102(b) replaced one clause of an older waiver. The rest of those paragraphs is older. The
encoder accepts the day for the named provision, for what stands below it and for what contains it, so a rule
on a whole paragraph must not take July 4, 2025 as the start of the parts that the act left alone.

## Left out

- **10105**, matching funds (2013(a)): begins with fiscal year 2028, and the Farm, Food, and National Security
  Act of 2026 changed 2013(a)(2)(B) again.
- **10106**, administrative costs (2025(a)): begins with fiscal year 2027.
- **10107**, nutrition education (2036a(d)(1)(F)): funding, not a rule of eligibility or benefits.
- **10101(b)** and **10105(b)**: cross-references in other sections.
- 2015(o)(8) is the former (o)(7) with a new number, so it gets no day.

## The text

Nothing was downloaded. GPO's file of the law was stored before, in the scope that
`2026-12-25-pl-119-21-section-82001-student-loans` was cut from. The script checks its hash and copies it
unchanged. `source_as_of` is August 14, 2025, the day on which GPO made the file.

The text is made as in that scope: without the row's own number and heading, one line for each unit, page marks
and margin notes in the metadata. The closing passage of 2015(f) has a line of its own.

The paths stand beside `us/statute/public-law/119-21` and not below it, for the reason that the note of the
student loan scope gives. A release takes a path only once, so the approval line has another path here than
there.
