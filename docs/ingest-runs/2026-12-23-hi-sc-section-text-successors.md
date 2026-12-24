# 2026-12-23: Hawaii and South Carolina rows that were stored wrongly

Seven stored statute rows don't say what their saved pages say. Two faults in the page readers
caused it:

- **Status (axiom-corpus issue 1111).** The Hawaii reader took the words "repealed" and
  "renumbered" from anywhere in a section, so a section in force that only mentions a repeal was
  stored as repealed. A status now comes from the section's own heading, or from a text that is
  nothing but the notice.
- **Where a section starts and ends (pull request 1105, merged earlier).** HRS 346-51 was read from
  an old notice that its page prints above the section in force. Two South Carolina sections, each
  the last on its page, went on into the site's footer.

The scopes below hold the corrected rows. They were built offline from the pages that the old
scopes keep. Nothing was fetched.

## Scopes

Each successor has its predecessor's name with `-r2026-12-23-section-text` at the end.

| Predecessor | Rows | Changed | Newest releases that select the predecessor |
| --- | ---: | ---: | --- |
| `us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235` | 156 | 3 | `us-rulespec-2026-12-23-trust-income-tax-sections`, `us-rulespec-2026-10-29-ecfr-section-text` |
| `us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-10-07-chapter-346-consolidated` | 435 | 5 | `us-rulespec-2026-10-13-w7-bundle-gaps-union` |
| `us-sc/statute/2026-09-27-sc-act110-with-12-6-520-us-sc-title-12-chapter-6` | 159 | 1 | `us-rulespec-2026-12-24-trust-income-tax-sources` and every other `us-rulespec` release since 2026-10-16 |
| `us-sc/statute/2026-10-06-w6-income-tax-statute-sc-us-sc-title-59-chapter-2` | 19 | 1 | `us-rulespec-2026-10-13-w7-bundle-gaps-union` |

**Don't select the two Hawaii scopes.** [The second note of the day](./2026-12-23-hi-ui-section-text-successors.md)
says why: they lack words in the first paragraph of many sections. No release selects them.

A release that takes one of the South Carolina scopes replaces the predecessor with it. The scope for
chapter 12-6 still marks 12-6-515 as repealed, as its predecessor does. The page prints that section's
law. The South Carolina reader's rule for this has an issue of its own. No selector is cut here.

`us-hi/statute/2026-07-03-hi-hrs-us-hi-chapter-346` holds the same two wrong rows of chapter 346.
Only two foundation releases of July 2026 select it, so it gets no successor.

## What is still open

**Both scopes below are done since.** [The second note of the day](./2026-12-23-hi-ui-section-text-successors.md)
covers them. It also says why the two Hawaii successors of this note must not be selected. The rest of
this section is as it was written.

The newest releases (`us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources` and
`us-rulespec-2026-12-24-trust-income-tax-sources`) hold chapters 235 and 383 in one scope,
`us-hi/statute/2026-07-16-pit-east-us-hi-volume-04-chapter-235-r2026-12-20-ui-hhapi-consolidated`.
The same scope is in `us-rulespec-2026-12-20-ui-hhapi`, which rulespec-us pins since 23 December 2026,
so rulespec-us still reads the three wrong rows of chapter 235.

Its successor is not built. 131 of its 304 files were not fetched for this run: its rows, inventory
and coverage, and the pages of chapter 383. The script has an entry for it. Chapter 383 was stored
by the same reader, so it can have wrong statuses too. If so, the build stops and lists them. Each
one then has to be checked against its page and declared in the script.

They also select `us-sc/statute/2026-12-20-ui-statute-sc-consolidated`, with S.C. Code chapters
41-27 and 41-35. It was stored by the same reader as the two South Carolina scopes above, so the last
section of each chapter can end with the site's footer too. None of its files was fetched for this
run, so it was not compared.

## Every row that changes

All 419 stored sections of chapters 235 and 346 (154 and 265) were read again and compared with
their stored rows, field by field. These differ:

| Section | Stored | Corrected | What the page prints |
| --- | --- | --- | --- |
| HRS 235-4 | repealed | in force | The law text, and the note "Chapter 416 referred to in text is repealed." |
| HRS 235-110.91 | repealed | in force | "[Section repealed January 1, 2030. L 2024, c 139, §2.]" and then the law text. The repeal is still to come. |
| HRS 235-110.93 | repealed | in force | Law text that starts the credit after the credit under section 235-110.46 "is repealed, exhausted, or expired" |
| HRS 346-153 | repealed | in force | The law text, and the note "Section 92-51 referred to in text is repealed." |
| HRS 346-51 | repealed, heading "OLD REPEALED", no text | in force, heading "Public assistance and child welfare services administered by department", 489 characters of text | The notice "§§346-51 to 346-62 [OLD] REPEALED." and, below it, the section |
| S.C. Code 12-6-5600 | 988 characters | 746 characters | The text, its history line and the site's footer |
| S.C. Code 59-2-160 | 454 characters | 212 characters | The text, its history line and the site's footer |

For 346-51 the reference to 346-53 is new, and the source history holds the old notice alone. The
section's text had been filed there.

No other Hawaii section changes. The statuses were also checked against the publisher's own contents
pages: the 34 rows in chapter 235 and the 32 in chapter 346 that stay repealed are the ones whose
entries say "Repealed" there. No page of either chapter prints a renumbering notice, so that part of
the rule is tested with made-up pages only.

## What stays the same

Every other row keeps its text, heading, status, order and the path of its source file below the
scope. Changed rows keep that path too. The saved pages are copied byte for byte. Only the version
changes, and the ids that are made from it.

Chapter 235's pages also give 235-54, 235-55.6, 235-55.7 and 235-55.85. The old scopes leave those
out because `us-hi/statute/2026-07-13-recovery` holds them, and releases select both scopes. The
successors leave them out as well.

No citation path is new, so no family of the citation-path grammar ratchet rises.

## Rebuild

`scripts/repro/hi_sc_section_text_successors.py` checks each predecessor's files against its lock,
reads its pages again, and stops if any row differs in more or less than the script declares for it.
Today it rebuilds the two South Carolina scopes above. It has no entry for the two Hawaii scopes any more.

```
python -m scripts.repro.hi_sc_section_text_successors --scope us-sc/<predecessor version>
```

## Checks

`tests/test_hawaii_section_status.py` tests the status rule on the printed forms.
`tests/test_hi_sc_section_text_successors.py` compares every old and new row of the two South Carolina
scopes and allows only the corrections above. It tests on a small example that the build stops at any
other difference. The tests of the two Hawaii scopes went with their entries in the script.
