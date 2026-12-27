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
`metadata.expression_date_kind: capture`. In the release `us-rulespec-2026-12-26-fourteen-states`, 23 of 39
U.S. Code scopes already have the capture day there. The law up to which the title is updated stays in
`metadata.publication_name`. Texts, ids by path and source files don't change. No landed rulespec-us module
cites one of the rows.

## Effect

No rule of the encoder changes. Its start check (main at 2b75565c6), asked about the 87 planned units:

| | Before | After |
| --- | ---: | ---: |
| 2026-11-10 accepted | 87 | 0 |
| 2026-11-24 accepted, as the text that stood on the day of the capture | 0 | 80 |
| no start | 0 | 7 |

The 7 units print a date of their own that the check can't assign. A reader has to say from when they hold.

## What a release has to do

A release takes each scope in place of its predecessor, never both.
