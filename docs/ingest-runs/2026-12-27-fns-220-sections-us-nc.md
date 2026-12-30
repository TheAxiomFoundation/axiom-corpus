# North Carolina: FNS 220 Categorical Eligibility, October 2026, cut by section

Date: 2026-12-27. Scope: `us-nc/manual/2026-12-27-fns-220-sections` (9 rows: 1 document without text, 8 with text). Pages that are held already, cut another way. No row is carried, and no held path changes.

**Why again.** `us-nc/manual/2026-12-25-snap-fy2027-state-documents` holds the document one row a page. Three of its seven sections run over a page break, so no page row holds one of them whole: the types of 220.02 stand on two pages, and so do the four grounds of 220.03. Here each numbered section is one row. The page rows stay as they are.

## Source

| Address | Downloaded | Bytes | SHA-256 |
| --- | --- | --: | --- |
| <https://policies.ncdhhs.gov/wp-content/uploads/FNS-220-Categorical-Eligibility-9.30.2026.pdf> | 2026-12-25T01:23:46Z | 120,618 | `835cbdbc2ed2a1984fed9ec1287724a148eddf13fe2de8c51b9580151cbdfad0` |

It is the file of `us-nc/manual/2026-12-25-snap-fy2027-state-documents`. It wasn't asked for again.

## Form

- `sections-2026-10` is another cut of the edition of October 2026, not another edition, so the mark isn't `edition-2026-10`, which the page rows have. The same was done for Texas (`us-tx/manual/2026-12-26-snap-handbook-sections`). The record for Git stands in `tests/fixtures/new_documents`, because the test of `new_editions` knows only marks named `edition-YYYY-MM`.
- The point of a section number is a hyphen in the path. `section_label` and the heading have the number as printed.
- The title lines above 220.01, with the change number and the day, are a row of their own, `title`.
- The text right under a lettered title (220.02 A to E) stands in one paragraph with the title; the page has a gap between them. On page 2 the paragraphs of 220.02 that begin 'Note: Do not require or request' and 'Once determined expanded (200%)' are printed indented under E, and the one that begins 'NOTE: Refer to FNS 225 Citizenship' at the margin of A to E.
- Paragraphs and list items follow the gaps on the page. Where a page ends, no gap can be seen; there a new paragraph begins if the page before ended a sentence.
- `page_start` and `page_end` name the pages of each row.

## Rows

Under `us-nc/manual/dhhs/fns/fns-220-categorical-eligibility--sections-2026-10`:

| Row | Section | Pages | Characters | SHA-256 of the text |
| --- | --- | --- | --: | --- |
| `/title` | FNS 220 CATEGORICAL ELIGIBILITY  | 1 | 32 | `5670030f83cf7f7ee52509326a21cdd4fe4a90daeb8d6fb485af98ba5219830b` |
| `/220-01` | 220.01 CATEGORICAL ELIGIBILITY | 1 | 311 | `bf557c680d0197f6228a8e1a20c1f209b65d24adb87f6ead24d0e810e2acf42d` |
| `/220-02` | 220.02 CATEGORICAL ELIGIBILITY TYPES | 1 to 2 | 3,369 | `bcbfa3a1726c73a66843107657203b0ef0066f4881754dacafe38ed724fbd75d` |
| `/220-03` | 220.03 INELIGIBLE FOR CATEGORICAL ELIGIBILITY STATUS | 2 to 3 | 803 | `78ac1033c748cf2725e55d9747701825bd273d01a53096108e43369eafed3b0f` |
| `/220-04` | 220.04 LOSS OF CATEGORICAL ELIGIBILITY | 3 | 1,327 | `39f81bfddcdc6307ce946e68c49557684794bbeab3a6b94c5df7a156475ce17c` |
| `/220-05` | 220.05 VERIFICATION OF WFFA, WORK FIRST EMPLOYMENT SERVICES, OR SSI | 4 | 1,479 | `0b1e408abfb2adbda7572ae6d8285d1eb5a02136aee21c0a7aa8bd62fda247a5` |
| `/220-06` | 220.06 APPLICATION PROCESSING FOR HOUSEHOLDS APPLYING FOR BOTH FNS BENEFITS AND WFFA/SSI/WORK FIRST EMPLOYMENT SERVICES | 4 to 7 | 6,140 | `7654e0cca2c37c4d158bee3615b6349c64c01648d442c8414651bf9f3f86b221` |
| `/220-07` | 220.07 SUSPENDED CATEGORICALLY ELIGIBLE HOUSEHOLDS | 7 | 268 | `715282e7f14bac21147d97cc1aa401050686c21f794c94abc44d7445968961bb` |

## Day

Printed on page 1 under the title, 'CHANGE #04-2026 OCTOBER 01, 2026' (row 'title'), and at the foot of every page, 'Change #04-2026 October 01, 2026'. The name of the file says 9.30.2026.

`effective_start` is 2026-10-01 on every row, as on the page rows.

## Left out

Left out: on each of the seven pages the three lines at the top, "FOOD AND NUTRITION SERVICES CERTIFICATION", "ELIGIBILITY REQUIREMENTS" and "FNS 220 CATEGORICAL ELIGIBILITY", and the four at the foot, the page number, "Section 220", "Change #04-2026" and "October 01, 2026". Nothing else: the signed page rows, joined without these words, have the same letters and signs in the same order as the headings and texts here.

## Comparison with the file

pdftotext of Poppler, a second program, gives the same letters and signs in the same order as the rows, once the left-out lines are taken away. All 7 pages were looked at as pictures beside the rows. Against the edition before (Change #02-2024, October 01, 2024, `us-nc/manual/2026-09-11-nc-snap-manual-supersede`) only the change number, the day and one amount differ: the winnings in 220.03 D, $4,500 to $4,750.

## Kept as printed

'can not be considered categorical eligible' and the colon in 'FNS 240 Work Requirements: or' in 220.03; 'unless one of the conditions referenced in 220.04 Loss of Categorical eligibility.' in 220.02 E; 'failure to provided sufficient verification' in 220.06 A 2; 'FNS unit’s are' in 220.05 A and 220.06 D 1. In 220.03 C the condition is 'disqualified for conviction of a drug felony since August 23, 1996, for an act committed on or after August 23, 1996'; 220.07 says 'Effective July 1, 2010'.

## Counters

No path ends in `/page-N` or `/block-N`; the counters in `schema/citation-path.v1.json` stay.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-fns-220-sections \
  --manifest manifests/us-nc-manual-fns-220-sections.yaml
```

Provisions sha256 `05a0cd7303c4d7ab5c1568da81c37794cfa15de14ead52c02dc51a6eadd2bab3`, inventory `39702cfd1d1b72c47bfbe4c85ea7c22bc48c91f9caf7202fde4be0f9b4b2118a`, coverage `128142b7086a380925d82764ec0ad75e53915a00ba578c5e22901173b3b350f2`.
