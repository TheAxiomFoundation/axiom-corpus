# HUD: notice PIH 2026-15 and the fair market rents of fiscal year 2026

Date: 2026-12-25. Scope: `us/guidance/2026-12-25-hud-rents` (15 rows). New documents only.

## Sources

| Document | Address | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | ---: | --- |
| Notice PIH 2026-15 | https://www.hud.gov/sites/default/files/hudclips/documents/PIH-2026-15.pdf | Issued: May 14, 2026 | 2026-05-14, the day of issue | 2026-12-04 | 112,938 | `3bcaaae5c61ac7ec14129ff6d8251febeb565b959e2d57a2c66bd006d35c964c` |
| Fair market rents, HUD open data | https://hudgis-hud.opendata.arcgis.com/api/download/v1/items/12d2516901f947b5bb4da4e780e35f07/csv?layers=0 | FY2026: Oct. 1 - Sept. 30 | 2025-10-01 to 2026-09-30 | 2026-06-26 | 271,901 | `40c5c1c10ceb809de7e23d137864a4ce631a6c546fed4bc8c51a93a9990bd09d` |

Downloaded 2026-12-25 03:04 and 03:06 UTC with a plain client named axiom-corpus. HTTP 200. Nothing was refused.

The rent file names no year. HUD prints "Date of Coverage: FY2026 : Oct. 1 - Sept. 30" in its description of the data set
(https://www.arcgis.com/sharing/rest/content/items/12d2516901f947b5bb4da4e780e35f07?f=json) and changed the data last on
September 30, 2025.

## Rows

- `us/guidance/hud/pih/2026-15/page-1` to `/page-12`: 4,184 words, page by page the same as in a second reading with another program.
- `us/guidance/hud/fair-market-rents/fy2026/table`: 2,622 areas, each with its rents for 0 to 4 bedrooms and HUD's area code.
  Every area and number was read back from the row and is the same as in the file, but for spaces inside names.

## Good to know

- Page 6 of the notice joins a footnote mark to a number: "43163" is error 4316 with note 3.
- The rent table comes out as one long line. Each area starts with its line number in the file and ends with its code
  (`Topeka, KS MSA | 792 | 820 | 1057 | 1392 | 1411 | METRO45820M45820`), so no rent runs into the next number.
- The table is by HUD area, not by county, and has no rents for more than four bedrooms. Three columns of the file aren't in
  the row: OBJECTID, Shape__Area and Shape__Length, the map's own numbers.
- These are last year's rents. The rents of fiscal year 2027 aren't in this service yet.
