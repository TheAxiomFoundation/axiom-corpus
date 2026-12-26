# 2026-12-26: Medicare Part B premiums for 2027 by income

Scope: `us/guidance/2026-12-26-medicare-part-b-premiums-2027`, 2 rows, one with text. Manifest:
`manifests/us-cms-part-b-premiums-2027.yaml`.

`us/guidance/2026-12-08-medicare-annual-notices-2027` (axiom-corpus#1037) holds the printed notice, 91 FR 74570,
document 2026-23601. That notice shows its tables as pictures. The text of govinfo.gov says "[GRAPHIC] [TIFF
OMITTED]" in 18 places, and the official PDF has no text there either. So the stored notice has the standard
premium ($209.40), the actuarial rates, the deductible and the premium for immunosuppressive drugs, and no
premium by income.

The Office of the Federal Register filed the same document for public inspection before it was printed:
`https://public-inspection.federalregister.gov/2026-23601.pdf` (308,737 bytes, 29 pages, sha256
`62ffe8771eb2131e01350b30c85c39c3ba8dd8ea673d2a28678341d047dc3d1f`). There the tables are text. The row
`us/guidance/cms/part-b-premiums/2027/monthly-premiums` holds section II.A of the notice, pages 10 to 12: the
actuarial rates, the standard premium, the four tables and the deductible. Each line of a table is a paragraph,
with the income first and then the adjustment and the total premium.

Comparison: the limits and amounts of all four tables agree with the pictures on pages 74573 and 74574 of the
printed notice, read by OCR.

The notice has small arithmetic differences of its own outside the premium tables, for example $415.86 + $7.13 -
$4.28 = $418.71 where it prints $418.70, and in Table 5 for 2026 $196,097 - $38,896 = $157,201 million where it
prints $156,202 million. The row keeps the amounts as the notice announces them.

Rebuild: `extract-official-documents` with the manifest above.
