# 2026-12-23: Hawaii chapters 235 and 383, South Carolina chapters 41-27 and 41-35

[The first note of the day](./2026-12-23-hi-sc-section-text-successors.md) left two scopes open,
because not all of their files had been fetched: 131 of 304 were missing for Hawaii, and all for South
Carolina. This note covers them. Both are in `us-rulespec-2026-12-20-ui-hhapi` and in
`us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources`, the release that rulespec-us pins since the
evening of 23 December 2026 (UTC).

## Scopes

| Predecessor | Rows | Changed |
| --- | ---: | ---: |
| `us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-20-ui-hhapi-consolidated` | 292 | 138 |
| `us-sc/statute/2026-12-20-ui-statute-sc-consolidated` | 113 | 3 |

Each successor has its predecessor's name with `-r2026-12-23-section-text` at the end. Both were built
offline from the pages that the predecessors keep. No selector is cut here.

## Hawaii: 130 rows that regain printed text

The Hawaii reader compares section headings in a simplified form. Until now it stored the rest of that
form as law (axiom-corpus issue 1122). So a section's heading and first paragraph could lose an "and"
after a comma, brackets, dashes and double section signs, and history in the same paragraph was stored
as law. The successor has the printed text back. The largest changes, without 383-36 and 383-38:

- ", and " comes back 93 times in the text of 65 sections, and in six headings.
- The session-law history leaves the text of 87 sections and stands in their source history.

The sections that a row refers to are read from its text, so that list changes in 74 rows.

## Hawaii: eight rows that change in another way

| Section | Stored | Corrected |
| --- | --- | --- |
| HRS 235-4, 235-110.91, 235-110.93 | repealed | in force, as in the first note |
| HRS 383-127 | renumbered | in force |
| HRS 383-167 | repealed | in force. The section is about a repeal of federal law |
| HRS 383-36 and 383-38 | two versions in one text | the version in force until March 31, 2027 |
| HRS 235-105 | the end of the heading stored as law | the whole heading, with "by responsible persons" |

The pages of 383-36 and 383-38 print a second version below the first, for April 1, 2027 onward. It is
on the saved page and in no row. It needs a row of its own before April 1, 2027. 383-38's cross
reference and case note stand below the later version, so they leave the row with it.

## South Carolina: three rows

- **S.C. Code 41-27-760 and 41-35-760** are the last sections on their pages. Their stored text went on
  into the site's footer, and now ends with their history line.
- **S.C. Code 41-27-640** was stored as repealed. Its page prints the law, which says what happens if a
  federal law "is repealed by an act of Congress". The South Carolina reader still calls it repealed,
  because its opening lines mention a repeal. So the script declares this one section in force and
  takes the status away. It stops if the page no longer prints the law there.

The reader's rule has an issue of its own. Until it is fixed, S.C. Code 12-6-515 stays marked as repealed
in every scope that holds chapter 12-6, although its page prints the law.

## The text was checked once against the saved pages

On 23 December 2026 each changed row was compared with its section on the saved page as one whole
string: the heading, the text, the history and the notes, in the page's order. A run of blanks and line
ends counts as one blank, and so does the edge of a paragraph. Rows store a heading without its last
period. Nothing else was evened out. The check used none of the reader's code. It isn't kept in the
repository, because the scopes don't change.

| Scope | Rows compared | Equal | Characters |
| --- | ---: | ---: | ---: |
| Hawaii | 138 | 138 | 311,023 |
| South Carolina | 3 | 3 | 5,345 |

The rows' headings and texts don't hold everything that these pages print. Left out are the section
numbers, six part headings above Hawaii sections (five of them are in the rows' metadata), and the
later versions of 383-36 and 383-38.

The Hawaii statuses were also compared once with the publisher's contents pages for both chapters. They
agree: 34 repealed sections in chapter 235, and three repealed and one renumbered in chapter 383. The
page of 235-56 gives one notice for 235-57 too, so 235-57 has no row of its own.

## The two Hawaii successors of the first note

`us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-23-section-text` and the one
with chapter 346 were built before the reader kept the printed text. Their statuses are right, and their
first paragraphs have the fault above. No release selects them. **Don't select them.** The script no
longer has an entry for them, because the corrected reader gives other rows than the stored ones.

## Encoded rules

`us-hi/policies/income_tax/resident_core_liability_pipeline.yaml` in rulespec-us cites six sections that
change: 235-2.3, 235-2.4, 235-4, 235-7, 235-55.75 and 235-91.5. Its quotes have to be checked against the
new text before a release with this scope is pinned.

## Rebuild

```
python -m scripts.repro.hi_sc_section_text_successors --scope us-hi/<predecessor version>
python -m scripts.repro.hi_sc_section_text_successors --scope us-sc/<predecessor version>
```

The script declares each changed row with a hash of its result, and holds one hash for the 130 rows. Any
other row, field or result stops it. `tests/test_hi_sc_section_text_successors.py` builds all four of its
scopes again and compares every file with the lock.
