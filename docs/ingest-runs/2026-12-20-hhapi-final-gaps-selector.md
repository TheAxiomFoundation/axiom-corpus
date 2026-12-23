# Release selector list: household-API final gaps

This file is the complete list for a release cut. It names every scope version that this branch adds, the overlap of each with scopes already on `main`, the ratchet values, and the provenance of every document that came from an Internet Archive capture. Run note: `docs/ingest-runs/2026-12-20-hhapi-final-gaps.md`.

## Scope versions (15)

Each scope is signed (`.axiom/ingest-manifests/`), locked (`.axiom/corpus-locks/`) and pushed to R2. `content-check` on all 15 gives 0 findings. Overlap counts the citation paths that another locked scope already holds: 0 for every scope.

| Scope version | Provisions | Overlap with other locked scopes |
|---|---:|---|
| `us-ca/form/2026-12-20-hhapi-final-gaps` | 5 | 0 |
| `us-ca/guidance/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-me/statute/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-mo/guidance/2026-12-20-hhapi-final-gaps` | 16 | 0 |
| `us-ms/guidance/2026-12-20-hhapi-final-gaps` | 36 | 0 |
| `us-ms/manual/2026-12-20-hhapi-final-gaps` | 26 | 0 |
| `us-nj/guidance/2026-12-20-hhapi-final-gaps` | 3 | 0 |
| `us-ok/guidance/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-pa/guidance/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-sd/regulation/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-tx/guidance/2026-12-20-hhapi-final-gaps` | 290 | 0 |
| `us-tx/rulemaking/2026-12-20-hhapi-final-gaps` | 6 | 0 |
| `us-tx/statute/2026-12-20-hhapi-final-gaps` | 2 | 0 |
| `us-wi/guidance/2026-12-20-hhapi-final-gaps` | 9 | 0 |
| `us/guidance/2026-12-20-hhapi-final-gaps` | 16 | 0 |

Total provisions: 419.

## Ratchet

block_n 112342 to 112404 (+62); page_n 231661 to 231967 (+306); every other family +0.

## Internet Archive provenance (39 documents)

`download_url` is the `id_` capture; the stored payload's SHA-1 equals the archive CDX digest below for every document.

| Citation path | Capture | CDX SHA-1 (base32) | Note |
|---|---|---|---|
| `us-ca/form/sfhsa/working-families-credit-application-ty2022` | 20240630043054 | `S55JEB32YEQAQATW4KP4WL77XYAH7RHB` | |
| `us-ca/guidance/riverside-dpss/general-assistance` | 20210713051521 | `6ICMEL76QMEP24TO4B3QQRIXT7F6HIGG` | |
| `us/guidance/usda/fns/snap-covid-emergency-allotments-phase-3-guidance` | 20251022094347 | `XJSEXEPAS4BEPRD7FDSTT2KRNMWLMNGU` | |
| `us/guidance/usda/fns/csfp-program-fact-sheet-2019` | 20240929150703 | `YNYB7IJL57BEYED5TM2AJS3VQ3S7LIWS` | |
| `us/guidance/usda/fns/csfp-revised-income-guidelines-2024` | 20250207074811 | `VIARRGG5QB6UKCL2I7EZKA2OIZGUACY3` | |
| `us/guidance/usda/fns/snap-covid-19-emergency-allotments-guidance` | 20251117084030 | `MNLIQLJXY4PGXDDLS3BRL7KSWLLH6MZY` | |
| `us-mo/guidance/dss/im-memo/2022-im-143` | 20250418194436 | `NZ7X77GTIZMUMZBOGWBKRFIRRKOM5K32` | |
| `us-mo/guidance/dss/im-memo/2023-im-57` | 20250405043643 | `NMVFZZYGU2IAJOZ5LCOCQHWPVWWPGWCC` | |
| `us-mo/guidance/dss/im-memo/2021-im-70` | 20250417153937 | `FLNJRK7NCSAI5SV7GQ6OGIZZXJXY5RHV` | |
| `us-mo/guidance/dss/im-memo/2022-im-77` | 20250403012039 | `W2KEO7ZS3DXQJCUZ7LIPDEINBB3LHW55` | |
| `us-ms/guidance/dom/annual-report-fy1997` | 20251029123451 | `GHFX3RC24VFEOWIKTRLYF4OE34DL3OHB` | |
| `us-ms/manual/dom/medicaid/appendix-a-4-2016-12` | 20250623221424 | `MJBQOUE3QIOPPHC4M3VURRPCNYXXFMWO` | |
| `us-ms/manual/dom/medicaid/section-101-02-2016-12` | 20251231160811 | `XATYG5HTS3XEWSJ3TU4QDXONW3RLFOMX` | |
| `us-ms/manual/dom/medicaid-eligibility-manual-1999/volume-3/pages-5400-5401` | 20170131173649 | `Y4B5VAJCPH7V7TYZZNZ4DN35B6DH37VA` | |
| `us-ms/manual/dom/medicaid-eligibility-manual-1999/volume-3/pages-7220-7223` | 20240713195848 | `MS74ZVKHQHGOPWEJXZQIS7DXCXFXEIW3` | |
| `us-nj/guidance/dmahs/medically-needy-fact-sheet` | 20260514003440 | `IWPGO74AWOJZKDAXOWGNNZ4JALXBJA2J` | |
| `us-ok/guidance/okdhs/policy-library/oac-317-35-7-40` | 20151029121301 | `72VB5JX5DSJPAHWTGAPVKGGKRP6V7OIZ` | |
| `us-pa/guidance/governor/universal-free-breakfast-announcement-2022-09-09` | 20230116212744 | `SSDOWKXXKAFJDNX2WSTEXPE2GBCCAPNY` | |
| `us-tx/guidance/twc/child-care-maximum-reimbursement-rates-2016` | 20161230070058 | `ZX7OWPXGVXBMAG66TUAIALBTEDTB2EKG` | |
| `us-tx/guidance/twc/wd-letter/27-16` | 20170109002403 | `LSVSBTWWYAYAZ7WY27ROK4QWP4KNX6G3` | |
| `us-tx/guidance/twc/wd-letter/12-18` | 20180904071520 | `5I5O4UMYA73FJHE6JVL3OJHDKJWCDDYL` | |
| `us-tx/guidance/twc/wd-letter/12-18/attachment-1` | 20180904071531 | `K7HZRZZKA2WZTKXKDIJFKQK6DM6Q33NR` | |
| `us-tx/guidance/twc/wd-letter/23-19/attachment-1` | 20221013121927 | `RHVHPMLJSGTS2QGUB5GWIUMDJLZX42RF` | |
| `us-tx/guidance/twc/wd-letter/25-20/attachment-1` | 20221026223739 | `CTOFIUM5WIIVJXQI7L4XBKAUUZXO72Y3` | |
| `us-tx/guidance/twc/child-care-rates-bcy21` | 20210428191842 | `57C6K65IDDJ5XMCJESQHVJOQGAWMMGG7` | |
| `us-tx/guidance/twc/wd-letter/24-21` | 20230923133204 | `NHHMJMWXBKB2EMYDSDF74GH2P7S75S3H` | |
| `us-tx/guidance/twc/wd-letter/24-21/attachment-1` | 20221003184921 | `XUVY6ZF42RMEYB6IDJVXGTQW32CHWV5G` | |
| `us-tx/guidance/wfs-greater-dallas/policy-s0408-change-5` | 20231020221404 | `ZCECJ3TBEXQLQW3MY3VG6DXI5O33E45B` | OCR |
| `us-tx/guidance/wfs-south-texas/parent-share-of-cost-sliding-fee-scale-2023-10-01` | 20240305024759 | `X7FEIM5MFULJSXZVY2E5UIUJH2B522LT` | |
| `us-tx/guidance/twc/wd-letter/24-23/attachment-2` | 20240309105212 | `NHWXVXWBI4YWDQ3KOPNU3APK3XRS5L7E` | |
| `us-tx/guidance/twc/wd-letter/24-23` | 20240309105142 | `5QV5UYKVJHYOWSOUS7JYJJXVYNAWEAU7` | |
| `us-tx/guidance/twc/wd-letter/20-24` | 20250808125157 | `53FHZ6AMALWUGSWZBPFAFK77DGKLHBGX` | |
| `us-tx/guidance/wfs-borderplex/general-board-meeting-2023-09-21` | 20250727031016 | `5GQRI7LFEVO6WGESRY36YFMP3M4JMNII` | |
| `us-tx/guidance/wfs-borderplex/general-board-meeting-2024-11-21` | 20250726193949 | `MDUCUMIRDDRTJ23EUTUDPNDTYQPG4LVY` | |
| `us-tx/guidance/wfs-borderplex/general-board-meeting-2024-09-19-minutes` | 20250726194907 | `YTTIPWG4ZRXMRRIEWMG2A64I7524ADTY` | |
| `us-tx/rulemaking/texreg/2016-09-23/title-40-adopted-rules` | 20170304015504 | `DQ343TJPXZYCMWI6IACFFIS565FTVHGP` | |
| `us-tx/rulemaking/texreg/2022-09-30/title-40-adopted-rules` | 20230806095547 | `BEOARMEVFO2GNXZEKXFY53375CDROO3R` | |
| `us-tx/rulemaking/texreg/2024-12-27/title-10-adopted-rules` | 20250625061143 | `K2C3K54DDGCJGEU4SCX7DOL3MJI725LO` | |
| `us-wi/guidance/dhs/dms-operations-memo/19-26` | 20251031224345 | `C7EV6M5CL7IHK4QLXMSFT5DGBKASOS7Q` | |
