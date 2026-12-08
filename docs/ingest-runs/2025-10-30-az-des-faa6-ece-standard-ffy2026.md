# Arizona DES FAA6.J02B.04 ECE standard, FFY 2026 (185% FPL)

Date: 2026-12-08. Branch `claude/az-des-faa6-ece-standard-ffy2026`, cut from `origin/main` f505429c0.

Scope: `us-az/manual/2025-10-30-az-des-faa6-ece-standard-ffy2026` (1 document, 2 rows).

## Why

The Arizona SNAP expanded categorical eligibility (ECE) gross-income limit is a dollar table by
budgetary-unit size in DES manual FAA6.J02B.04, not a computed percentage. The table in effect from
10/01/2025 to 02/28/2026 is at 185% of the FPL; from 03/01/2026 DES uses the 200% table
(`us-az/manual/des/faa6/na-200-percent-fpl-standard`, axiom-corpus #1013). The corpus holds neither.
This scope adds the 185% table at its own path, so an effective-dated encoding can bind both.

## Official source and access

- Official URL: https://dbmefaapolicy.azdes.gov/FAA6/NA_Expanded_Categorical_Eligibility_Standard.html
- The live DES host answers unattended clients with a Cloudflare challenge (HTTP 403 on 2026-12-08).
  No challenge was passed or bypassed.
- `download_url` is the Internet Archive capture 20251030220702 of the official URL (CDX digest
  BWYO6DKDADII6GV7ZBKWXVJYLWW2OUNO), the convention of `us-az/manual/2026-07-12-az-des-faa6-utility-amounts`
  (#310) and the 2025-10-30 FAA5 manual ingest. `source_as_of` 2025-10-30 is the capture date;
  `expression_date` 2025-10-01 is the page's own "Effective 10/01/2025".

## Dated values in the rows

Block 1, "Effective 10/01/2025", maximum gross monthly income (185% of the current FPL): size 1 $2,413,
2 $3,261, 3 $4,109, 4 $4,957, 5 $5,805, 6 $6,653, 7 $7,501, 8 $8,349, each additional participant $848.

## Results

1 document, 2 rows (document row and `block-1`), coverage complete, 4 corpus files. The citation-path
validator passes on the rows; block_n +1.

## Commands

```bash
uv run axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2025-10-30-az-des-faa6-ece-standard-ffy2026 \
  --manifest manifests/us-az-des-faa6-ece-standard-ffy2026.yaml
```

## Citation-path ratchet

`block_n` 105419 to 105420 (+1, the single `block-1` leaf; the DES pages print no paragraph numbers).
#1013 (+78) landed first on 2026-12-08, so after the merge of main the baseline is 105498 (105497 + 1).
