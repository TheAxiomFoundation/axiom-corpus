# 2026-12-26: IRS Announcement 2026-2, the tax on petroleum in 2026

Scope: `us/guidance/2026-12-26-irs-announcement-2026-2`, 5 rows, 4 of them with text. Manifest:
`manifests/us-irs-announcement-2026-2.yaml`.

Rev. Proc. 2025-32, section 4.45, prints $0.27 a barrel for the tax under 26 U.S.C. 4611 in 2026. That is the
sum of two rates, $0.18 and $0.09. The second one ended on December 31, 2025 (26 U.S.C. 4611(f)(2)), so the
announcement gives **$0.18 a barrel for calendar year 2026**. Both rows stay as printed. A rule for 2026 cites
`us/guidance/irs/announcement-2026-2/section-2`, not section 4.45.

## Source

<https://www.irs.gov/pub/irs-drop/a-26-02.pdf>, one page, 58,969 bytes, SHA-256
`d943fa877932bf10208d6e23af59972c229cb9b8d9411a5c895d717b765749a8`. Read on December 27, 2026 (UTC), HTTP 200.

The announcement is also printed in Internal Revenue Bulletin 2026-05 of January 26, 2026, page 447
(<https://www.irs.gov/irb/2026-05_IRB>), as "Announcement 2026-02". The text there is the same but for one word in
the last line, "toll-free number" for "toll-free call".

## Rows

- `introduction` is the sentence before section 1, which has no heading. `section-1`, `section-2` and `section-3`
  follow the printed sections, with their headings.
- **The number** is the one that the PDF prints, 2026-2.
- **Labels** have the printed number of the section: "Announcement 2026-2, section 1". The reader would give the
  running number of the row; the script replaces it.
- **Start day:** January 1, 2026, because section 2 gives the rate for calendar year 2026.
- **Left out:** "PART IV — Items of General Interest", the title and the number above the first sentence. The document's
  row has the title and the number.

The announcement says that the rate holds for the whole year "unless § 4611(f)(2) is amended". The House's
classification tables list no change of section 4611 by a law of the 119th Congress (read on December 26, 2026, up to
Public Law 119-163).

## Check

All 315 words of the rows are those of the PDF, in the same order, and the rows agree with a picture of the page. Two
builds gave the same files.

## Rebuild

```
python -m scripts.repro.us_irs_announcement_2026_2
```
