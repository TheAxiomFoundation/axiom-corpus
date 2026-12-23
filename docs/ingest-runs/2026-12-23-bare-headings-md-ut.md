# Maryland SNAP, Utah Medicaid and Utah CHIP manuals: rule text formatted as headings

Date: 2026-12-23 (America/New_York). Branch `claude/bare-headings-md-ut`, cut from `claude/html-headings-without-text` (the
`html_keep_bare_headings` option).

## Cause

These publishers give many rules a heading style. A heading that another heading follows started no block, so its text was
in no row. The new `docx_keep_bare_headings` does for Word files what `html_keep_bare_headings` does for web pages: it keeps
such a heading in its section.

## Scopes

`python -m scripts.repro.bare_heading_successors --key KEY` builds each scope from the retained files of its predecessor.
Nothing was downloaded. Only bodies change, and only by added text.

| key | successor | rows | changed rows | files | words back |
| --- | --- | ---: | ---: | ---: | ---: |
| `us-md-snap` | `us-md/manual/2026-07-17-md-snap-manual-r2026-12-23-headings` | 379 | 38 | 13 of 35 Word files | 2,071 |
| `us-ut-medicaid` | `us-ut/manual/2026-09-10-medicaid-state-eligibility-manual-r2026-12-23-headings` | 1,971 | 55 | 50 of 639 pages | 2,702 |
| `us-ut-chip` | `us-ut/manual/2026-09-10-chip-state-eligibility-manual-r2026-12-23-headings` | 436 | 11 | 8 of 206 pages | 1,519 |

Examples:

- Maryland 104.7: the self-employment earned income deduction is 50% of the gross receipts. It ends the row of 104.6.
- Maryland 105: how to count the payments of a boarder.
- Utah Medicaid 401-3 and 460: the household of a person who files no tax return, and the spenddown.
- Utah CHIP 419-2 and 419-3: income of independent contractors, and self-employment income.

For every Word file and page, the headings and bodies of its rows together hold every printed letter. The script reads the
file without the corpus readers for this proof.

No module in rulespec-us cites a row of the changed files. The Maryland predecessor is in the current release; the two
Utah predecessors are not.

## Where the text stands

The heading levels tell which section a kept heading belongs to. It stands before the body of the next block when it ranks
above that block's heading, else after the body of the block before. The order of the file never changes. Two results:

- A whole section that the publisher formats as headings (Maryland 104.7) stands at the end of the block before it (104.6),
  with its own title. It has no row of its own, so that the paths of the other rows stay stable.
- On a few pages the last item of a list is the heading of the next row. Items 1 to 5 then end one row, and item 6 is the
  heading of the next (Utah CHIP 421).

The 16 PDF files of the Maryland manual were not read again.
