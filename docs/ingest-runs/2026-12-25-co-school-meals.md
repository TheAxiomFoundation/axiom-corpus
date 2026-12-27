# 2026-12-25: Colorado article 22-82.9 and Senate Bill 25B-003

| Scope (`us-co/statute/`) | Rows | Document |
| --- | ---: | --- |
| `2026-12-25-co-olls-crs-title-22` | 27 | Colorado Revised Statutes 2026, title 22, article 82.9 whole |
| `2026-12-25-co-general-assembly-school-meals` | 6 | Senate Bill 25B-003, chapter 2 of the First Extraordinary Session of 2025, approved August 26, 2025, 5 pages |

## The code

Source: the title file of the Office of Legislative Legal Services, olls.info, downloaded on December 25,
2026 (UTC): 9,386,929 bytes, SHA256 `8df9492e24d115427e01348e8ef5a09032d960b6b821e6a98cd6619415abfda8`.
The file prints "Colorado Revised Statutes 2026" and no day. `expression_date` is the day of the download,
and the row of the title says so. The server gives October 2, 2026 as the file's last change.

The scope keeps the whole title file and has the rows of article 82.9: 26 sections. The article's text
includes laws of the 2026 session (House Bills 26-1350 and 26-1351, Senate Bill 26-023).
`us_co_crs_2026_title_22.py --all-articles` reads the other 123 articles too, 1,434 rows in all. They were
counted and not compared with the file, so they stay out for now.

The adapter `colorado-revised-statutes` finds no section in the 2026 files, which are written with
Microsoft Word (see `2026-10-06-w6-health.md`). The script `scripts/repro/us_co_crs_2026_title_22.py`
gives the adapter the markup that it knows, in memory. It changes no word. The scope leaves out the row
`us-co/statute`, because the scope of titles 10 and 39 holds it.

The adapter has no row for an article. So the article's name, its list of sections and the editor's note
to part 2 (the vote on Proposition FF and its effective date, December 27, 2022) aren't in the rows.

## The session law

Source: the PDF from content.leg.colorado.gov, downloaded on December 25, 2026 (UTC). `expression_date` is
the day of approval.

The PDF draws the bars of struck words as filled shapes, which the reader of official documents doesn't
see. `scripts/repro/us_co_sb25b_003_session_law.py` hands them to the reader, and the rows mark 13 struck
passages as `[-struck-]`. Colorado prints new words of a statute in capitals, and the rows keep those.
The new references (3)(a)(VI) to (VIII) on page 5 are in bold italics in the print and have no mark.
