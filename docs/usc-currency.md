# Check U.S. Code currency

Run this before each US release and once a month against the latest US
selector. Use a checkout with access to the locked provisions. From the
repository root, run

```sh
uv run axiom-corpus-ingest usc-currency --release us-rulespec-2026-12-20-ui-hhapi
```

Replace the example name with the proposed selector name or JSON path.
The command reads only the selected federal statute provision files.
The normal corpus reader fetches missing locked inputs. Use `--base` for
a different corpus root.

The JSON report lists each section once, folding case and grouping child
rows under their section. Title roots are excluded. Counts include accepted
findings. Check the reported table dates, last public laws and errors before
using the results.

* **behind** means at least one row lacks a law that changed the section.
  Review every listed law and arrange a separate refresh of the source.
* **unknown** means the check lacks evidence for at least one row and
  found no definite change. Inspect the source formats, publication labels
  and table coverage. A bill comparison cannot establish the law in force.
* **current** means all rows are covered and no missing text change was
  found through the reported tables. Later laws may still be unclassified.

For example, `Online@119-104not101-103` includes law 102 but excludes
101 and 103. The check reads both sessions starting with the earliest
label's Congress, through the session in progress. It counts amendments
(including blank descriptions), new sections, general amendments, repeals,
omissions and transfers. Notes, preceding tables and editorial changes are
ignored. Unrecognized descriptions leave the section uncertain.

For reproducible checks, use `--tables DIRECTORY` containing the saved
[House classification tables](https://uscode.house.gov/classification/tbl119cd_1st.html)
under their original names, such as `tbl119cd_1st.html` and
`tbl119cd_2nd.html`. Use `--as-of 2026-12-20` to choose the final session
and exception evaluation date. Supply matching historical snapshots because
this option does not remove later laws from a file. The parser was tested
on synthetic lines. Verify the live header, columns and description codes
against the House legend on the first run. A row that names a range of
sections stops the reading of its table, so its other sections are never
reported as current. Early in a session the House may not have posted its
table yet, which is a table error. Until it does, pass the last day of the
previous session as `--as-of`.

To accept a finding temporarily, pass `--accept exceptions.json` with a
nonempty reason and an inclusive end date per section, for example

```json
{
  "us/statute/42/1396a": {
    "reason": "Source refresh under review for the next release",
    "end": "2026-12-31"
  }
}
```

Exit 0 means every finding is current or accepted. Exit 1 means an
unaccepted finding or a table error. Exit 2 indicates an input error.
Resolve table errors before relying on the report. An exception never
waives release validation. New selectors cannot select statute rows
sourced from `axiom-bills-diff-current-text`. The gate preserves the
selection digests of historical selectors and requires local provisions
for new federal statute scopes. A US selector cut after this gate must
therefore replace `2026-07-15-hr6644-current-law-r2026-07-19-expression-date`
with scopes that hold the official text.
