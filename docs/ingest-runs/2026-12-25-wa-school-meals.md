# 2026-12-25: chapter 28A.235 of the Revised Code of Washington

This run stores the chapter on food services of the common school provisions, whole. Scope:
`us-wa/statute/2026-12-25-wa-legislature-rcw-28a-235`, 38 rows: title 28A, the chapter and 36 sections.

Source: three pages of app.leg.wa.gov (the list of titles, the list of chapters of title 28A and the whole
chapter), downloaded on December 25, 2026 (UTC). The list of titles prints
"Last update: December 9, 2026", and `expression_date` is that day. The newest law in the chapter's histories is chapter 314 of
the laws of 2025.

`scripts/repro/us_wa_rcw_28a_235.py` runs the reader `extract-washington-rcw` on the saved pages. The
reader puts the chapter's number into the scope's name, and a release selector refuses the capital letter
of 28A, so the script gives the scope its name.

The histories and the notes of a section are in its row's metadata. The chapter's list of sections and
its note on food donation (chapter 69.80 RCW) aren't in the rows.
