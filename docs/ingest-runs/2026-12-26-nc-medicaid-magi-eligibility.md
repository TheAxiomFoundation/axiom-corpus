# 2026-12-26: North Carolina Medicaid, four chapters on MAGI eligibility by section

Scope: `us-nc/manual/2026-12-26-medicaid-magi-eligibility`, 28 rows: 4 documents, 24 texts. New editions only. They stand beside the held copies of September 10, 2026 (`us-nc/manual/2026-09-10-medicaid-state-eligibility-manual`), which stay where they are. The chart of income limits, MA-3321, has a scope of its own: `us-nc/manual/2026-12-26-medicaid-magi-income-limits`.

## Sources

Family and Children's Medicaid Manual, North Carolina Department of Health and Human Services. Addresses begin with `https://policies.ncdhhs.gov/wp-content/uploads/`.

| Chapter | File | Pages | Bytes | SHA-256 |
| --- | --- | --: | --: | --- |
| MA-3306, Modified Adjusted Gross Income | `MA-3306-MAGI-1.pdf` | 34 | 325,906 | `4c5650fa2696bf45de11888c94a0fea761e22e2954fa3ece51c17fdd1f5fe0dc` |
| MA-3240, pregnant woman coverage | `MA-3240-MPW-2.pdf` | 9 | 195,124 | `f34ce96a660b14471b54431bb140ab54b71d5426bcc58356802f1aca2ab482d6` |
| MA-3235, caretaker relatives | `MA-3235-Caretake-Relatives-Kinship.pdf` | 3 | 148,541 | `c74ab7569aadf25105aab8afb862fffd03fe797b94c07ef2147c12d295208820` |
| MA-3236, MAGI adult Medicaid expansion | `MA-3236-1.pdf` | 8 | 220,631 | `1d3f44cd6676c385cd9223f81feff7bbaddf364ecfec5da63c6d2f6053d38513` |

The first three were downloaded on December 26, 2026, one plain request each. MA-3236 wasn't requested again: its bytes are those of the held file.

## Why again

The held rows are pages, which cut sentences and lists in two, and they carry the day of the copy. The new rows are the manual's own sections, with the day that each chapter prints. MA-3235 is cut by page: its page 1 holds all of sections I to IV, and pages 2 and 3 are tables of proofs.

## Rows and days

| Path, below `us-nc/manual/dhb/medicaid/` | Texts | Start day | Printed at the head of page 1 |
| --- | --: | --- | --- |
| `ma-3306--edition-2023-01/i` to `/ix` | 9 | 2023-01-18 | "REVISED 1/18/2023– CHANGE NO. 02-23" |
| `ma-3240--edition-2026-01/i` to `/vi` | 6 | 2026-01-05 | "REVISED 01/05/2026 – CHANGE NO. 01-26" |
| `ma-3235--edition-2018-12/page-1` to `/page-3` | 3 | 2018-12-18 | "REVISED 12/18/18 – CHANGE NO. 12-18" |
| `ma-3236--edition-2023-12/i` to `/vi` | 6 | 2023-12-01 | "Effective 12/01/2023 – CHANGE NO. 15-23" |

It is the day of the edition, not the day on which each rule first applied.

## Left out

- The heads of MA-3306, MA-3240 and MA-3236 (agency, manual, title, revision line), the page numbers, and MA-3236's line "DocuSign Envelope ID".
- MA-3236, page 1: "Current Change Notice: 15-23" and "Instructions to refer to MA-3421 have been added to the beginning of section V."
- MA-3235, page 1: " – CHANGE NO. 12-18". The day before it stays.

All of this stands in the metadata.

## Reading order

- MA-3306 numbers two sections "VI.": COUNTING INCOME and MAGI BUDGETING. Both stand in row `vi`.
- MA-3306 III.B, the chart: line by line, columns 1 to 6. The question on exceptions stands only in columns 2, 3, 5 and 6.
- MA-3306 III, example tables: a line of x marks loses its columns. The caveat says who is marked in each.
- MA-3306 IV and VI: each table line is a line of the row. The first page of each chart in IV (pages 15 and 27) goes on as plain text. The two lines of rules in VI don't show where a column ends; the caveat says it.
- MA-3240 II.B.1: the file gives "Gross Income (MAGI)" at the end of page 5; it is put back at the top, where the page prints it.
- MA-3235, page 2: the file gives the first two heads in reverse order.

## Comparison with the pages

All 54 pages were read as pictures beside the rows. A second program (pdftotext) counts the same letters and signs on the pages as in the rows, 58,413, and the same 516 numbers; the marks of the 29 lines in the example tables were compared by their place on the page.

## Slips, kept as printed

- MA-3306: III.A.3 prints "request verification is required"; IV prints "may be modify by the court", "coverts to resource" and "Cash support provide by a tax filer"; Emma's example cites "IV.A.3.b.", which is III.A.1.c.2); III.A.2.b cites "b.1. above", which is 2.a; the self-employment entry letters its steps d to i; VII.B sends the reader to MA-3321 for special base periods, and that chart has none; VII.C, on non-representative income, ends "should be used for representative income received"; I.D, VII.B and IX.D name NCHC, which ended in 2023; State Directed Care payments stand among non-countable income with the words "is countable earned income".
- MA-3240: V.E.2 cites "B.4 above", which is D.4; II.A.7 prints "Verification..", "DHB-5097 /5097sp" and "12 calendars days".
- MA-3235, page 3: "That statements must include".
- MA-3236: VI.C.2.c sends the reader to "IV above" for recertification, which is section V.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-26-medicaid-magi-eligibility \
  --manifest manifests/us-nc-manual-medicaid-magi-eligibility.yaml
```

Provisions sha256 `d960b8d10847fc74933de17ce9d700c508af337fdde412fef4981d3ecb28a0fe`, inventory `874eefa9359848d5e1a7fd6eafecf5021f56007fbb329957207aa136170eb010`, coverage `b157242b9697df7a25581512e63ce957739466c12e7b9f95ec9cc582e716cdc4`. They and some texts of the rows stand in `tests/fixtures/new_editions/us-nc-manual-medicaid-magi-eligibility.json`.
