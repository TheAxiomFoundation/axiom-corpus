# 2026-12-18: household-API partner demand gaps

Date: 2026-12-18, from `main` 5745f40f6.

## Why

axiom-api's encoding queue (`docs/encoding-queue.md` and `data/encoding-queue.json`,
2026-11-10) ranks 25 work packages from partner demand on the PolicyEngine
household API (`data/pe-partner-demand.json`, generated 2026-11-07). The PolicyEngine-US
files behind each queued output (PolicyEngine-US commit 6eac550480) cite their legal
sources. This run matched those references to the corpus and ingested the ones the
corpus did not hold and that an existing adapter covers. The inventory and the counts
are in a separate report; this note records the ingest.

## Scopes

22 scopes, all coverage-complete.

| Adapter | Version | Scope contents | Rows |
| --- | --- | --- | --- |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-7-part-245` | 7 CFR part 245 (free and reduced-price meals), whole part | 17 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-45-part-1301` | 45 CFR part 1301 (Head Start program; see the finding below), whole part | 21 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-45-part-155` | 45 CFR 155.305 | 3 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-45-part-156` | 45 CFR 156.140 | 3 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-24-part-5` | 24 CFR 5.403, 5.603, 5.609, 5.611, 5.628, 5.630 | 9 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-24-part-982` | 24 CFR 982.503, 982.517, 982.604 | 6 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-24-part-81` | 24 CFR 81.17 | 3 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-26-part-1` | 26 CFR 1.6011-8, 1.1341-1, 1.25E-1, 1.30D-4, 1.25A-1 | 6 |
| `extract-ecfr` | `2026-12-18-hhapi-federal-gaps-title-45-part-400` | 45 CFR 400.211 | 3 |
| `extract-usc` + `self_contain_usc_scope.py` | `2026-12-18-hhapi-federal-usc-title-42` | 42 U.S.C. 1758, 1773, 18051 | 449 |
| same | `2026-12-18-hhapi-federal-usc-title-26` | 26 U.S.C. 1341 | 19 |
| same | `2026-12-18-hhapi-federal-usc-title-20` | 20 U.S.C. 1087mm | 4 |
| same | `2026-12-18-hhapi-federal-usc-title-47` | 47 U.S.C. 1752 | 117 |
| same | `2026-12-18-hhapi-federal-usc-title-8` | 8 U.S.C. 1522 | 142 |
| `extract-federal-register` | `2026-12-18-hhapi-nslp-payments-sy2026-27-…` | FR 2026-14252 (2026-07-16), NSLP/SBP national average payments, SY 2026-27 | 3 |
| `extract-federal-register` | `2026-12-18-hhapi-cn-income-eligibility-2026-27-…` | FR 2026-06842 (2026-04-09), Child Nutrition income eligibility guidelines, 2026-27 | 3 |
| `extract-official-documents` | `us/guidance/2026-12-18-hhapi-partner-gaps` | ACF-IM-HS-22-03 (Head Start categorical eligibility for SNAP households) | 3 |
| `extract-official-documents` | `us-ca/policy/2026-12-18-hhapi-partner-gaps` | Medicaid SPA CA-22-0030 approval document | 9 |
| `extract-official-documents` | `us-co/policy/2026-12-18-hhapi-partner-gaps` | Medicaid SPA CO-22-0009 approval document | 9 |
| `extract-official-documents` | `us-ma/policy/2026-12-18-hhapi-partner-gaps` | Medicaid SPA MA-22-0014 approval document | 9 |
| `extract-official-documents` | `us-nc/policy/2026-12-18-hhapi-partner-gaps` | Medicaid SPA NC-22-0012 approval document | 16 |
| `extract-official-documents` | `us-wa/policy/2026-12-18-hhapi-partner-gaps` | Medicaid SPA WA-22-0012 approval document | 11 |

## Commands

eCFR, point in time 2026-12-16 (`--as-of` and `--expression-date`), per title and part:

```bash
uv run axiom-corpus-ingest inventory-ecfr --base data/corpus \
  --version 2026-12-18-hhapi-federal-gaps --as-of 2026-12-16 \
  --only-title <title> --only-part <part> [--section <section> ...]
uv run axiom-corpus-ingest extract-ecfr --base data/corpus \
  --version 2026-12-18-hhapi-federal-gaps --as-of 2026-12-16 --expression-date 2026-12-16 \
  --only-title <title> --only-part <part> [--section <section> ...] [--include-appendices] --workers 2
```

United States Code, OLRC release point 119-154 (current through 2026-12-02), per title:

```bash
uv run axiom-corpus-ingest extract-usc --base data/corpus \
  --version 2026-12-18-hhapi-federal-usc --title <title> \
  --source-zip <scratch>/xml_usc<NN>@119-154.zip \
  --source-as-of 2026-12-18 --expression-date 2026-12-02 \
  --source-url https://uscode.house.gov/download/releasepoints/us/pl/119/154/xml_usc<NN>@119-154.zip \
  --section <section> [--section <section> ...]
uv run python scripts/self_contain_usc_scope.py --base data/corpus \
  --version 2026-12-18-hhapi-federal-usc-title-<title>
```

Release-point zip sha256: title 8 `3df673c2…857f`, title 20 `e9369aec…c02a`,
title 26 `c34378ca…a605`, title 42 `0727cf35…423f`, title 47 `578d5b69…0d82`.

Federal Register:

```bash
uv run axiom-corpus-ingest extract-federal-register --base data/corpus \
  --version 2026-12-18-hhapi-nslp-payments-sy2026-27 --start-date 2026-07-16 \
  --document-type NOTICE --term "National Average Payments/Maximum Reimbursement Rate" \
  --source-as-of 2026-12-18 --expression-date 2026-07-01 --request-delay-seconds 1
uv run axiom-corpus-ingest extract-federal-register --base data/corpus \
  --version 2026-12-18-hhapi-cn-income-eligibility-2026-27 --start-date 2026-04-09 \
  --document-type NOTICE --term "Child Nutrition Programs: Income Eligibility Guidelines" \
  --source-as-of 2026-12-18 --expression-date 2026-07-01 --request-delay-seconds 1
```

Official documents, one manifest per scope:

```bash
uv run axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-18-hhapi-partner-gaps \
  --manifest manifests/<jurisdiction>-hhapi-partner-gaps-<class>-2026-12-18.yaml
```

## Decisions

- Not ingested again: 42 U.S.C. 1395i-2 and 1395w-101. The corpus holds them as
  `us/statute/42/1395i–2` (94 rows) and `us/statute/42/1395w–101` (64 rows), with an en
  dash, in `2026-09-13-medicare-statute-eligibility-premiums-title-42`.
- SPA PDFs: the CA text layer was garbled, so every SPA manifest sets
  `extraction.force_ocr: true`. `expression_date` is the CMS approval date that the
  submission summary prints (CA 2022-05-25, CO 2023-03-14, MA 2022-07-26,
  NC 2022-09-22, WA 2022-06-30).
- The NSLP payments and income eligibility notices take effect 2026-07-01, the start of
  school year 2026-27; that is the expression date.

## Finding: 45 CFR part 1305 is reserved

PolicyEngine-US cites 45 CFR 1305 for Head Start definitions. The eCFR structure at
2026-12-16 shows parts 1302 to 1306 as "[Reserved]", and the Head Start program rules,
eligibility (1301.01) and definitions (1301.20) included, now sit in part 1301. An
extract of part 1305 returned no parts; this run deleted its own empty part-1305
output and ingested part 1301. The corpus still holds the earlier 45 CFR part 1302
(`2026-06-24-title-45-part-1302` and its section-text successor), and rulespec-us
encodes `us:regulations/45-cfr/1302/12` against it.

## Not ingested: publisher blocks

The repository's plain fetcher received access-block pages for these, so they need
outreach or another documented fetch path:

- California DHCS all-county welfare director letters (`dhcs.ca.gov/.../wp-content/uploads/...`):
  ACWDL 20-18, 20-24, 21-31, 22-25, 25-27, and c00-57.
- SSA OACT pages: SSI amounts (`SSIamts`), student earned income exclusion
  (`studentEIE`), and the 2027 COLA fact sheet.

## Citation-path ratchet

The scopes add 537 paths with an uppercase segment and no member of another irregular
family: 526 U.S. Code paragraph designators (for example `us/statute/42/1758/a/1/A`),
8 eCFR subpart containers and 3 26 CFR section numbers (`1.25A-1`, `1.25E-1`,
`1.30D-4`). None of them is in another locked scope. `schema/citation-path.v1.json`
raises `uppercase_segments` from 20235 to 20772. `scripts/validate_citation_paths.py`
on the fetched locked tree of `main` 5745f40f6 plus these scopes: OK (66 non-US files
were absent locally; R2 does not hold them).

The block_n and page_n baselines also rise: block_n 105504 → 105506 and page_n 179727 → 179776 (the SPA, Federal Register and ACF page and block paths). A local run on a partial fetch undercounts: 66 locked files of other jurisdictions hold 6 block-N, 1,034 page-N and 15 uppercase paths, so each baseline here is the local count plus that gap.

## Federal batch (`2026-12-18-hhapi-federal-docs`)

Six scopes from the second round: `us/statute` (15 public laws from govinfo, 3,723 rows), `us/rulemaking` (Federal Register 2026-00755, 2024-18279, 2026-18219; 136 rows), `us/form` (IRS i8889, p4801, f4835, f8814, i1041, p503, p525, iw2w3, p54 for tax year 2025; 618 rows), `us/guidance` (CMS, FNS, HUD, ACF documents; 238 rows), `us-tx/policy` (SPA TX-23-0028) and `us-sc/policy` (SPA SC 22-0004).

- The IRS HTML pages use `html_content_selector: .book`, as the other IRS manifests do. The CMS Part A and B page uses `.field--name-body`.
- The Head Start ERSEA FAQ page returned only page chrome (194 characters), so it is left out.
- `content-check` records one `navigation_body` finding in `us/form` (`iw2w3/block-127`, a one-line cross-reference that the IRS page gives under its own heading); the baseline records it.
- Publisher refusals (HTTP 403 or 404 to the corpus fetcher): the FNS OBBB alien-eligibility memo, the Head Start answer page, SSA `oact/cola/examplemax.html`, the FCC Lifeline and ACP pages. These stay on the outreach list.
- Citation-path ratchet: block_n 105506 → 105758, page_n 179776 → 184181.

## State batch (`2026-12-18-hhapi-state-docs`)

24 scopes: CO, IL, MA, MO, NC, NJ, TX and WA documents for the MyFriendBen screener first, then California (CDSS, EDD, FTB 2025 forms, the 2016 ballot text) and New York (2025 forms, budget bills). The largest scope is `us-wa/statute` (six session laws, 4,905 rows).

- The FCC ACP document DOC-399712A1 is a news release, so it is in `us/guidance/fcc/news-release/`, not in `us/rulemaking`.
- `content-check` records five `navigation_body` findings: breadcrumb blocks at the top of two IDHS manual pages and two DTA pages, and a "Printer-friendly version" block in the Texas family planning manual. The document text follows in the next blocks.
- Fetch failures that stay out: `leginfo.legislature.ca.gov` (bills and code sections) and `www.nysenate.gov` (Tax Law 863 and 870, budget bill S9009-C) refuse the corpus fetcher; `www.ilga.gov` fails TLS verification; `content.leg.colorado.gov`, `tax.colorado.gov`, `leg.colorado.gov` (HB19-1171), `www.mass.gov` (TIR 21-6), the DTA BEACON page, three TWC WD letters, one HHSC bulletin and the CDSS May Revision reference return 403 or 404, or redirect to an error page.
- The official copies that replace secondary-site citations (mass.gov 106 CMR 701 to 705, tax.ny.gov, nj.gov StayNJ, TWC WD 24-23, dssmanuals.mo.gov, the CDE bulletin) returned 403, 404, a bot check or a password page, so no secondary-source replacement is in this batch.
- Citation-path ratchet: block_n 105758 → 106052, page_n 184181 → 190311.

## County, transit and utility batch (`2026-12-18-hhapi-local-docs`)

Three scopes, filed under `guidance` with the issuing body as the agency segment (`us-ca/guidance/orange-county-ssa/...`, `us-ma/guidance/mbta/...`, `us-tx/guidance/workforce-solutions-dallas/...`):

- `us-ca/guidance`: 31 documents, 1,077 rows (Alameda, Contra Costa, Los Angeles, Marin, Orange, San Bernardino, San Mateo and San Francisco general-assistance documents, CPUC decisions and resolutions, PG&E, LADWP and SDG&E tariffs and program pages, Riverside Public Utilities SHARE, Riverside and San Bernardino board attachments).
- `us-ma/guidance`: 3 MBTA reduced-fare pages, 31 rows.
- `us-tx/guidance`: 8 documents, 208 rows (DART, Workforce Solutions board pages and packets, including five live pages that the queue cites through the Wayback Machine, and a Panhandle Regional Planning Commission board packet).
- Left out: images (`.png`) and a legacy `.doc` file; three Legistar and Harris County RIDES URLs that lost their query string; two older board packets and an older San Bernardino GR form when the newer edition is cited; three DART fare pages whose body JavaScript renders (no text in the served HTML); Santa Clara SSA handbook pages, Orange County SSA GR regulation PDFs, two LADWP PDFs, four PG&E tariff PDFs, the Marin pages, one LA DPSS PDF, the Alameda GA regulations, the San Mateo GA page and three Workforce Solutions files, which refused the corpus fetcher (HTTP 403) or returned 404.
- `content-check` records three `navigation_body` findings (two MBTA blocks and one Brazos Valley block made of link lists).

## Live copies of archive citations (`2026-12-18-hhapi-archive-live`)

The queue cites 77 documents only through `web.archive.org`. A check of each live address found 15 that still answer 200. Seven of them were already in the corpus (the MO MHABD appendices, M.G.L. c. 62 § 6, the Panhandle child-care page). This batch adds the live official copies of TWC's Chapter 809 rules (September 2022 revision), TWC WD letter 06-24 change 2, and FTB Publication 1034 (2025); the five live Workforce Solutions pages are in the local batch above. The other 62 live addresses return 403 or 404, so no official copy can be fetched.

## State documents that round one filed under another group (`2026-12-18-hhapi-state-extra`)

Four scopes: `us-co/guidance` (General Assembly bill pages HB22-1414, HB24-1134, HB24-1311), `us-co/rulemaking` (HCPF notice of proposed rules 2022-00181), `us-ma/guidance` (DTA Operations Memo 2025-10, the DOR working-draft TIR on the FY2023 budget) and `us-wy/guidance` (DFS cash assistance income and resource requirements). The Contra Costa GA brochure and both Community Action Partnership of Riverside documents refused the corpus fetcher; the State Library of Massachusetts repository answered 429 (rate limit).

- The CA and TX local locks were dropped and signed again after these additions (the two San Mateo documents now have the paths `media-153295` and `media-156974`).
- Citation-path ratchet for the local, archive-live and state-extra batches: block_n 106052 → 106243, page_n 190311 → 191528.


## All-states batch (2026-12-18-hhapi-allstates)

Scope rule: a state-prefixed output keeps its own state; a federal or federal-state program output (Medicaid, SNAP, TANF, SSI, school meals) takes every state whose sources PolicyEngine-US cites for it. This rule added 354 missing documents to the round-2 count.

- Ingested: 261 documents in 116 scopes (25,319 provisions), signed, locked and uploaded to R2. Medicaid SPAs and 1115 documents go to `us-XX/policy/cms/...`, FNS ABAWD waiver responses to `us/guidance/usda/fns/...`, state documents to `us-XX/{statute,regulation,manual,guidance,form,rulemaking,policy}/<agency>/<document>`.
- Five scanned PDFs (four SPAs and the LACDA utility allowance schedule) use `force_ocr`.
- Not ingested: 87 documents (6 more citations are archive snapshots of a live page that this batch ingests).
  - archive copy only: 24
  - publisher blocks the fetcher: 17
  - secondary copy: 14
  - covered by open PR #763: 3
  - data series: 2
  - secondary publisher: 1
  - publisher does not answer: 1
  - official page not found: 1
  - publisher unknown: 1
  - too broad: 1
  - JavaScript-only or navigation-only page with no document text: 7
  - TLS certificate chain the fetcher cannot verify (ilga.gov JCAR, cga.ct.gov, cn.nysed.gov): 7 documents in three scopes, dropped; publisher timeouts (medicaid.ms.gov, dhr.state.md.us) and a dead host (dpw.state.pa.us): 8 documents; the extraction was not retried with TLS verification turned off.
- Content check: 17 navigation blocks in 8 HTML scopes, recorded in `manifests/release-content-baseline.json`; each of those documents also holds its text.
- Ratchet: block_n 106243 -> 109967, page_n 191528 -> 212843 (local count plus the 6 block-N and 1,034 page-N paths of the 66 locked files that are absent on this machine).

## Recovery batch (2026-12-18-hhapi-recovery)

- TLS: www.twc.texas.gov, www.ilga.gov, www.cga.ct.gov and www.cn.nysed.gov serve no intermediate certificate. The extraction ran with `REQUESTS_CA_BUNDLE` set to the certifi bundle plus each host's intermediate (downloaded from the leaf certificate's AIA "CA Issuers" URL). TLS verification stayed on. ilga.gov then answered 403; the TWC letters answered 404 (moved).
- JavaScript-only pages replaced by the publisher's own PDF copy: Utah Code 26B-3-108 (current version), 20-A M.R.S. 6602, Wis. Stat. ch. 49, Wis. Admin. Code DHS 103, 907 KAR 20:005.
- Ingested: 10 documents in 9 scopes (CT session laws, NY child-nutrition pages, PA SNAP manual appendix A, TN TennCare notice, and the five PDF copies).
- Not recovered: the South Dakota rules API page (served as mislabeled UTF-16), the Marin County news release (access-blocked), and the publishers that refuse the fetcher (403). The browser-impersonation fetch option was refused by the session's permission check, so the 403 publishers stay on the outreach list.
- Content check: 1 navigation block (NY child nutrition page), recorded. Ratchet: block_n 109967 -> 110005, page_n 212843 -> 213475.

## Current editions of Wayback-cited documents (2026-12-18-hhapi-wayback-current)

- 62 dead official URLs that PolicyEngine-US cites through web.archive.org were mapped to their current official edition or successor (4 current, 40 successor, 17 no successor, 1 not found).
- Ingested: 20 documents in 14 scopes, from the official publisher only. Each row's `metadata.cited_archive_originals` lists the dead URLs it replaces. Examples: TWC WD 15-26 and 16-26 (BCY2027 income limits and payment rates) for the old TWC rate letters; Maryland SNAP manual 409 and 212; Iowa Employees' Manual 7-F; N.J.A.C. 10:70 (agency copy) for the NJ medically needy fact sheet; CDE MB 26-03 for MB 25-05; PA SNAP 560.6; OHCA 317:35-7-40.
- Not ingested: successors on hosts that refuse the fetcher (mass.gov 106 CMR 363 and EEC documents, texreg 10 TAC ch. 6, Arkansas SNAP manual, wfsdallas.com); the Vermont 3SquaresVT manual (JavaScript help system); the 2,265-page West Virginia IM manual (too broad); Mississippi Medicaid manual chapters (timeout); the Missouri 1010.000.00 page (password-protected), the Missouri 0865 page (memo list only) and the FNS CSFP 2026 income page (no table in the served HTML). 17 citations have no successor (one-time memos, expired COVID emergency allotment guidance, old Texas Register issues, board meeting records).
- Content check: 1 navigation block (ADPH ALL Babies page), recorded. Ratchet: block_n 110005 -> 110040, page_n 213475 -> 213642.

## Browser-impersonation batch (2026-12-18-hhapi-impersonation)

- The user allowed the repository's `request.browser_impersonation` fallback on 2026-12-18 for publishers that refuse the plain fetcher. 84 blocked documents were retried.
- Ingested: 32 documents in 12 scopes (leginfo.legislature.ca.gov code sections and bills, mass.gov 106 CMR 363 and EEC documents, health.ny.gov GIS charts, nysenate budget bills, azed.gov memos, the Arkansas SNAP manual, Tennessee 1200-13-20, Illinois 89 IAC 120.74 and 120.335, FCC Lifeline and ACP pages, Head Start pages, Colorado CTC/EITC FAQs, Marin County General Relief pages).
- Not ingested: 44 addresses that now return 404 (the files moved: TWC letters, Orange and Santa Clara County SSA handbooks, PG&E tariffs, LADWP, San Bernardino, Alameda, Wichita, LA County, Colorado legislature files and others), 2 still refused (smcgov.org, dhr.maryland.gov), 2 hosts that do not connect (cdss.ca.gov redirect, dhr.state.md.us), and 5 pages with no document text (NY Tax Law 863 and 870 on nysenate.gov; three California bill pages that serve only navigation).
- Content check: 10 navigation blocks in 4 scopes, recorded. Ratchet: block_n 110040 -> 110134, page_n 213642 -> 213882.

## Moved-file batch (2026-12-18-hhapi-moved)

- 42 cited addresses returned 404. Most had not moved: the cited address had lost its letter case, and the hosts match paths by exact case. With the original case restored, the same file loads.
- Ingested: 37 documents in 7 scopes. 33 are the same document at the case-correct address. 4 are current editions: TWC WD 12-26 (rescinds WD 02-20), the Workforce Solutions Alamo BCY2027 parent share of cost chart, the revised FNS OBBB alien eligibility memo (2026-11-19), and the DTA TAFDC dependent care deduction page (probable successor of the cited extended dependent care page).
- Not ingested: WD 19-24 change 1 and WD 20-24 (their successors WD 16-26 and WD 15-26 are already held), Texas Works bulletin 19-08 (HHSC no longer publishes pre-2022 bulletins), Wichita 2025 utility allowances (host refuses; no other copy), and the Massachusetts FY2026 LIHEAP chart (404, no successor found).
- Content check: 1 navigation block, recorded. Ratchet: block_n 110134 -> 110306, page_n 213882 -> 214571.

## Official-route batch (2026-12-18-hhapi-official-routes)

The outreach list (120 documents) was checked for free official copies before any outreach.

- Massachusetts 106 CMR (40 entries): 106 CMR 701, 703, 704 and 705 are already held section by section (`us-ma/regulation/dta/106-cmr/...`, version 2026-06-27-ma-tafdc-regulations), and so is the HEAP income page. The Cornell and legal-aid entries were listed as missing because the recount did not match them to the held sections. One new document: the current TAFDC Table of Need and Payment Standards PDF (September 2026).
- Texas TAC (26 entries): the Secretary of State moved the TAC to texas-sos.appianportalsgov.com. 24 sections were found there, but the viewer is a JavaScript application whose data endpoint refuses non-browser clients, so none could be ingested. 1 TAC 372.307 and 372.605 are not in the current TAC.
- California CCR: five sections ingested from govt.westlaw.com/calregs, the OAL-designated free public copy that the corpus already uses for 18 CCR. Cal. Fam. Code 6500 and Rev. & Tax. Code 24344 ingested from leginfo.
- Other states: four 7 AAC sections (akleg.gov print view), the Arkansas Register Medicare Savings Programs rule and the DHS Medical Services Policy Manual ingested. Already held: Ala. Admin. Code 560-X-25, 10-144 C.M.R. ch. 332, N.J.A.C. 10:70, C.R.S. 39-22-2003, Cal. W&I Code 17000. Not ingested: 23 Miss. Admin. Code Part 103 (medicaid.ms.gov times out), Utah R414-304-9 (JavaScript application), the San Francisco Administrative Code (publisher refuses), N.J.A.C. 18:35-4.3 and Miss. Code 27-35-4 (Lexis only), and summaries with no single official equivalent.
- Content check: 2 navigation blocks, recorded. Ratchet: block_n 110306 -> 110329, page_n 214571 -> 215042.

## Utah rule (2026-12-19-hhapi-ut)

- Utah R414-304-9 was listed as not ingested because the eRules site is a JavaScript application. The rule page `https://adminrules.utah.gov/Rule/975/51/7246/undefined` server-renders the publisher's converted rule HTML, as `us-ut-ssi-state-supplement-rules.yaml` already uses for R414-306-6, so the plain fetcher reads it. The `/api/storage/<file>` download still answers HTTP 500.
- Ingested: section 9 of R414-304 (Date of Last Change June 19, 2025) as `us-ut/regulation/admin-rules/r414/304/9`, with an anchor range from the section 9 heading to the section 10 heading.

## Mississippi Medicaid rule (2026-12-19-hhapi-ms)

- 23 Miss. Admin. Code Part 103 was listed as not ingested because medicaid.ms.gov timed out. The timeouts came from IPv6; over IPv4 the site answers, and the Division of Medicaid now links its rules to the Secretary of State Administrative Code search.
- Ingested: Title 23, Part 103 (Resources, last amended 10/29/2025, system number 226) from `https://www.sos.ms.gov/adminsearch/ACCode/00000226c.pdf`, 155 page rows, as `us-ms/regulation/admin-code/00000226c`, the same pattern as Part 104 in the all-states batch. The cited Rule 1.8 is in this file.
