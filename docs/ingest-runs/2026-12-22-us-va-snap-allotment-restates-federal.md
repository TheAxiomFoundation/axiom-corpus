# Virginia SNAP allotment tables: restated federal values, 2026-12-22

Part XXIII.B of the Virginia SNAP manual is 90 pages of allotments by net income and household size. Virginia sets
none of these amounts. This run checks that and records it, so that no state rule is written for them.

It builds a metadata-only successor of `us-va/manual/2026-12-21-va-snap-manual-sections` with the version
`2026-12-21-va-snap-manual-sections-r2026-12-22-restates-federal`. No body, heading, citation path or source byte
changes. No publisher traffic.

```bash
uv run --extra dev python scripts/repro/us_va_snap_allotment_restates_federal.py
```

## Check

The script reads each table twice: from the unit text, and from the PDF page, where the position of an amount gives
its household size. Both must have the same rows. It then compares each amount with the federal value:

- the maximum allotment for the 48 states and D.C. in fiscal year 2026
  (`us/guidance/usda/fns/snap-fy2026-cola/page-1`),
- less 30 percent of net income, rounded up (7 CFR 273.10(e)(2)(ii)(A)),
- and at least the minimum benefit for one and two persons (7 CFR 273.10(e)(2)(ii)(C)).

| Result | Count |
| --- | ---: |
| Table units | 90 |
| Income bands (net income 0 to 7,413) | 2,225 |
| Printed amounts, all equal to the federal value | 13,496 |
| Blank cells | 8,754 |

The run note of 2026-12-21 said 7,465 cells. That count was wrong and is corrected there. An independent review
counted the tables again with its own code and another PDF reader and got the counts above.

## What the rows say

`metadata.restates_federal` is on the 90 table units and, as a summary, on their parent `part-xxiii/b`. If one amount
differs, the script writes no scope.

**Blank cells.** A blank cell is not an amount, so the check does not cover it. For 3 to 9 persons the federal value
there is 0. For one and two persons the table is blank from net income 2,154 and 2,911, but the federal value is still
the minimum benefit of $24 for a household that is eligible. Part XXIII.A of the manual says the same. The parent
records this in `blank_columns`. A blank where three or more persons would get an amount is a difference.

## Limits

- Part XXIII.A (`part-xxiii/a`), the method and the $24 minimum, is not marked: it is rule text.
- The metadata holds for these tables, which are for October 2025. A manual with new tables needs a new check.

## Checks run

- `tests/test_us_va_snap_allotment_restates_federal.py`: 31 passed. One wrong amount fails for each household size, also
  when the page and the text agree with each other. A wrong amount planted in table page 45 gives
  `verified_equal: false` and stops the build.
- `guard-ingested`, `content-check` and `corpus verify --attest`: clean. No row moved to another source path.
- Not run: the guard carry dry run, and `validate-release` on a selector with this scope.
