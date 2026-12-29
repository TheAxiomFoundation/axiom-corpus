# 2026-12-27: effective dates of the rules of OAR chapter 461

Scope `us-or/regulation/<predecessor>-r2026-12-27-rule-dates`, 822 rows. Predecessor:
`2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated`.
A release takes the successor in place of its predecessor, never both.

## Why

The rows have the capture day, September 10, 2026, as `expression_date` and `source_as_of`. The
Secretary of State prints the history of each rule below its text, and the rows hold it as free
text in `metadata.history`. The encoder doesn't read a day from that text. For most rules of the
chapter (SNAP, TANF and other programs) it had no start date. For 47 rules, whose history prints
its days in the old short form only, it took the capture day; they now have their printed day.

## What changes

536 rules of chapter 461 get `metadata.rule_effective_date`: the effective day of the newest line
of their own history. Six rules with temporary text get `metadata.printed_effective_end`, its
printed last day. 70 rules whose newest line is a "minor correction" get
`metadata.rule_effective_date_kind` = `minor-correction`. Bodies, headings, citation paths, `expression_date`, `source_as_of`, the
history itself and all other metadata don't change. The 245 rules of other chapters get nothing.
Nothing was fetched.

| Newest line | Read as |
|---|---|
| `SSP 29-2026, amend filed 06/29/2026, effective 07/01/2026` | 2026-07-01 |
| `SSP 28-2026, temporary amend filed 06/01/2026, effective 06/01/2026 through 11/27/2026` | end 2026-11-27, no start |
| `SSP 1-2019, minor correction filed 01/14/2019, effective 01/14/2019` | 2019-01-14, kind `minor-correction` |
| `SSP 8-2006, f. & cert. ef. 6-1-06` | 2006-06-01 |

**Five rules get no start day:**

- 461-001-0025, 461-115-0230 and 461-190-0211. Their temporary text ended on 11/27/2026, before
  this build. It isn't in force any more, and with a start day it could be encoded as if it were.
- 461-135-1175 and 461-145-0143. Their newest line is "Reverted to ...", after a printed
  suspension. It repeats the day of the order from before the suspension, and the history prints
  no day from which the text applies again.

The other three temporary texts have both fields: 461-135-1200 ends on 01/10/2027, 461-135-0900
and 461-135-0930 on 02/07/2027. The encoder doesn't examine an end day, so they need a new capture
before then.

## Checks

- `scripts/repro/us_or_oar_461_rule_dates.py` stops at a newest line in any other form, at a day
  after the capture or before the filing, and where an older line has a later day.
- Two readings by other code, one of them of the saved State pages, give the same days.
- `tests/test_us_or_oar_461_rule_dates.py` compares all 822 rows with the predecessor: only the
  three fields, the version, and the ids and source paths that hold the version differ.
- RuleSpec-US main (9826a1167) cites no path of chapter 461.

## Limits

- The day is the start of the newest order, so of the text as it stands. A rule or a part of it
  can be older: a start on this day can be too late.
- When a temporary order ends, the older text applies again, and newer histories don't always print
  that. A day could then be too early for the restored text. No such rule is known here, and the
  saved pages can't rule it out.
- 70 of the days belong to a "minor correction". The history doesn't print what was corrected. The
  last change before it is older, in three cases by almost 20 years. The kind marks these rules, so
  that a later scope can move their start back. That scope has to pass over every minor correction:
  in 19 of the 70 histories more than one stands before the last change. The encoder doesn't read
  the kind; it still accepts the day.
- Six rules have newer amounts from October 1, 2026 in
  `us-or/regulation/2026-12-26-snap-fy2027-state-documents`: 461-155-0180, 461-155-0190,
  461-160-0015, 461-160-0420, 461-160-0430 and 461-165-0060. Don't take the amounts from here.
- 461-140-0260 says "Table not included": its chart isn't in the text.

`src/axiom_corpus/corpus/metadata_successor.py` is the file of PR #1116, byte for byte, so that this
scope doesn't wait for that PR. Its tests are there too, less the two for a scope of PR #1108.
Whichever PR lands second has to merge the test file and the section in `docs/corpus-pipeline.md`.
