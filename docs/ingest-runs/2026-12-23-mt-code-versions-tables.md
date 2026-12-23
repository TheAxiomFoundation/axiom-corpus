# Montana Code titles 15 and 39: later versions and tables

Date: 2026-12-23 (America/New_York). Branch `claude/mt-code-versions-tables`, cut from `main` 8cb726ce1.

The `montana-code` reader lost two kinds of text:

- **Later versions.** A section that an act changes later is printed twice on its page, "(Temporary)" and then for
  example "(Effective January 1, 2027)". The reader kept only the first.
- **Tables.** The reader took only `<p>` elements, so rate and income tables were missing.

The reader now gives each later version a path of its own, `SECTION--effective-YYYY-MM-DD`, or
`SECTION--effective-on-occurrence-of-contingency` where the page gives no day. It writes a table as one line per row
with ` | ` between the cells. An empty cell stays, so a value keeps its column. A later version whose clause gives no
usable name is an error in the report; the first version of that section is still written. Coverage does not show the
lost version, so `extract-montana-code` fails on an error too.

A later version has `status: future_or_conditional`, as in the other state readers. This says how the page prints it on
the retrieval date, not whether the day has come since.

## Scopes

| scope | rows | new rows | bodies with a table added |
| --- | ---: | ---: | ---: |
| `us-mt/statute/2026-12-23-mca-versions-tables-us-mt-title-15` | 2,408 | 16 | 15 |
| `us-mt/statute/2026-12-23-mca-versions-tables-us-mt-title-39` | 1,187 | 2 | 2 |

They succeed `2026-07-16-pit-central-us-mt-title-15` and `2026-11-24-ui-benefits-statute-us-mt-title-39`.

New rows in title 15: §§ 15-1-402, 15-70-401 to -404 and 15-70-441 (July 1, 2026), 15-30-2103 (January 1, 2027),
15-35-108 (July 1, 2027), 15-35-102 (July 2, 2027), 15-24-925 and 15-38-301 (July 1, 2029), 15-6-219 and 15-31-113
(January 1, 2036), 15-37-117 (July 1, 2038), 15-53-129 and 15-53-130 (contingency). In title 39: §§ 39-71-105 and
39-71-407 (contingency).

Tables: §§ 15-1-121, 15-6-305, 15-6-311, 15-6-314, 15-24-1501, 15-24-1502, 15-30-2340 (the elderly homeowner credit),
15-30-2512, 15-31-502, 15-32-103, 15-35-103, 15-36-304, 15-36-331, 15-36-332, 15-37-103, 39-51-1218 (the unemployment
insurance rate schedules) and 39-51-2204 (weeks of benefits).

`python -m scripts.repro.montana_code_versions_tables_successors --title 15` (or `39`) builds a scope from the retained
pages of its predecessor. Nothing was downloaded.

## Checks

- Each scope keeps all rows of its predecessor, in the same order. Only the bodies listed above change, and each keeps
  every old line in order. The script refuses any other change.
- A separate parser gives the same characters as the stored body for every section page and version of both titles, when
  spaces are ignored. The table lines are also equal with their spaces.
- § 15-30-2318 stays out of the title 15 scope, as before, because `2026-07-13-recovery` holds that path.

## Limits

The text has the retrieval date of the predecessor: March 24, 2026 for title 15 and November 24, 2026 for title 39.
For the six sections with July 1, 2026 as the change day, the plain row therefore holds text that has since ended.

The `status` field of the plain rows is not changed. It says "terminated" for some sections that are in force, because the reader looks
for that word anywhere in the text (for example § 15-6-219).

In a paragraph the reader still removes a space before a period, as before. Title 15 has 58 such places; those read are
blanks in printed forms (for example § 15-17-323). In a table the space stays, so "of .006" is as printed.

No release selector uses these scopes yet.
