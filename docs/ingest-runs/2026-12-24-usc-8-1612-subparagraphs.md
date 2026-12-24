# 8 U.S.C. 1612(a)(2) and (a)(3): the subparagraphs as rows

Scope: `us/statute/2026-12-24-usc-8-1612-a-subparagraphs`, 16 rows: `us/statute/8/1612/a/2/A` to `/N`,
`us/statute/8/1612/a/3/A` and `/B`.

Script: `python -m scripts.repro.us_usc_8_1612_subparagraphs`

## Why

The recovery scope of 2026-07-13 stores (a)(2) as one row of 15,607 characters and (a)(3) as one row. A
rule on SNAP for one group of noncitizens needs one exception, not all fourteen. The two paragraph rows
also state no day on which the text took effect, and the subparagraphs have different days.

## Source

The scope copies the file that the recovery scope already stores for this section: the House's title 8 at
release point 119-100, cut to the section. Nothing was downloaded. The reader's text of (a)(2) and (a)(3)
equals the released rows of the two paragraphs.

The rows hold the law's text only, as in the scopes of 2026-12-23. The footnotes of the House's editors
are in `metadata.footnotes`: one in (a)(2)(D), two in (a)(2)(F), one in (a)(3)(B). The released paragraph
rows still have them in the text.

Each row is a root of its scope. `metadata.detached_parent_citation_path` names its paragraph, which the
other scope holds. The scope repeats no citation, so a release takes both.

## Later law

Read on 2026-12-24 at uscode.house.gov, in the browser, without a download:

- The section's page says: laws in effect through Public Law 119-162, except Public Law 119-155.
- The letters and digits of each of the sixteen texts there are the same as in the stored file, the
  footnote numbers included.
- The page's source credit also ends with Public Law 118-42.
- The House's classification tables of the 119th Congress, both sessions, list no change of a section of
  title 8 from 1500 to 1699. They cover the laws through Public Law 119-164, 119-155 included.
- The tables don't cover the Farm, Food, and National Security Act of 2026 (H.R. 11270), signed on December
  23, 2026. Its enrolled text at govinfo.gov cites no section of title 8, and doesn't name the Personal
  Responsibility and Work Opportunity Reconciliation Act of 1996 or the Immigration and Nationality Act.

## Dates

`effective_date` is the day on which the whole row took effect, and only where the section's notes print that
day. `effective_date_note` quotes the entry of the amendments note and the effective date note. The encoder
takes `effective_date` for the start of the whole row and doesn't read a note for one. So a row whose printed
day belongs to a part of its text has the note only. The script names the newest entry for each row; the table
was read by hand. It fixes the text of these notes by digest, so a file with other notes stops the build.

| Row | `effective_date` | Day in the note only | Newest listed amendment |
| --- | --- | --- | --- |
| (a)(2)(A) | none | 1998-11-01 | Pub. L. 105-185, § 503 |
| (a)(2)(B) | none |  | none listed |
| (a)(2)(C) | none |  | Pub. L. 105-33, § 5563 |
| (a)(2)(D) | none |  | Pub. L. 105-33, § 5301(c) |
| (a)(2)(E) | none |  | Pub. L. 105-33, § 5301(a) |
| (a)(2)(F) | none | 2008-10-01 | Pub. L. 110-246, § 4115(c)(2)(D)(i) |
| (a)(2)(G) | none | 1998-11-01 | Pub. L. 105-185, § 505 |
| (a)(2)(H) | none |  | Pub. L. 105-33, § 5304 |
| (a)(2)(I) | 1998-11-01 |  | Pub. L. 105-185, § 506 |
| (a)(2)(J) | none | 2003-10-01 | Pub. L. 107-171, § 4401(b)(1) |
| (a)(2)(K) | 1998-11-01 |  | Pub. L. 105-185, § 508 |
| (a)(2)(L) | 2003-04-01 |  | Pub. L. 107-171, § 4401(c)(1) |
| (a)(2)(M) | none |  | Pub. L. 110-328 |
| (a)(2)(N) | none |  | Pub. L. 118-42, § 209(f)(1)(A) |
| (a)(3)(A) | none |  | none listed |
| (a)(3)(B) | none | 2008-10-01 | Pub. L. 110-246, § 4115(c)(2)(D)(ii) |

- **(A), (F), (G), (J) and (a)(3)(B)**: the printed day belongs to a part of the row, and the rule is older.
  The note says so first. A rule on one of them needs a reviewed record of its start. In (F) and (a)(3)(B)
  only a cross-reference to the Food Stamp Act changed, in (F) in clause (ii). In (A) the 1998 law struck
  the food stamp program's own clause and put both programs under one text; the notes don't print the period
  of the old clause. In (G) it extended the exception to both programs. In (J) it is the day on which a
  condition of residence went.
- **(I), (K), (L)**: the newest listed amendment added the whole subparagraph, and the note prints its day. The
  notes list no later amendment of the text.
- **(C), (D), (E), (H)**: the notes say that the amendments of 1997 are effective as if included in the act
  of August 22, 1996. They print no calendar day for the text.
- **(M) and (N)**: the notes name the laws, of September 30, 2008 and March 9, 2024, and print no effective
  day. The day of enactment isn't in a date field.
- **(C), (N) and (a)(3)(A)** show no date in text or metadata, so the encoder can start a rule on them at the
  day on which the file was captured, July 13, 2026. An earlier start needs a
  reviewed record. The capture day is barred for the other undated rows, because they show a date.
- The notes list the changes that laws made. The days here say nothing about edits that the House's editors
  make without a law, such as the numbers of reclassified sections.
