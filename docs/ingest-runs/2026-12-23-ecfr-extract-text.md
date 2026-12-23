# eCFR sections that lost the lines of an EXTRACT block

Date: 2026-12-23 (America/New_York). Branch `claude/ecfr-extract-text`, cut from `main` 8cb726ce1.

A sweep compared the released rows with their retained sources. In four sections of 42 CFR
the row lacked the `FP-1` and `FP-2` lines of an `EXTRACT` block: formulas, the terms of the formulas, and lists of
laws. In 7 CFR 247.8 it lacked two `FP` lines of a form and the approval note after it. An older reader wrote the
rows. The reader on `main` keeps these lines, so no parser change is needed. Nothing was downloaded: each section is
read again from the XML file that its scope already holds.

| scope (key) | rows | changed bodies |
| --- | ---: | --- |
| `…title-42-part-435-r2026-12-23-ecfr-extract-text` (`42-435`) | 168 | 42 CFR 435.3 |
| `2026-07-13-recovery-…-ecfr-paragraphs-r2026-12-23-ecfr-extract-text` (`recovery-extract`) | 2,168 | 42 CFR 457.608, 457.618, 457.628; 7 CFR 247.8 |

`python -m scripts.repro.ecfr_273_section_text_successors --key KEY` builds each scope. The recipe is the one of the
[part 273 successors](2026-12-04-ecfr-273-paragraph-successors.md): keep every row, replace only the listed bodies,
and refuse any other change. The hash of the old and the new body is pinned for each section.

## Checks

- An independent reviewer compared both scopes with the XML by a separate parser and found no defect in the rows.
- Each new body is the old body with lines added. No word of the old body is gone or moved.
- No row below the five sections exists, so no paragraph row needs a new text.
- No rule in rulespec-us cites the five sections (`main` 5a61bc42e).

## The other eCFR scopes

- The rows of the released eCFR scopes hold 21 sections with an `EXTRACT` block (40 blocks). Two more of them lack
  text: 26 CFR 1.1014-0 (about 115 words of a list of headings) and 20 CFR 416.1337 (a table title of 5 words).
- 26 CFR 1.61-5 lacks one word, "(Signed)".
- 26 CFR 1.163-16 has a row without a body. The file of that row (2026-09-10) has only a placeholder for the section.
  A later file, in the sources of two December scopes, has the full text.
- Other differences are approval notes, authority notes, editorial notes, and captions or first rows of tables. They
  come from later corrections of the reader. They are not changed here, except the approval note of 7 CFR 247.8.

## Limits

- Draft #1115 has another successor of the same recovery scope (text dates). A release can hold only one of them. The
  one with the dates must be built again on this one before a release takes both changes.
- Both scopes are signed. They are not in R2 and in no release.
