# Printed start days on six pages of SNAP letters

Built 2026-12-30 with `python -m scripts.repro.snap_letter_start_days`.

## Why

These pages carry the date of the letter as `expression_date`. That date says when the letter was sent, not from when its rule
counts. The pages print a start day in words, and no field of the row held it. They are six of the eleven letter and memo pages
that stood on a list of units without a start day in the row.

## Result

| Page | Start day | Printed words |
| --- | --- | --- |
| California ACL 24-59, page 3 | 2024-10-01 | "will take effect October 1, 2024" |
| California ACL 25-92, page 7 | 2026-04-01 | "Effective April 1, 2026, at application" and "at recertification" |
| California ACL 25-93, page 3 | 2026-06-01 | "is effective June 1, 2026" |
| North Carolina letter 6-2005, page 1 | 2005-07-01 | "EFFECTIVE: July 1, 2005" |
| North Carolina letter 6-2005, page 2 | 2005-07-01 | "on or after July 1, 2005" |
| USDA memo on section 4004, page 2 | 2018-12-20 | "enacted (December 20, 2018)" and "effective as of December 20, 2018" (the stored text reads "as.ofDecember") |

Three successor scopes hold them, with 68, 3 and 43 rows. Only `effective_date` and `effective_basis` of the six rows are new;
`effective_basis` also says what the day doesn't cover. A release takes each successor in place of its predecessor, never both.

## Pages that get no day

- `us-ca/guidance/cdss/acl-2025-25-79/page-5` prints only the period that the State asked for.
- `us-ca/guidance/cdss/acl-2025-25-79/page-6` and `us-ca/guidance/cdss/acl-2026-26-15/page-6` print November 1, 2025 as the start
  and October 31, 2026 as the end. The waivers have ended, and no field of the row states an end.
- Both pages of USDA's memo of February 26, 2026 print no start day of a rule in force: page 1 names November 2, 2025 for the
  terminations that a court order undid, and the table on page 2 holds only the days on which waivers end.

## Other pages with a printed day

Other pages of these scopes print a start day too, but aren't on that list and aren't dated here. Among them: ACL 24-59 pages 4 and
5, ACL 25-79 pages 1 and 3, ACL 25-92 pages 3, 6, 12, 22 and 27, ACL 25-93 pages 9 to 11 and 14, ACL 26-15 pages 1 to 3, and page 2
of the memo on the Fiscal Responsibility Act. Some of them print more than one day.

## Checks

- Two readers read the eleven pages apart from each other and found the same days and the same five pages without one.
- No landed rule cites one of the eleven pages.

## Limits

- ACL 24-59 prints September 30, 2025 as the end of the medical deduction project. ACL 26-04 extends it from October 1, 2025 to
  September 30, 2029 with the same $150, so a rule for a later month rests on ACL 26-04.
- The stored text was read, not the publishers' current pages. A later letter can have replaced one of these; the North Carolina
  letter is from 2005.
