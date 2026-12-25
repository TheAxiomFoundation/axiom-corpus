# California LifeLine: General Order 153-A, its two decisions and the income limits

Date: 2026-12-25. Scopes: `us-ca/regulation/2026-12-25-cpuc-california-lifeline` (126 rows) and
`us-ca/guidance/2026-12-25-cpuc-california-lifeline` (101 rows). New documents only. Issuer: California Public Utilities
Commission.

## Sources

| Document | Path | Printed edition | Applies from | Last-Modified | Bytes | SHA-256 |
|---|---|---|---|---|---|---|
| [General Order 153-A](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M588/K780/588780806.PDF), 57 pages | `us-ca/regulation/cpuc/general-order-153-a` | "Superseded by GO 153-A; Effective November 20, 2025; D.25-11-008" | 2025-11-20 | 2025-11-25 | 2,843,434 | `fab29a0298c551b70360cb818b6b27fed5080cf041564b834282c0d3ae9b8028` |
| [General Order 153-A, revised](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M623/K379/623379328.pdf), Attachment 3 of D.26-10-034, 67 pages | `us-ca/regulation/cpuc/general-order-153-a--edition-2026-10` | "Amended October 8, 2026, Effective October 8, 2026; [D.26-10-XXX]" | 2026-10-14, see below | 2026-10-09 | 375,473 | `b781a66b68ebd26d3aa85dc596aefd6df35d544774d0dc32299213c19b496617` |
| [Decision 25-11-008](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M588/K222/588222074.PDF), 13 pages | `us-ca/guidance/cpuc/decision-25-11-008` | November 20, 2025; issued 11/25/2025 | 2025-11-20 | 2025-11-25 | 484,399 | `b4caf633d8fc1b80c64df0bdf50167b1396867b14d37dbc94a2c681acd9d1e93` |
| [Decision 26-10-034](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M623/K366/623366201.PDF), 80 pages | `us-ca/guidance/cpuc/decision-26-10-034` | October 8, 2026; issued 10/14/2026 | 2026-10-08 | 2026-10-14 | 2,674,009 | `6467240f0e5c6c8ecc20083048e525c95bf07d3ba4e2876fbc2566355d126a9e` |
| [Attachment 2 of D.26-10-034](https://docs.cpuc.ca.gov/PublishedDocs/Published/G000/M623/K366/623366202.pdf), survey of rates, 2 pages | `us-ca/guidance/cpuc/decision-26-10-034/attachment-2` | Attachment 2 | 2026-10-08 | 2026-10-09 | 77,515 | `b93935ad9254125991766ea20e0593022a3ebb63432a2bb6edd8e45f7c18ecf3` |
| [Administrative Letter 11](https://www.cpuc.ca.gov/-/media/cpuc-website/divisions/communications-division/documents/lifeline/notices-for-carriers/income-limits/2026-2027-california-lifeline-income-limits.pdf), income limits, 2 pages | `us-ca/guidance/cpuc/california-lifeline-income-limits/2026-2027` | April 15, 2026 | 2026-06-01 to 2027-05-31 | 2026-04-21 | 216,689 | `0b3d24eb8f19905592d167d9639a808917dc7850d6c79fe1d35874cf990e757c` |

Downloaded 2026-12-25 between 02:55 and 03:10 UTC with a plain client named axiom-corpus. HTTP 200 each, no refusal.

## From when the text of the general order changes

- General Order 153-A applies from November 20, 2025.
- D.26-09-046, adopted September 17, 2026, amended it. That decision isn't in these scopes.
- D.26-10-034, Ordering Paragraph 15 (pages 79 and 80), adopts the text of Attachment 3 "effective upon the issuance date of
  this decision", which page 1 prints as 10/14/2026. The heading of the general order prints October 8, 2026. The row takes
  October 14, because the ordering paragraph speaks of the general order itself.
- Three parts start later: the wireless Tier 1 amount and standard (Appendix A-2 (3)(a); Appendix C, Part A, (4) Tier 1 and
  (5)-(7)) on February 1, 2027; Tiers 2 and 3 (Appendix A-2, 3(b) and (c), (4)-(7); Appendix C, Part A, (4) Tiers 2 and 3 and
  (9)-(10)) on a date that an administrative letter confirms; the annual review (Section 8.6) on January 1, 2029.
- The revised text is a sibling of the first one (`schema/citation-path.v1.md`, section 4.0). Both stand as printed.

## Not taken

- The proposed decision of September 4, 2026 (agenda item 24505, revision 1): it says itself that it has no legal effect.
- Attachment 1 of D.26-10-034: excerpts of the same general order with struck and new words side by side, told apart by colour.
  `amendment_markup` refuses its page 14, where one word is both struck and underlined. Attachment 3 prints the text clean.
- D.26-09-046 of September 17, 2026 (document 620554268), with its Attachment A.

## Reading

PDF pages, one row each. The words of all 221 pages were compared with two other readings (PyMuPDF words and pdftotext): the same
words on every page. Every section number stands before its own text. In General Order 153-A of November 2025, page 27, the box
"Base for Federal Excise Tax" stands at the end of the row; it is printed after 9.3.4.1. The page number at the foot of a page of the
general order stands at the head of its row. In D.26-10-034, page 6, Table 1, empty cells leave no mark: "0%" in the line of yearly increases belongs to
2020 and "6.5 GB" in the last line to 2022. Footnote numbers stand directly behind the word they belong to. The revised general
order keeps three open places as printed: "[D.26-10-XXX]", "the effective date of [decision]", and the bracket in
section 16.5 that names a pending decision.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-25-cpuc-california-lifeline --manifest manifests/us-ca-regulation-cpuc-california-lifeline.yaml
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-25-cpuc-california-lifeline --manifest manifests/us-ca-guidance-cpuc-california-lifeline.yaml
```

The hashes stand in `tests/fixtures/new_documents/`.
