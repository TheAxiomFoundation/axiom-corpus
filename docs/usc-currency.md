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
findings. Each section has its `reasons`. Check the reported table dates,
the laws each table covers and the errors before using the results.

* **behind** means at least one row lacks a law that changed the section.
  Review every listed law and arrange a separate refresh of the source.
* **unknown** means the check lacks evidence for at least one row and
  found no definite change. A bill comparison cannot establish the law in
  force.
* **current** means that all rows say which laws they include, the tables
  cover every later law, and none of these laws changed the section. Later
  laws may still be unclassified.

`not_us_code` counts the rows of federal statute scopes that are not
sections of a U.S. Code title, such as the tariff schedule (`hts`), public
laws and recovery records. They have no entry in the House's tables and
don't count as unknown.

For example, `Online@119-104not101-103` includes law 102 but excludes
101 and 103. The check reads both sessions starting with the earliest
label's Congress, through the session in progress.

## How a table is read

The House's [classification table](https://uscode.house.gov/classification/tbl119cd_2nd.html)
of a session explains its columns. The check accepts these descriptions, as
whole words:

| Description | Meaning for the section |
| --- | --- |
| blank, `new`, `gen amd`, `omitted`, `repealed` or `rep` | changed |
| `tr to 14/551`, `tr fr 14/548`, with or without `tr` | both sections changed |
| `nt`, `nts`, `nt [tbl]`, `prec`, `nt prec`, each alone or with `new`, `gen amd`, `omitted`, `repealed` or `ed chg` | not its text, so ignored |
| `ed chg` | unknown, because another House page explains the change |

Any other description, and any row that names more than one section, leaves
every section of that title unknown, unless its label already includes the
law of that row. A hyphen can stand for a range: `1471-1473` and `1471-73`
are read as one, `300gg-91` and `136-1` are not. The few sections whose
number allows both readings, such as 22 U.S.C. 2680-4, leave their title
unknown too.

A table states its laws, such as "Public Law 119-70 and Public Laws 119-74
through 119-164". The check reads single laws, runs and exceptions, and joins
the tables. If a law after a row's label isn't covered, the section is
unknown. A page with another layout, for another session or cut off before
its end is a table error, and then no section is current.

For reproducible checks, use `--tables DIRECTORY` containing the saved
tables under their original names, such as `tbl119cd_1st.html` and
`tbl119cd_2nd.html`. Use `--as-of 2026-12-20` to choose the final session
and exception evaluation date. Supply matching historical snapshots because
this option does not remove later laws from a file. Early in a session the
House may not have posted its table yet, which is a table error. Until it
does, pass the last day of the previous session as `--as-of`.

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
unaccepted finding or a table error. Exit 2 indicates an input error, such
as a missing or empty provisions file or a table that declares a run of laws
backwards. Resolve table errors before relying on the report.

An exception never waives release validation. New selectors cannot select
statute rows sourced from `axiom-bills-diff-current-text`. The gate searches
every statute provisions file that is present, in every jurisdiction. If the
file is absent because R2 holds the scope, a federal scope is refused and
another jurisdiction's scope is not checked. The selectors of December 24,
2026 that select such rows keep an exemption, by digest. A US selector cut
after this gate must therefore replace
`2026-07-15-hr6644-current-law-r2026-07-19-expression-date` with scopes that
hold the official text.
