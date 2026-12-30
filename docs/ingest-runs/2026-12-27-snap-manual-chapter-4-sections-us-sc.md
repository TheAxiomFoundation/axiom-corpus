# South Carolina: Chapter 4 of the SNAP policy manual, Volume 73, cut by section

Date: 2026-12-27. Scope: `us-sc/manual/2026-12-27-snap-manual-chapter-4-sections` (10 rows: 1 document without text, 9 with text). Pages that are held already, cut another way. No row is carried, and no held path changes.

**Why again.** `us-sc/manual/2026-12-26-snap-fy2027-state-documents` holds the document one row a page. Seven of the eight sections of Chapter 4 run over a page break, so no page row holds one of them whole: the list of 4.3 ends its page at (B), and 4.7 names its list on one page and prints it on the next. Here each numbered section is one row. The page rows stay as they are.

## Source

| Address | Downloaded | Bytes | SHA-256 |
| --- | --- | --: | --- |
| <https://dss.sc.gov/media/llodk0kb/snap-manual-volume-73.pdf> | 2026-12-26T17:14:02Z | 4,579,411 | `d5634662dd06a7c7e9ed4fd04ca0ab0a42b21a637818b532c7894d0e82604033` |

It is the file of `us-sc/manual/2026-12-26-snap-fy2027-state-documents`. It wasn't asked for again.

## Form

- `sections-2026-10` is another cut of the edition of October 2026, not another edition, so the mark isn't `edition-2026-10`, which the page rows have. The same was done for Texas (`us-tx/manual/2026-12-26-snap-handbook-sections`). The record for Git stands in `tests/fixtures/new_documents`, because the test of `new_editions` knows only marks named `edition-YYYY-MM`.
- The point of a section number is a hyphen in the path. `section_label` and the heading have the number as printed.
- The document is Chapter 4 alone, at `.../snap-policy-manual--sections-2026-10/chapter-4`. There is no row at `--sections-2026-10` itself, so another chapter can be stored beside this one later without touching it.
- The headings of 4.1 to 4.8 are printed in capitals with wide spaces between the letters. The file has no blanks there; our reader (MuPDF) adds one between two letters, as in the page rows. The headings are kept as the reader gives them. pdftotext, and the manual's own contents on page 5, have them without the blanks.
- Paragraphs and list items follow the gaps on the page. Where a page ends, no gap can be seen; there a new paragraph begins if the page before ended a sentence.
- `page_start` and `page_end` name the pages of each row.

## Rows

Under `us-sc/manual/dss/snap-policy-manual--sections-2026-10/chapter-4`:

| Row | Section | Pages | Characters | SHA-256 of the text |
| --- | --- | --- | --: | --- |
| `/introduction` | Chapter 4 Categorically Eligible Households | 43 | 207 | `58d5619d3118651ea7c63e8c8bea6780e86db04d2c9d2233013937297a1bfdfe` |
| `/4-1` | 4.1 Categorically Eligible Households | 43 to 44 | 2,098 | `8e4c78b2dc3a4c8a97c162479bb004fa65c278739f5753897598d30650d1b278` |
| `/4-2` | 4.2 Households Prohibited from Being Considered Categorically Eligible | 44 | 1,444 | `2f8641039f6cfd8c39d25ccadf8773eaf98dc8c3cd632c82fc3f83e36ef5a700` |
| `/4-3` | 4.3 Individuals Prohibited from Being Considered Categorically Eligible | 44 to 45 | 1,443 | `929f25ce4ff1ad5af23727689a9f58207e2ea929c0db782cd8b959503f9c277b` |
| `/4-4` | 4.4 Determining Categorically Eligible Households | 45 to 47 | 4,727 | `541c809afe02c0d133c04fed06a1d5abf03fe0328c517e5e1aeb1857da2057bc` |
| `/4-5` | 4.5 Temporary Assistance for Needy Families (TANF) Applicant Households | 47 to 48 | 3,706 | `c56a154496a91459e1ed8fa6554b9f16c2c8df004a3946307eb5fdaa7660c755` |
| `/4-6` | 4.6 Applicant Supplemental Security Income (SSI) Households | 48 to 49 | 3,372 | `0660f2b66e68434b47c3159a702c15d1e318369a6890756704ac622f813f163a` |
| `/4-7` | 4.7 Eligibility Factors for Categorically Eligible Households | 49 to 50 | 1,854 | `fc7ae48318bbea5dc49ba95e78c95c9a7ff5e964ca065afc15e0fb57fff2d91c` |
| `/4-8` | 4.8 Deemed Eligibility Factors for Categorically Eligible Households | 50 to 51 | 890 | `ecca3265bdf8c453ba48101990d65c8f4faa12b3bf2498d42a203861e077cd6f` |

## Day

NOT printed in Chapter 4. We take October 1, 2026 as the day of the edition: page 1 prints 'Vol 73 OCTOBER 2026', without a day, and the change log prints 'effective October 1, 2026' on pages 444 and 445 for sections of other chapters. Under Volumes 70 to 73 the log names no section of Chapter 4. The words of the introduction and of 4.1 to 4.8 are those of the held Volume 69, January 2026, so they were in the manual before that day; only its section 4.9 on the South Carolina Combined Application Project is gone (page 446: 'since the program has been discontinued').

`effective_start` is 2026-10-01 on every row, as on the page rows.

## Left out

Left out: on each of the nine pages 43 to 51 the running head "SNAP MANUAL" (read as "S N A P M A N U A L") and the page number at the foot; on page 43 the word "Chapter" and the figure "4" in the box at the top right. Nothing else: the signed page rows, joined without these words, have the same letters and signs in the same order as the headings and texts here.

## Comparison with the file

pdftotext of Poppler, a second program, gives the same letters and signs in the same order as the rows, once the left-out lines are taken away. All 9 pages were looked at as pictures beside the rows. The manual's contents (page 5) print the same eight numbers, titles and first pages. The words are those of Volume 69, January 2026 (`us-sc/manual/2026-05-27-sc-snap-manual`, pages 44 to 52), but for its section 4.9 on the South Carolina Combined Application Project, which is gone.

## Kept as printed

'as SSA makes a final SSI eligibility and the institution has released the individual' in the NOTE under 4.1 (B); 'as defined Section 7.2' in 4.3 (C); 'Expanded categorical eligible households' in 4.1 (D) and 4.8; the semicolon after 'Your Rights and Responsibilities' in 4.5; 'Section 3.8 Interviews.' as a sentence of its own in 4.5. 4.8 says 'the identified FPL' without a percentage; 4.1 (D) prints 130%.

## Counters

No path ends in `/page-N` or `/block-N`; the counters in `schema/citation-path.v1.json` stay.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-snap-manual-chapter-4-sections \
  --manifest manifests/us-sc-manual-snap-manual-chapter-4-sections.yaml
```

Provisions sha256 `7003e45227031dd861a0c1b72d05d24f53ae2b717b2202766ed96e02f5671c78`, inventory `02cd2ac5d06f8aedf47be8b1c568bf80b62d3e5f5ab6f28036aeb5c90f55e8f9`, coverage `dccb84922e52910921678cc94a0af76f3fb61c2f369bea12463b7360fb361828`.
