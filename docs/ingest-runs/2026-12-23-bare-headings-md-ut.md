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
above that block's heading, else after the body of the block before. The body paragraphs keep the order of the file; the
heading of a row stands first. Three results:

- A whole section that the publisher formats as headings (Maryland 104.7) stands at the end of the block before it (104.6),
  with its own title. It has no row of its own, so that the paths of the other rows stay stable. The title of a section can
  also end the row before that section (Maryland "405.8 Verification at Application", Utah CHIP 419-3 "3. Business Expense
  Deductions").
- In two Maryland rows a lead-in and the first items of a list stand under the heading of the last item: 105 `block-2` and
  109 `block-2`.
- **On about 15 of the 71 changed files a list or a sentence continues in the heading of the next row.** Read that heading
  before you encode one of these rows:
  - Maryland 212 `block-1`: the list of deductions ends with "and"; the child support deduction is the heading of `block-2`;
  - Maryland 440 `block-2` ends "To be considered timely:"; the 15-day rule is the heading of `block-3`;
  - Maryland 109 `block-2` ends "the LDSS must:"; the first requirement is the heading of `block-3`;
  - Maryland 405 `block-1` and `block-2`, 103, 109.28, 109.58 and 210;
  - Utah Medicaid 401-1, 401-2, 401-3, 461, 461-5, 461-7 and 417-18; Utah CHIP 417-18 and 421.

The headers, footers and reviewer comments of the Word files are in no row, as before.

The 16 PDF files of the Maryland manual were not read again.
