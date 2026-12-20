# Re-extract UK regulation 73(2A) with the CLML MathML renderer (2026-12-19)

Date: 2026-12-19. Tracking issue: TheAxiomFoundation/axiom-corpus#1061.

## Scope re-extracted

- **Predecessor**: `uk/regulation/2026-11-02-uk-uc-retirement-pension-income` (3 provisions, signed 2026-11-02).
- **Successor**: `uk/regulation/2026-11-02-uk-uc-retirement-pension-income-r2026-12-19-mathml` (3 provisions, complete: 3/3 matched, 0 missing, 0 extra).
- **Sources**: re-extracted directly from the three stored CLML XML captures in `uk/regulation/2026-11-02-uk-uc-retirement-pension-income` (no external network fetch):
  - `uksi/2013/376/regulation-67.xml` (`sha256: 72bcd0b64e6899a1089951d20d752ecf2e8ad78be25b1c1fbe331739416c1d48`)
  - `uksi/2013/376/regulation-73.xml` (`sha256: d8afb040007ed775ae03a9e6664ee57bad1513cbe5685f89988b417251b79f5f`)
  - `uksi/2002/1792/regulation-16.xml` (`sha256: fa0a84efad1bbd805d50fb721dd99de45798914d03c6248e5ed3280490a82d98`)

## Command

```bash
uv run axiom-corpus-ingest extract-uk-legislation --base data/corpus \
  --version 2026-11-02-uk-uc-retirement-pension-income-r2026-12-19-mathml \
  --source-xml data/corpus/sources/uk/regulation/2026-11-02-uk-uc-retirement-pension-income/uksi/2013/376/regulation-67.xml \
  --source-xml data/corpus/sources/uk/regulation/2026-11-02-uk-uc-retirement-pension-income/uksi/2013/376/regulation-73.xml \
  --source-xml data/corpus/sources/uk/regulation/2026-11-02-uk-uc-retirement-pension-income/uksi/2002/1792/regulation-16.xml \
  --source-as-of 2026-11-02 --expression-date 2026-04-06
```

## What changed in the extracted text

- `uk/regulation/uksi/2002/1792/16`: byte-identical body.
- `uk/regulation/uksi/2013/376/67`: byte-identical body.
- `uk/regulation/uksi/2013/376/73` (Universal Credit Regulations 2013 reg 73(2A)): the CLML MathML renderer (#963) preserves the fraction structure in place of the flattened numerator/denominator:
  - Before: `N × ( M × 12 365 )`
  - After: `N × ( (M × 12)/365 )`

All non-version metadata fields (`id`, `citation_path`, `source_url`, `source_sha256`, `source_as_of`, `expression_date`) are unchanged. No new citation paths are introduced (`schema/citation-path.v1.json` baselines unchanged).

## Check of `uk/regulation/2026-06-01-uk-frs-microsim`

Inspected `uk/regulation/uksi/2013/376/73` in `uk/regulation/2026-06-01-uk-frs-microsim`: its body also carries the flattened MathML text (`N\n\n×\n\n\n(\n\n\n\n\nM\n\n×\n\n12\n\n\n\n365\n\n\n\n\n)`). However, `2026-06-01-uk-frs-microsim` carries the scope name as its `expression_date` (`2026-06-01-uk-frs-microsim`), cannot join a `complete-expression-dates-v1` release, and is selected by no UK release selector in `manifests/releases/`. No successor scope is cut for `2026-06-01-uk-frs-microsim`.

## Follow-up

This PR signs and locks the successor scope (`#1061` items 1–2) without modifying any existing release selector. The next UK pin cut can select `uk/regulation/2026-11-02-uk-uc-retirement-pension-income-r2026-12-19-mathml` in place of `uk/regulation/2026-11-02-uk-uc-retirement-pension-income` (`#1061` item 3).
