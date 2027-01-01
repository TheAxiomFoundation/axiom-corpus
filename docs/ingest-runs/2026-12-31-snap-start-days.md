# 2026-12-31: start days in SNAP documents

`metadata.effective_start` and `metadata.effective_date` say from when a text applies. An encoder reads them that way.
Two scripts write new versions of 33 scopes with that in mind. Neither changes a text, an address or a source file, and
nothing was fetched again.

## SNAP documents of the States and of USDA: only stated start days

`scripts/repro/us_snap_unstated_start_days.py`, 31 scopes. Their new versions end in `-r2026-12-31-stated-start-days`;
`docs/ingest-runs/2027-01-03-snap-start-days-release.md` lists them.

**What a start day means.** Since that day all words of the row apply as they stand. So a page whose last change is dated
October 1, 2026 starts on October 1, 2026, though most of its words are older.

**The rule.** A start day stands only where the row's own text, or a State document about that text, says from when it
applies. The date in the head of a transmittal is its day of issue, and a date beside a change number doesn't say what it
is. Such a date counts only if the transmittal, bulletin or change notice says from when the change applies: Alaska's
issue 2026-03 is dated September 1, 2026, and its yearly amounts "take effect October 1, 2026". A list of what was "in
effect as of" a day names the day of looking, and "effective upon receipt" doesn't make the day of a revision a start.

**Where no source states a day,** the row has no `effective_start` and none of the notes that explain one
(`expression_date_note`, `start_day_basis`, `start_day_not_printed`, `start_day_printed_in`). `edition` still names the
edition. `expression_date` stays. It is the day of the edition or of the copy, and without an `expression_date_kind` it
states no start.

**Rows that have a start day, and what states it**

| Document | Rows | What states the day |
| --- | --- | --- |
| Alaska, 602-2 and 605-6 | all | Issue 2026-03, as above, names both sections for the new resource limit. |
| Alaska, 602-4(E) by part | part 6 | Issue 2026-03, as above, for the $206. |
| Alaska, Addendum 4 by section | all | "EFFECTIVE OCTOBER 1, 2026 through SEPTEMBER 30, 2027" |
| Alaska, Addendum 2 | all | "November 1, 2026 through October 31, 2027" |
| Connecticut, income and benefit chart | all | "This is the official guidance as of October 1, 2026." |
| Illinois, WAG pages 16119, 16140 and 16170 | all | Manual Release #26.26 lists them and says "These changes are effective with October 2026 issuances". |
| Illinois, Manual Release #26.26 (180098) | all | The same sentence. |
| Illinois, WAG page 21738 | all | "Effective 10/01/2026 through 09/30/2027" |
| Indiana, chapters 3000 and 3400 | 3010.05.00, 3025.10.00, 3025.15.00, 3025.15.05, 3050.05.00, 3445.40.00 | The section prints October 1, 2026 for its amounts. |
| Indiana, chapter 3000 | 3010.05.05 | The State's list of changes: "Updated income standards effective 10/1/26". |
| Indiana, chapter 3000 | 3005.10.00 | "As of 7/1/2022:" at the head of all its text, so July 1, 2022. |
| Indiana, chapter 3000 | 3050.10.00 | "EFFECTIVE 7/1/2025" over both of its charts, so July 1, 2025. |
| Michigan, RFT 255 | all | "Effective October 1, 2026" |
| North Carolina, MA-3236 | all | "Effective 12/01/2023" at the head of page 1 |
| Oregon, order 26-107 | pages 1 to 7 | "Made, entered, and effective Apr 01 2026" |
| South Carolina, Volume 73 | pages 23, 24, 128, 158, 179, 180, 182, 202, 207 to 209 | The change log on pages 444 and 445: "effective October 1, 2026", for the section on the page. |
| USDA, memo on the amounts for fiscal year 2026 | all | "the COLAs are effective as of October 1, 2025" |
| USDA, utility allowances for fiscal year 2026 | all | "Effective October 1, 2025 - September 30, 2026" |
| Vermont, 2500 | all | "Release # 25-5 Effective Date: 11/01/2025" |
| West Virginia, 4.4.2.C.1 and 4.4.3.C | the two parts | The manual's list of changes names them with November 1 and October 1, 2026. |
| West Virginia, chapter 4, Appendix A | all | The same list: "10/1/26", for the SNAP columns. |
| West Virginia, chapter 4, Appendix B | all but the column heads | The same list: "10/1/26", for the deductions and allowances. |
| West Virginia, SNAP page | the income limits | The same list, for the same limits in Appendix A. |
| Wyoming, Table I | all | "October 1, 2026 – September 30, 2027" |
| Wyoming, 800 Asset limits | all | "(Effective 10/1/2026)" |

"All" includes the row that stands for the whole document.

- Indiana's 3005.05.00 and 3020.00.00 print two starts each and have no day. The text has both.
- Alaska's 602-4(E) as one page has no day either. Issue 2026-04, which changed its words, names no start, and the $206
  started on October 1, 2026.
- South Carolina's log gives no day for what changed on pages 181, 206 and 219.
- Michigan's bulletin BPB 2026-032 says "EFFECTIVE November 1, 2026." and dates the change that it names for BEM 213 and
  BEM 556, the amount of $4,750, October 1, 2026. It gives no single day for their pages.
- Michigan's BEM 554 prints "BPB 2026-025 10-1-2026", and North Carolina's FNS sections 210, 220, 240, 260, 360, 500 and 600
  print a change number with a day. North Carolina calls the day in its change notices "the revised date" (FNS 100). The
  bulletin and the change notices themselves aren't in the corpus.
- Oklahoma's Appendix C-3-A prints "10/1/2026" at its foot and doesn't say what the day is.
- USDA's lists of time limit waivers show the waivers "in effect as of" October 1, 2025, January 1, 2026 and March 1, 2026.
- North Carolina's MA-3235 prints "REVISED 12/18/18". The State's change notice 12-18 applies it to cases from January 1,
  2019; the rows quote it in `caveat`. MA-3240 and MA-3306 print "REVISED 01/05/2026" and "REVISED 1/18/2023", and their
  change notices are effective "upon receipt".
- The rules attached to Oregon's order 26-107 start "upon filing with the Secretary of State".

**New source lists:** `tests/test_us_start_days_are_quoted.py` refuses `effective_start` in a new U.S. list unless
`effective_basis` quotes words that state it.

## 66 rows get a day

`scripts/repro/us_snap_start_days_2027_01.py`: 61 rows of 7 CFR part 273 and five of 7 U.S.C. 2014, 2015 and 2017.
`effective_date` has the day and `effective_basis` its source.

- **From the Federal Register:** 273.2(j)(2)(i), (ii), (v), (vii) and (viii), 273.3, 273.5, 273.5(a) and (b), 273.6,
  273.6(a) to (c), (f) and (g), 273.7(a)(1), 273.8, 273.9(d)(1), 273.9(d)(6)(ii), 273.10, 273.10(d)(6), 273.10(f) and
  273.24. A whole section has the day of its newest words. Most of it is older.
- **Lower limits:** the days February 1, 1992, January 1, 1997, January 1, 2017 and July 14, 2020, and May 8, 2017 on
  273.9(d)(6)(i). The same words stood at the latest on that day; the basis says so.
- **273.8(a):** all annual editions from 1997 to 2026 have the same text.
- **273.8:** the day is that of the rule. The editorial note at the end got its present web address later.
- **273.9(a):** one spelling was corrected. eCFR's list of changes in part 273 gives September 26, 2023; the editions of
  January 1, 2023 and 2024 have the old and the new spelling.
- **Title 7:** the amendment notes of the House's file, which the script checks before it writes. 2014(a) and 2015(o)(3)
  start on the day of enactment, because the acts name no other day for the change.

Checked for all 61 rows of part 273: from 2017 on, every annual edition of govinfo that follows the day has their words.

**Without a day for now:** the whole sections 273.7 and 273.9, 273.7(b)(1), the whole sections 2014 and 2015 of title 7,
and 2012(u)(1) and (2). They follow in a later release.
