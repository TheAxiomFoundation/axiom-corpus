# California: the CalFresh letter of September 2025, by section

Date: 2026-12-26. Scope: `us-ca/guidance/2026-12-26-ca-cdss-acin-sections` (39 rows: 1 document, 2 headings, 36 texts). All County Information Notice I-46-25 of the California Department of Social Services gives the CalFresh amounts of federal fiscal year 2026. The library holds it by page (`us-ca/guidance/2025-09-03-ca-cdss-acin`). This scope holds the same file, cut by its printed headings like the letter of the next year, I-40-26 (`us-ca/guidance/2026-12-25-snap-fy2027-state-documents`).

## Why

- **The start day.** The amounts start on October 1, 2025. The page rows carry only September 3, 2025, the day of the letter, and pages 3 and 4 print no start day themselves. Here every row says it in `effective_start`.
- **The slash.** Page 4 holds the utility allowances and, further down, the words "Elderly/Disabled". axiom-encode reads that slash as a division when the row also holds amounts (axiom-encode#3181). Here no text with an amount has these words.

## Where the rows stand

`us-ca/guidance/cdss/acin-2025-i-46-25--edition-2025-10/<section>`, beside `us-ca/guidance/cdss/acin-2025-i-46-25/page-1` to `page-8`.

**It isn't another edition of the letter.** The path takes the form that `schema/citation-path.v1.md`, section 4.0, gives to a document beside a held one, with the month in which the amounts start. `canonical_citation_path` names the held path and `caveat` says that the file is the same.

**The page rows stay**, in their signed scope and unchanged. Two rule files on rulespec-us main (bf6fa192a) quote them: `us-ca/policies/cdss/snap/standard-utility-allowance.yaml` page 4 and `modified-categorical-eligibility.yaml` page 7.

The other forms were tried with main's reader, its release checks and the encoder's way of putting a whole document together:

| Form | Result |
| --- | --- |
| A second scope, sections at a path beside the held one | holds; **taken**, because nothing signed is replaced |
| One successor scope with the pages at the held path and the sections beside it | holds too, but replaces a signed scope for no gain |
| A second scope with the sections at the held path | `duplicate_release_citation`: both scopes have the row of the letter itself |
| A second scope with the sections one step below the held path | passes the release checks, but the encoder then refuses the held letter as a whole: its rows stand in two scopes |
| One scope with pages and sections at the held path | the reader writes the letter's own row twice, and coverage isn't complete. With one of the two taken out, the letter cited as a whole gives every amount twice |

## Days

| PDF page | Words | Row |
| --- | --- | --- |
| 2 | "SUBJECT: CALFRESH COST-OF-LIVING ADJUSTMENTS EFFECTIVE OCTOBER 1, 2025" | `subject-and-reference` |
| 2 | "INDIVIDUAL UTILITY ALLOWANCES DATED AUGUST 19, 2025, EFFECTIVE OCTOBER 1, 2025", the federal approval of the State's own amounts | the same |
| 7 | "OCTOBER 1, 2025 – SEPTEMBER 30, 2026", title of Attachment I | heading of `attachment-i` |
| 8 | "Effective October 1, 2025, State and Federal laws provide for the following:", notice CF 11 | `cf-11/introduction` |

`publication_date` is the day of the letter. `source_as_of` is May 30, 2026, the day of the commit that brought the file (b2adbef4a). The day of the download isn't recorded; September 3, 2025, the value of the page rows, can't be it, because the PDF was changed on September 10, 2025.

## Source

<https://www.cdss.ca.gov/Portals/9/Additional-Resources/Letters-and-Notices/ACINs/2025/I-46_25.pdf?ver=KfyywOVXv5fZDkjuw5l9AA%3D%3D>, 363,193 bytes, SHA-256 `1df4a3686c1abc5de10345ef9b14575a0b8605721429acb079f1fd7b19ddcd7b`: the file of the held scope, unchanged. No download.

## From page to section

| Page row | Section rows |
| --- | --- |
| `page-1` | `executive-summary` |
| `page-2` | `subject-and-reference`, `introduction`, `re-evaluation-of-the-thrifty-food-plan` (to page 3) |
| `page-3` | `maximum-allotments`, `minimum-allotment`, `maximum-shelter-deduction`, `homeless-shelter-deduction`, `standard-deduction` (to page 4) |
| `page-4` | `standard-utility-allowance`, `limited-utility-allowance`, `telephone-utility-allowance`, `maximum-resource-limits`, `income-eligibility-standards` |
| `page-5` | `tables-of-benefit-issuance`, `cola-notice`, `income-reporting-threshold`, `notice-to-households`, `copies-and-translations` (to page 6) |
| `page-6` | `questions-and-signature` |
| `page-7` | `attachment-i` and six tables below it |
| `page-8` | `cf-11` and ten parts below it |

The path endings are those of the letter of 2026, all 36, and two more:

- `re-evaluation-of-the-thrifty-food-plan`, which the letter of 2026 doesn't have;
- `cf-11/standard-deduction-amounts`. This file holds the table before its printed heading, "Standard Deductions for FFY 2026:". So the table has a row of its own, and `cf-11/standard-deductions` holds the sentence under the heading. In the letter of 2026 the latter row holds both.

## Reading

- **Headings stand in the heading field**, not in the text. `attachment-i` and `cf-11` have rows below them, so they hold a heading and no text: a row with text counts as the whole of what stands below it.
- **Nine rows begin at a paragraph** without a heading of its own, for example `introduction`. Their heading repeats the first words of the text.
- **Tables.** On PDF pages 3, 4 and 7 each printed row is a line. In CF 11 each printed row is a paragraph. In `maximum-allotments` and in the first table of CF 11 the sizes stand on the first line and the amounts under them, in the same order.
- **The right-hand column of CF 11** prints "Resource Limits:" with its sentence and its table, then "Standard Deductions for FFY 2026:" with its sentence and its table. The file holds both tables before both headings, so the rows have the order `cf-11/standard-deduction-amounts`, `cf-11/resource-limit-amounts`, `cf-11/resource-limits`, `cf-11/standard-deductions`.
- **`cf-11/resource-limit-amounts`** has the two column heads in its heading, "HOUSEHOLD RESOURCE LIMIT" and "ELDERLY/DISABLED HOUSEHOLD RESOURCE LIMIT", and in its text "$3,000 $4,500", in the same order. In the letter of 2026 the column heads stand in the text.
- **Put back or put in by the manifest:** the date above both titles, the first line of three headings of Attachment I, and the form number "CF 11 (9/25)", which stands at the foot of the notice, now at the head of its heading. "Resource Limits:" and "Standard Deductions for FFY 2026:" stand in the heading of the table as well as in the row that prints them.
- **Words split at a line end:** "Broad-Based" is one word in the heading of the 200 percent table. "COST- OF-LIVING" in `subject-and-reference` keeps a space, as in the page row: the setting that joins such words can't be used together with the one for the tables.

Left out: four running heads ("All County Information Notice No. I-46-25", "Page Two" to "Page Five"), eight bullet signs (three on PDF page 4, five on page 8), three hidden texts of form fields on page 8 (one that begins "This form was created to be accessible", on moving through the form; "Enter Address of County Office, exit forms mode." on the empty box for the county's address; "This is the end of the form"), and the letterhead of page 2, which is a picture. The caveat on every row names them.

## Comparison with the pages

- Every word was counted against the page rows: 2,193 there; 2,152 here and the 40 left out, with "Broad-" and "Based" as one word. Each paragraph and table line stands in the pages in the same words and order.
- pdftotext, a second tool, finds the same letters and the same 323 numbers in the file.
- Every amount was also read beside a picture of its page.
- The income limits (100, 130 and 165 percent), the allotments, the standard deductions, the shelter maximum, the homeless deduction and the resource limits equal USDA's for fiscal 2026. The 200 percent limits are twice the 100 percent limits.

| Printed label | Until September 2025 | October 2025 | Rows |
| --- | --: | --: | --- |
| Standard Utility Allowance (SUA) | $645 | $663 | `standard-utility-allowance`, `attachment-i/deduction`, `cf-11/utility-allowances` |
| Limited Utility Allowance (LUA) | $166 | $170 | `limited-utility-allowance`, the same two |
| Telephone Utility Allowance (TUA) | $19 | $20 | `telephone-utility-allowance`, the same two |

These three are the State's own. The letter of 2026 names $663, $170 and $20 as the old amounts.

## Kept as printed

- `introduction`: "income eligibility standards for FFY 2025". The executive summary says FFY 2026 in the same sentence, and the amounts are those of 2026.
- `income-reporting-threshold` dates ACL 15-42 to April 15, 2016. The library holds that letter with April 15, 2015.
- `re-evaluation-of-the-thrifty-food-plan` tells what Public Law 119-21 of July 4, 2025 says. October 1, 2025 is the day of the letter's amounts, not of that law.

## For the next release

Add this scope. It replaces none.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-26-ca-cdss-acin-sections \
  --manifest manifests/us-ca-guidance-cdss-acin-2025-i-46-25-sections.yaml
```

Provisions sha256 `d3e494ff8bc805664859aba70044d92d613fac278666fd45edc3311b40821bc8`, inventory `9d31184be4bd8d46825445ce131da78f93101a7a206e50e22156ccf523efd60f`, coverage `e1279bfa76337abf2d12dff92ceeffe3da59487cdf88089f4f50760b2a6141ec`. They and texts of the rows stand in `tests/fixtures/new_editions/us-ca-guidance-cdss-acin-2025-i-46-25-sections.json`.
