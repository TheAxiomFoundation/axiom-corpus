# Colorado Revised Statutes 2026, title 26

Date: 2026-12-25. Scope: `us-co/statute/2026-12-25-olls-crs-title-26` (624 rows). New documents only.

## Source

| Document | Address | Printed edition | Date of the text | Last-Modified | Bytes | SHA-256 |
| --- | --- | --- | --- | --- | ---: | --- |
| Title 26, Human Services Code | https://olls.info/crs/crs2026-title-26.htm | Colorado Revised Statutes 2026 | 2026-12-25, the day of the download; the file prints no day | 2026-10-02 | 3,413,545 | `1bd63ca7d72edf6bd8c2965ebd461570fded37aa6e1e11b82ac12abd08c66f4e` |

Downloaded 2026-12-25 02:55 UTC with a plain client named axiom-corpus. HTTP 200. Nothing was refused.

## Rows

- `us-co/statute/26`: the document. `/title-26`: the list of articles.
- `/article-2` and 47 more: the article's name and its parts.
- `/26-2-111` and 573 more: the sections, at the paths that title 39 uses. A range of repealed sections stands at its first
  number, and its heading goes on with the last one ("to 26-3-114. (Repealed)").
- A section's row ends with its "Source:" line and the editor's notes and cross references that follow it.

## What the rows leave out

- **Case annotations.** 57 boxes headed ANNOTATION, 188 paragraphs. They aren't statute; the rows of title 39 leave them out too.
- **The list of sections before each article** (561 lines). It repeats the section headings.

Every other letter of the file stands in the rows once and in order: 1,422,193 letters and signs, compared without spaces.

## Good to know

- The heading of a part stands at the end of the row before it ("PART 2, PROGRAMS ADMINISTERED BY THE DEPARTMENT" ends
  26-1-144), with the cross references printed under that heading.
- 26-11-105 (2) isn't in force yet. Its row carries the State's note "Subsection (2) is effective January 1, 2027."
- The adapter `colorado-revised-statutes` can't read the 2026 files: it looks for `<strong>`, and they have `<b>`. So this scope
  uses `extract-official-documents` with labeled sections.
- The adapter would also write a row `us-co/statute`, which the release holds already.
