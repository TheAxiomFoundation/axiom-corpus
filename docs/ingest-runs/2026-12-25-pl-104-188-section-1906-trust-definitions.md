# 2026-12-25: since when 26 U.S.C. 643(a) has its current words

`us/statute/2026-12-25-pl-104-188-section-1906-trust-definitions` holds the change of 26 U.S.C. 643(a) by
Public Law 104-188 (Small Business Job Protection Act of 1996), in the act's own words. It has three rows:

| Path | What it holds | Target | Commencement | Row that prints the day |
| --- | --- | --- | --- | --- |
| `us/statute/public-law/104-188-section-1906/b` | adds paragraph (7) | `us/statute/26/643/a/7` | August 20, 1996 | `us/statute/public-law/104-188-approval` |
| `us/statute/public-law/104-188-section-1906/d/2` | "shall take effect on the date of the enactment of this Act" | `us/statute/26/643/a/7` | August 20, 1996 | `us/statute/public-law/104-188-approval` |
| `us/statute/public-law/104-188-approval` | "Approved August 20, 1996." | none | none | none |

## Why

`2026-12-19-trust-income-tax-title-26` holds the current text of 26 U.S.C. 643. It is the House's text through
December 17, 2026 and prints no day on which subsection (a) began. A rule made from it could only start on
December 17, 2026, so it gave no answer for the tax years before.

## What the day means

- Section 1906(b) of the act added paragraph (7), on regulations against abusive transactions. No later act
  changed subsection (a). So subsection (a) as a whole has had its current words since August 20, 1996.
- The act left paragraphs (1) to (6) and the closing sentences alone. They are older. So the rows name
  paragraph (7) and not the subsection, and a rule made from one of the older paragraphs alone gets no day here.
- Public Law 104-188 also added 643(h) and (i). The set says nothing about them.
- **These rows date 643(a) as one unit only, and a rule for the whole of section 643 mustn't take its start from
  them, because (i) changed in 2010 (Public Law 111-147, section 533).**

The amendment notes of the U.S. Code list every change. Subsection (a) is word for word the same in GPO's editions
of the U.S. Code through January 26, 1998, January 12, 2018, January 14, 2019, January 2, 2022 and January 5, 2023.

## The text

On its own GPO publishes the law as a text file and as a PDF. A USLM file exists only for the whole volume 110 of
the Statutes at Large, and it was not used. The text file was downloaded on
December 25, 2026 from `https://www.govinfo.gov/content/pkg/PLAW-104publ188/html/PLAW-104publ188.htm` (637,962 bytes,
sha256 `7243e95f2e782f0249b1f0d4c2d6638c4ce3d5120c4ef93db9678d74adab95db`). It prints no date of its own, so
`source_as_of` is the day of the download.

- A row leaves out its own number and heading. The new paragraph has a line of its own.
- The characters are the file's: ` `` ` and `''` for quotation marks and `--` for a dash. The quotation marks stay,
  because the row holds the act that amends.
- The page marks of the Statutes at Large (110 Stat. 1915, 1916 and 1930) and the margin note stand in the metadata.

The rows' paths stand beside `us/statute/public-law/104-188` and not below it, so that the whole act can be stored
there later. A scope may not name a parent that it doesn't hold. So the rows name none, and their metadata keeps the
act's path as `detached_parent_citation_path`.

## Rebuild

```
python -m scripts.repro.us_statute_pl_104_188_section_1906 --source PLAW-104publ188.htm --out FOLDER
```

The script doesn't replace a source file that the scope holds already.

`tests/test_us_statute_pl_104_188_section_1906.py` compares the text with GPO's file word for word, checks that the
row that is named prints the day, that the new paragraph is the one in the stored Code and that the other parts of
the section get no day, and builds the set again to the same bytes.
