# Effective dates of the Arizona DES manual pages on every row

Date: 2026-12-22, changed 2026-12-24. Branch `claude/az-manual-footer-dates`, cut from
`claude/pl-119-21-enacted-date` (PR #1108), whose metadata successor writer it uses.

## Why

A page of the Arizona cash and nutrition assistance manual ends with "last revised
10/27/2025 effective 09/02/2025", or with the revision date alone. Only the last
block holds that line. A rule encoded from another block of the page did not see
it. In the two FAA5 scopes such a rule could start only on the capture day. The
rows of the screener scope already had the revision date as `expression_date`; there
the effective date is new as a field.

## What changes

The page row and all its blocks get `metadata.manual_effective_date` where the page
prints one, the key that other state manuals already use. Bodies, headings, citation
paths, `expression_date`, `source_as_of` and all other metadata do not change.

| Page | Effective |
| --- | --- |
| faa5/ca-payment-standard-a1-2fa2 | 2025-09-02 |
| faa5/transitional-child-care-tcc | 2025-09-02 |
| faa5/dependent-care-expense | 2025-09-02 |
| faa5/disqualified-na-participant-s-effect-on-the-na | 2026-03-01 |
| faa5/na-categorical-eligibility | 2026-03-01 |
| faa5/na-eligibility-and-benefit-determination | 2026-03-01 |
| faa5/shelter-expenses-and-deduction | 2025-09-02 |
| faa3/na-qualified-noncitizens | 2026-03-01 |
| faa3/residents-of-institutions-for-na | 2025-09-02 |

9 pages print the date: 98 rows get it. 8 more pages (105 rows) print the revision date
alone, and 19 pages (35 rows) have no such line. They get nothing.

The first build (never uploaded or released) also wrote `manual_revision_date`. It is
left out: a revision date does not say from when the text applies, and each new key
refuses the signature of the rules that cite the row.

| Successor | Rows | Dated |
| --- | ---: | ---: |
| `us-az/manual/2025-10-30-az-des-faa5-manual-r2026-07-15-self-contained-r2026-12-22-footer-dates` | 7 | 4 |
| `us-az/manual/2026-07-17-faa5-recovery-r2026-12-22-footer-dates` | 143 | 125 |
| `us-az/manual/2026-11-24-az-des-snap-screener-pages-r2026-12-22-footer-dates` | 88 | 74 |

Each adds `-r2026-12-22-footer-dates` to its predecessor. A release takes a successor
in place of its predecessor, never both.

The lineage is in the coverage report (`successor_of_version`), not in the rows: a new key
in a row would refuse the signed units of each encoded rule that cites it.

## Checks

- Every date equals the line in the saved HTML page.
- The script refuses a page whose line has another form, stands in another block,
  occurs twice, or gives a revision after the capture day.

## Limits

- The dates hold for the page: they are the start of its latest change. The page does
  not say which blocks that change touched, so a block can be older than its page's
  date. In `faa5/na-eligibility-and-benefit-determination` (effective 2026-03-01) the
  net income test reads the same in the version before March 2026. A rule that
  starts on the page's date can start too late, not too early. A date that a block
  prints for itself comes first.
- Ten of the 19 pages without the line print a revision period at the top, for example
  "REVISION 51 (01/01/23 – 12/31/23)": nine `faa5/ca-jobs-…` pages and
  `faa4/na-resources`. A period is not a day, so they get no field.
- `expression_date` can differ from the new effective date. It does not change here.
  In the screener scope it is the revision date, so on `faa3/na-qualified-noncitizens`
  it is earlier (2026-02-17) than the effective date (2026-03-01).
- The medical expense (2026-04-06) and utility (2026-06-08) pages print no effective
  date. Their rows are not dated for January 2026.
