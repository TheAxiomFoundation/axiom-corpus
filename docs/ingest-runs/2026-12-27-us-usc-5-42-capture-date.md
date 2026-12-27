# The row date of the unemployment sections of titles 5 and 42

Date: 2026-12-27.

## Why

The rows of two U.S. Code scopes had 2026-11-10 as `expression_date`: the day of Public Law 119-142, up to
which the House had updated the title. No provision starts on that day because of it. An encoder took it
for a date of the provision, and allowed it as the start of a rule.

## Scopes

Made by `scripts/repro/us_usc_5_42_capture_date.py` from the locked predecessors. Nothing was downloaded.

| Scope | Rows |
| --- | ---: |
| `us/statute/2026-11-24-ui-benefits-usc-title-5-r2026-12-27-capture-date` | 114 |
| `us/statute/2026-11-24-ui-benefits-usc-title-42-r2026-12-27-capture-date` | 125 |

Each row now has the day of the capture, 2026-11-24, as `expression_date`, equal to its `source_as_of`, and
`metadata.expression_date_kind: capture`. The law up to which the title is updated stays in
`metadata.publication_name`. Texts, ids by path and source files don't change. No landed rulespec-us module
cites one of the rows.

## Effect

No rule of the encoder changes. Its start check (main at 2b75565c6), asked about the 87 planned units:

| | Before | After |
| --- | ---: | ---: |
| 2026-11-10 accepted | 87 | 0 |
| 2026-11-24 accepted, as the text that stood on the day of the capture | 0 | 80 |
| no start | 0 | 7 |

The check refuses the 7 units because their text has a year. Only 5 U.S.C. 8509(c)(2) prints a date, "after
December 31, 1980", and that limits the service it speaks of; it starts no provision. The other six name an
Act with its year: 5 U.S.C. 8501(1)(C) and 42 U.S.C. 503(a)(5), (d)(2)(B)(iii)(II), (k)(2)(D), (k)(2)(F) and
(m).

For the 80 units the check also accepts 2026-12-01, the first day of the month after the capture, on the same
basis.

## Other scopes

In the release `us-rulespec-2026-12-26-fourteen-states`, 14 more U.S. Code scopes have the day of a public
law as `expression_date`, beside a different `source_as_of`. In 23 of 39 the two days are equal, but in at least
6 of these both are the day of a law and not of the capture. This change leaves them all as they are.

## What a release has to do

A release takes each scope in place of its predecessor, never both.
