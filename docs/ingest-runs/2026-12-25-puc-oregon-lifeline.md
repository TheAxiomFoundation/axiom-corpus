# Oregon Public Utility Commission: Order 26-107 on Oregon Lifeline

Date: 2026-12-25. Scope: `us-or/guidance/2026-12-25-puc-oregon-lifeline` (30 rows). New document only.

## Source

[Order No. 26-107](https://apps.puc.state.or.us/orders/2026ords/26-107.pdf), docket AR 675, 29 pages, 3,990,510 bytes, SHA-256
`99f86538bf28e243e907852b82d4e915f1f603ca6b6b9d814263e90f59f18759`, Last-Modified 2026-04-01. Path:
`us-or/guidance/puc/order-26-107`. Downloaded 2026-12-25 with a plain client named axiom-corpus. HTTP 200.

Page 1 is the order, pages 2 to 7 the report of the Administrative Hearings Division, pages 8 to 29 the rules as amended:
OAR 860-033-0005, 0006, 0010, 0030, 0035, 0045, 0046, 0050, 0100 and 0110.

## Date

`expression_date` 2026-04-01: page 1 prints "Made, entered, and effective Apr 01 2026" (the decision was made at the meeting of
March 31). For the rules it prints no day: "The permanent rules become effective upon filing with the Secretary of State." A rule that
needs that day has to take it from the Secretary of State's filing.

## Reading

The file is a scan with the commission's own text layer. The rules stand with struck and new words side by side. The strikes are
part of the picture, so `amendment_markup` can't see them, and the text layer misreads most struck words: rule 0035 (1)(b) came out
as "up to $-W15.00" where the page prints $10 struck and $15.00 new. `text_replacements` in the manifest corrects 124 lines, each
read from the picture of its page, in the reader's own notation: `[-struck-]` and `{+new+}`. 14 more replacements repair spacing
that is wrong on several pages, such as "of28".

Every page was then compared with a second reading of the pictures (tesseract, 250 dpi): 9,358 words. What differs is only how the
second reading spells struck words, footnote numbers, bullets, and the order of the head of pages 1 and 2.

Kept as printed:

- Page 28, rule 0100 (2): "Federal or Oregon" is new but isn't underlined, so it has no mark.
- Page 4 names rule 860-033-0100 twice; the second one should be 0110.
- Page 24, rule 0046 (1): "Eligible Telecommunications Providers and must maintain".
- In rule 0035 (1)(b) the new amount reads `$[-10-]{+15+}.00`. The rule's summary on the same page prints "$15.00 for customers paying
  a monthly rate".

## Not taken

Order No. 26-302 (server date August 18, 2026), on the device benefit
(https://apps.puc.state.or.us/orders/2026ords/26-302.pdf, 1,850,866 bytes by the server's figure): it wasn't downloaded, because
this capture had a size limit.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-25-puc-oregon-lifeline --manifest manifests/us-or-guidance-puc-oregon-lifeline.yaml
```
