# 2026-12-23: Hawaii chapters 235 and 383, South Carolina chapters 12-6, 41-27 and 41-35

[The first note of the day](./2026-12-23-hi-sc-section-text-successors.md) left two scopes open,
because not all of their files had been fetched: 131 of 304 were missing for Hawaii, and all for South
Carolina. This note covers them. Both are in `us-rulespec-2026-12-20-ui-hhapi`, the release that
rulespec-us pins. A third scope, for S.C. Code chapter 12-6, corrects a status that the first note
missed.

## Scopes

| Predecessor | Rows | Changed |
| --- | ---: | ---: |
| `us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-20-ui-hhapi-consolidated` | 292 | 138 |
| `us-sc/statute/2026-12-20-ui-statute-sc-consolidated` | 113 | 3 |
| `us-sc/statute/2026-09-27-sc-act110-with-12-6-520-us-sc-title-12-chapter-6` | 159 | 2 |

The first two successors have their predecessor's name with `-r2026-12-23-section-text` at the end.
The third ends with `-r2026-12-23-section-status`, because the first note already used the other name.
All three were built offline from the pages that the predecessors keep.

## Hawaii: the first paragraph of a section

The Hawaii reader compares section headings in a simplified form. Until now it stored the rest of
that form as law (axiom-corpus issue 1122). So the first paragraph and the heading of a section
could lose an "and" after a comma, brackets, dashes and double section signs, and history in the
same paragraph was stored as law. It also put a blank wherever markup divides a line.

The successor has the printed text back:

- 95 times ", and " in the text of 66 sections, and once in each of seven headings;
- the session-law history out of the text of 89 sections and into their source history;
- brackets in seven sections, such as those around "Section effective until March 31, 2027.";
- a missing "and" or section sign in the source history of 235-2, 235-56 and 235-110.4;
- the publisher's spacing in the source notes of 235-2.4, 235-12.5, 235-55.75 and 235-110.9;
- the end of a heading where the page puts it: 235-105's heading goes on in a second bold run,
  "by responsible persons.", which was stored as law, and 383-73's text opened with the heading's
  period.

These counts include 383-36 and 383-38, measured against the version that stays (see below).

The list of sections that a row refers to is read from its heading, text and notes, so it changes in
74 rows. 71 of them lose section numbers that were read from the history. 235-20.5, 383-68 and
383-122 gain one that their text names.

130 rows change only in these ways. The script holds one hash of all their results, so any other
heading, text, status, reference, history or note stops the build, and so does a row more or less. It
doesn't judge what those rows may differ in. The tests do that, on the stored rows.

## Hawaii: rows that change in another way

| Section | Stored | Corrected |
| --- | --- | --- |
| HRS 235-4, 235-110.91, 235-110.93 | repealed | in force, as in the first note |
| HRS 383-127 | renumbered | in force |
| HRS 383-167 | repealed | in force. The section is about a repeal of federal law |
| HRS 383-36 and 383-38 | two versions in one text | the version in force until March 31, 2027 |

The script holds a hash of each of these rows, and of 235-105, as they come out. It stops if a page
gives anything else.

The pages of 383-36 and 383-38 print a second version below the first, for April 1, 2027 onward.
The reader ends a section at the next section heading, so the later version is on the saved page and
in no row. It needs a row of its own before April 1, 2027.

383-38's cross reference and case note stand below the later version, so they leave the row with it:
"Appeals and hearings, see chapter 91." and "Requirement concerning place of filing is jurisdictional.
67 H. 39, 675 P.2d 777 (1984)." They belong in the later version's row.

Every status now equals the publisher's contents pages for both chapters: 34 repealed sections in
chapter 235, and three repealed and one renumbered in chapter 383. Repealed sections that share a
notice have one row, under the section that their page is filed under. So 235-57, which the contents
page lists by itself, is covered by the row of 235-56, whose page prints "§§235-56, 235-56.5, and
235-57 REPEALED." That was so before.

## South Carolina

The South Carolina reader took the word "repealed" from the heading or the first three lines of a
section's text, as the Hawaii reader once did. A status now comes from the heading, or from a text
that is nothing but the notice: "Repealed, June 30, 2023." or "Repealed by 2016 Act No. 270, SECTION
7.", also above history or an editor's note. Two sections were stored as repealed, and their pages print law:

| Section | What the page prints |
| --- | --- |
| S.C. Code 41-27-640 | The law text. It says what happens if a federal law "is repealed by an act of Congress". |
| S.C. Code 12-6-515 | "Section repealed upon contingency. See, Editor's Note." and then the law text |

2022 Act No. 228 repeals 12-6-515 from the first tax year in which 12-6-510(B) is "fully phased-in and
the top marginal rate equals six percent". The row has no status now, because the page still prints the
section. Whether that condition has been met is a question for whoever encodes it.

S.C. Code 41-27-760, 41-35-760 and 12-6-5600 are the last sections on their pages. Their stored text
went on into the site's footer, and now ends with their history line. No other row changes.

**Don't select** the first note's successor for chapter 12-6, whose name ends with `-section-text`. It
has the right text for 12-6-5600 and the wrong status for 12-6-515. No release selects it.

## The two Hawaii successors of the first note

`us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-23-section-text` and the one
with chapter 346 were built before the reader kept the printed text. Their statuses are right, and
their first paragraphs have the fault above. No release selects them. **Don't select them.** The
rebuild script no longer has an entry for them: with the corrected reader it would give other rows than
the ones that are stored.

## Encoded rules

The rule files for 235-54, 235-55.6, 235-55.7 and 235-55.85 read their text from
`us-hi/statute/2026-07-13-recovery`, which another reader stored. That text doesn't change.

`us-hi/policies/income_tax/resident_core_liability_pipeline.yaml` in rulespec-us cites six sections
that do change: 235-2.3, 235-2.4, 235-4, 235-7, 235-55.75 and 235-91.5. Its quotes have to be checked
against the new text before a release with this scope is pinned.

## Rebuild

```
python -m scripts.repro.hi_sc_section_text_successors --scope us-hi/<predecessor version>
python -m scripts.repro.hi_sc_section_text_successors --scope us-sc/<predecessor version>
```

## Checks

`tests/test_hi_sc_section_text_successors.py` reads the stored rows:

- It compares every old and new row, field by field. In a Hawaii row every line keeps its words, with
  each blank between two letters or digits. No "and" after a comma, bracket, section sign or dash that
  the old row had is gone. Ten sections lose blanks beside a mark, as in "section ." or "member ' s",
  and the test names them.
- The history that left a text is a session-law citation, such as "[L 1957, c 1, §1]".
- It counts what the list above says came back.
- It looks for every stored heading, line, history line and note on the saved page with an HTML reader
  of its own: below the line before it, and for South Carolina inside the section. Runs of blanks count
  as one, and a table row's cells are stored with a bar between them. It covers
  the three scopes of this note and the chapter 59-2 scope of the first one. Six rows of chapter 12-6 are left out: they combine the page with 2026 Act 110,
  and they are the predecessor's own.

Other tests build a small scope from a sample page. They change a word, a blank, the heading, the
history or a note of the page, one at a time, and the build stops each time.
