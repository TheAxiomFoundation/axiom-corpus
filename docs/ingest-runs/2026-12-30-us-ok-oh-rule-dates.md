# 2026-12-30: effective days of Oklahoma and Ohio rules

Four scopes, each `<predecessor>-r2026-12-30-rule-dates`. A release takes the successor in place
of its predecessor, never both.

| Predecessor | Rows | Rule rows | With a start day |
|---|---|---|---|
| `us-ok/policy/2026-07-21-ok-snap-policy` | 113 | 84 | 84 |
| `us-ok/regulation/2026-07-21-ok-snap-rules` | 78 | 77 | 71 |
| `us-oh/regulation/2026-07-16-agency-5101-4` | 93 | 82 | 82 |
| `us-oh/statute/2026-11-24-ui-benefits-statute-us-oh-title-41` | 697 | 669 | 669 |

## Why

The encoder reads a day only in the form `YYYY-MM-DD`. The Oklahoma rows have an empty
`effectiveDate`; the Secretary of State's notes in `metadata.segmentNotes` hold the days as text.
The Ohio rows have the printed words, for example `December 1, 2023`. So none of these rows had a
start that the encoder accepts.

## What changes

A rule row gets `metadata.rule_effective_date` and, beside it, the publisher's words in
`metadata.rule_effective_date_text`. Bodies, headings, citation paths, `expression_date`,
`source_as_of` and all other metadata don't change. Nothing was fetched.

| Words | Read as |
|---|---|
| `Amended at 31 Ok Reg 1820, eff 9-15-14` | 2014-09-15 |
| `Amended at 42 Ok Reg, Number 20, effective 9-15-25` | 2025-09-15 |
| `Effective: December 1, 2023` | 2023-12-01 |

For Oklahoma the newest day of all notes counts, because the State lists the notes in no fixed
order.

**Six Oklahoma rules get no start day:** 340:50-5-29, 50-5-86, 50-5-100, 50-7-22, 50-7-29 and
50-7-31. Their newest note is an emergency amendment, effective October 31, 2025. An emergency rule
is temporary, and the notes don't print its last day. These rows get `emergency_effective_date` and
`emergency_effective_date_text`: the day of the note, **not of the stored text**. The body of
50-5-100 appears to be the permanent text of September 14, 2024: it still exempts persons "55 years
of age or older" from the time limit. The bodies of 50-7-31 and 50-5-29 use an older name of the
agency. For the other three the files don't show which text it is. All six need a new capture.

340:50-15-6 has a note of 2008 without a day. The State's own footnote says that the amendment was
withdrawn. The script passes over these two notes by name; the newest note is of 2018.

## Checks

- The script stops at a note in any other form and at a day after the capture.
- Other code read the days again from the saved State files: all 912 rule days are equal.
- The State names each Ohio PDF file after the effective day: all 751 are equal.
- `tests/test_us_ok_oh_rule_dates.py` compares every row with its predecessor.
- From the metadata, the encoder (b319fb4bc) reads the new day, and only that day, as the start of
  each dated row. It reads none for the six emergency rows. It can still accept a day that a body
  prints, also in an emergency row: for example October 1, 2024 in 340:50-5-100. So these six rows
  need a hold in the encoding queue; the missing field alone doesn't stop them.

## Limits

- The day is the start of the newest amendment, so of the text as it stands. A part of the rule can
  be older.
- A part can start later too, on a day that the body prints. Known in Ohio title 41: 4123.37,
  4123.41, 4123.411, 4123.443, 4133.03, 4141.251 and 4141.30(B)(6), whose period ended in 2020.
  4141.23 is the reverse: it is dated June 16, 2026, and covers amounts due from January 1, 2026.
- 4123.54, 4123.57 and 4123.58 are composites of two acts. The rows say so in `last_updated`, not in the start day.
- The texts are of July 21, 2026 (Oklahoma), July 16, 2026 (Ohio rules) and November 24, 2026 (Ohio
  statutes). Later amendments aren't here. Many permanent Oklahoma amendments take effect in
  the middle of September, so compare an Oklahoma rule with the State's current text before an
  encode. `rules.ok.gov` refuses Anthropic's crawlers in its robots.txt and `codes.ohio.gov`
  refuses all, so a person has to do that.
