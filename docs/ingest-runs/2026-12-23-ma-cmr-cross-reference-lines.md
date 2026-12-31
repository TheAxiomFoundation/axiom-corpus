# Massachusetts SNAP rules: lines that begin with "106 CMR"

Date: 2026-12-23 (America/New_York). Branch `claude/ma-cmr-cross-reference-lines`, cut from `main` 9f42147c0.

`us-ma/regulation/2026-07-24-ma-dta-regulations-snap-current-union` has 260 `block-1` rows that come from the Mass.gov
files of 106 CMR 360 to 367. In 48 of them one or more printed lines are missing.

## Cause

The files print the page header "106 CMR: DEPARTMENT OF TRANSITIONAL ASSISTANCE". The extraction of 2026-05-28 dropped
every line that begins with "106 CMR", so a body line that begins with a cross-reference was lost too. The settings of
that run are not in this repository. The cause is proved by the text: with that rule the retained files give all 260
stored bodies exactly.

The reader code is correct. Later manifests for these chapters name the page headers one by one and do not have this
fault.

## Scope

`us-ma/regulation/2026-07-24-ma-dta-regulations-snap-current-union-r2026-12-23-cross-reference-lines`: 591 rows, coverage
complete.

`python -m scripts.repro.ma_dta_cross_reference_lines_successor` builds it from the retained files of its predecessor.
Nothing was downloaded. Row identities and citation paths do not change.

Changed rows (each `/block-1`), by chapter:

| chapter | sections |
| --- | --- |
| 360 | 220, 950 |
| 361 | 190, 200, 210, 230, 650, 700, 960 |
| 362 | 050, 100, 220, 310, 320, 340, 500 |
| 363 | 000, 130, 140, 150, 210, 220, 230 |
| 364 | 340, 370, 410, 500, 550, 910, 990 |
| 365 | 170, 180, 190, 420, 520, 550, 630, 970 |
| 366 | 110, 120, 210, 620, 910, 920 |
| 367 | 490, 500, 925, 950 |

## Checks

- The 48 bodies are the only fields that change, apart from `version` and `source_path`. Each keeps all old words in order.
- Every printed line that begins with "106 CMR" and is not a page header is in a new body. There are two
  exceptions: the chapter title line on page 1 of each file, and the first line of 106 CMR 365.030. That section has no `block-1` row. Its text is in the row `us-ma/regulation/106-cmr/365/030`, which
  comes from the newer file.
- No text of a rule file on rulespec-us `main` 5a61bc42e that matched one of the 48 old bodies stops matching the new one.

## Limits

These rows are the older of two renditions. The parent row of each section comes from a file of 2026-07-17 and already
has the words. Sections 361.050 and 365.030 still have no `block-1` row, as before.

The new scope keeps these older faults of the predecessor:

- 106 CMR 364.360 has no row. Its printed heading has no colon, so its text is in 364/350 and `364/350/block-1`.
- `365/650/block-1` lacks its "(A)" label.
- About 15 block rows, `362/050/block-1` among them, have two words joined that the file prints apart.
- The formula in 366/620 is read across its columns, so its words are mixed.
- 361/370, 362/110 and 367/025 hold a page line such as "362.370: continued".

No release selector uses this scope yet. 43 selectors use its predecessor.
