# 2026-12-25: need analysis tables for the 2026-27 and 2027-28 award years

This run stores the two notices of the Department of Education that update the tables of the Federal
Need Analysis Methodology, as printed in the Federal Register. Scope: `us/rulemaking/2026-12-25-ed-need-analysis`,
10 rows.

| Document | Award year | Printed | Pages |
| --- | --- | --- | ---: |
| 90 FR 23922, document 2025-10243 | 2026-27 | June 5, 2025 | 4 |
| 91 FR 32959, document 2026-10986 | 2027-28 | June 2, 2026 | 4 |

Source: the PDF files of govinfo.gov, downloaded on December 25, 2026 (UTC). `expression_date` is the day
of publication. The notices name an award year and no day on which the tables take effect.

- **Whole pages.** The rows are pages of the Federal Register, so the first and the last page of each
  notice also hold parts of neighbouring notices.
- **Minus signs.** The PDF's font gives its minus sign as a yen sign when it is read. The manifest
  corrects this (`text_replacements`), only before a dollar sign, on the page with the schedule of
  adjusted available income. The page pictures show a minus sign in each of these places.

Rebuild: `extract-official-documents` with `manifests/us-ed-need-analysis-notices.yaml`.
