# 2026-12-27: effective dates of the rules of OAR chapter 461

Scope `us-or/regulation/<predecessor>-r2026-12-27-rule-dates`, 822 rows. Predecessor:
`2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated`.
A release takes the successor in place of its predecessor, never both.

## Why

The rows have the capture day, September 10, 2026, as `expression_date` and `source_as_of`. The
Secretary of State prints the history of each rule below its text, and the rows hold it as free
text in `metadata.history`. The encoder doesn't read a day from that text, so it had no start
date for a rule of chapter 461 (SNAP, TANF and other programs).

## What changes

539 rules of chapter 461 get `metadata.rule_effective_date`: the effective day of the newest line
of their own history. Bodies, headings, citation paths, `expression_date`, `source_as_of`, the
history itself and all other metadata don't change. The 245 rules of other chapters get nothing.
Nothing was fetched.

| Newest line | Read as |
|---|---|
| `SSP 29-2026, amend filed 06/29/2026, effective 07/01/2026` | 2026-07-01 |
| `SSP 28-2026, temporary amend filed 06/01/2026, effective 06/01/2026 through 11/27/2026` | 2026-06-01 |
| `SSP 8-2006, f. & cert. ef. 6-1-06` | 2006-06-01 |

**Two rules get no field**: 461-135-1175 and 461-145-0143. Their newest line is "Reverted to ...",
after a printed suspension. It repeats the day of the order from before the suspension, and the
history prints no day from which the text applies again.

## Checks

- `scripts/repro/us_or_oar_461_rule_dates.py` stops at a newest line in any other form, at a day
  after the capture, and where an older line has a later day. None of the 539 does.
- A second reading by other code gives the same day for all 539.
- `tests/test_us_or_oar_461_rule_dates.py` compares all 822 rows with the predecessor: only the
  field, the version, and the ids and source paths that hold the version differ.
- RuleSpec-US main (9826a1167) cites no path of chapter 461.

## Limits

- The day is the start of the newest order, so of the text as it stands. A rule or a part of it
  can be older: a start on this day can be too late, not too early.
- 70 of the days belong to a "minor correction".
- **Six rules hold temporary text**, which ends on a printed day. Three of them ended on
  11/27/2026: 461-001-0025, 461-115-0230 and 461-190-0211. Their text isn't in force any more. The
  other three end in 2027: 461-135-1200 on 01/10, 461-135-0900 and 461-135-0930 on 02/07.
- The amounts of 461-155-0180, 461-155-0190, 461-160-0420 and 461-160-0430 are those from before
  October 1, 2026. `us-or/regulation/2026-12-26-snap-fy2027-state-documents` has the later ones.
- 461-140-0260 says "Table not included": its chart isn't in the text.

`write_metadata_successor` and its tests are those of PR #1116, whose branch doesn't have to land
first.
