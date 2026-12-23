# Maryland SNAP, Utah Medicaid and Utah CHIP manuals: rule text formatted as headings

Date: 2026-12-23 (America/New_York). Branch `claude/bare-headings-md-ut`, cut from `claude/html-headings-without-text` (the
`html_keep_bare_headings` option).

## Cause

These publishers give many rules a heading style. A heading that another heading follows started no block, so its text was
in no row. The new `docx_keep_bare_headings` does for Word files what `html_keep_bare_headings` does for web pages: it puts
such a heading before the body of the next block.

## Scopes

`python -m scripts.repro.bare_heading_successors --key KEY` builds each scope from the retained files of its predecessor.
Nothing was downloaded. Only bodies change, and only by added text.

| key | successor | rows | changed rows | files | words back |
| --- | --- | ---: | ---: | ---: | ---: |
| `us-md-snap` | `us-md/manual/2026-07-17-md-snap-manual-r2026-12-23-headings` | 379 | 37 | 13 of 35 Word files | 2,071 |
| `us-ut-medicaid` | `us-ut/manual/2026-09-10-medicaid-state-eligibility-manual-r2026-12-23-headings` | 1,971 | 54 | 50 of 639 pages | 2,702 |
| `us-ut-chip` | `us-ut/manual/2026-09-10-chip-state-eligibility-manual-r2026-12-23-headings` | 436 | 9 | 8 of 206 pages | 1,519 |

Examples:

- Maryland 104.7: the self-employment earned income deduction is 50% of the gross receipts. It stands in the row of 104.8.
- Maryland 105: how to count the payments of a boarder.
- Utah Medicaid 401-3 and 460: the household of a person who files no tax return, and the spenddown.
- Utah CHIP 419-2 and 419-3: income of independent contractors, and self-employment income.

For every Word file and page, the headings and bodies of its rows together hold every printed letter. The script reads the
file without the corpus readers for this proof.

No module in rulespec-us cites a row of the changed files. The Maryland predecessor is in the current release; the two
Utah predecessors are not.

## What to know when you read a row

A kept heading stands in the row of the last heading of its run, before that row's own text. On a few pages the last
heading is itself the last item of a list. Its row then shows item 6 as the heading and items 1 to 5 in the body
(Utah CHIP 421). The headings did not change, so that paths and labels stay stable.

The 16 PDF files of the Maryland manual were not read again.
