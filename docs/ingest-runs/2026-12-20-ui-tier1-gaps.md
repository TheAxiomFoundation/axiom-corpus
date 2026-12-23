# Unemployment insurance Tier 1 gaps, PolicyEngine-US 2.239.12 (2026-12-20)

Run date: 2026-12-20. Stacked on the UI waves 1, 1b and 2, 3 and 4
(`ingest/ui-benefits-tier1-wave1` … `ingest/ui-benefits-tier1-wave4`). Related issue:
TheAxiomFoundation/axiom-corpus#1050.

## What this run measures

The UI program bundle was rebuilt at policyengine-us 2.239.12 (commit 61671dedbb):
`scripts/export_policyengine_references.py` read 903 UI references from 1,250 parameter and
variable files in `gov/dol` and `gov/states/*/…/unemployment_insurance`, and
`scripts/build_program_bundle.py` wrote `manifests/program-bundles/ui.yaml`. The Tier 1
(screener) list has 726 rows: 713 in scope (6 federal, 707 state, 51 jurisdictions) and 13
excluded by the bundle rules (DOL comparison tables, an akleg browse page, back-year and
data-series sources).

Each Tier 1 row was matched to what the corpus holds on main 40440168c and in the four UI
wave PRs: exact citation path, normalized URL with host aliases, section-level parsers for
the state code hosts (a cited section counts as held when the scope holds that section or
the whole chapter), and file names only within one scope. Rows that were still unmatched were
classified by hand: not needed (DOL tables, BLS/ALFRED data series, adjudication manuals,
calculators, secondary summaries, expired or enacting-only sources), or missing.

| Status | Tier 1 rows |
|---|---|
| Held on main | 35 |
| In the open UI wave PRs, signed | 222 |
| In the open UI wave PRs, unsigned (adapter defects: CA UIC, TX Labor Code, SD title 61) | 12 |
| New in this run | 290 |
| Not needed | 122 |
| Missing, cannot be ingested now (reasons below) | 32 |
| **In scope** | **713** |

## What this run ingests

`docs/coverage/ui-tier1-gaps/2026-12-20-documents.csv` lists all 328 rows that were missing
before this run, with a status:

- `ingest` (286 documents): official free sources, written to
  `manifests/us-<st>-ui-tier1-gaps-<class>.yaml` by
  `scripts/build_ui_tier1_gap_manifests.py` and extracted with `extract-official-documents`
  (149 agency documents, 118 statute documents, 19 regulations). Statute documents are session
  laws (`<st>/statute/session-laws/…`; Illinois `us-il/statute/public-act/104-0839`), statute
  sections and chapters that the wave adapters did not cover (W. Va. Code 21A, RSMo 288,
  ORS 653, MCL 408.934, R.I. Gen. Laws 28-12-3, N.C. Gen. Stat. 96-9.3, Va. Code 60.2-226,
  N.D.C.C. 52-01 and 52-06, 39-A MRSA §102), the cited C.R.S. 2026 title 8 and O.C.G.A. title
  34 PDFs, and three U.S. Statutes at Large pages. Two mirrors are replaced by the official
  text: Utah R994-401 (adminrules.utah.gov) and ARM 24.40.403 (rules.mt.gov).
- `adapter` (2): WAC 192-100 and 192-270, from `extract-washington-wac`.
- `in-pr` (6): already in wave 1b under another URL (8 AAC 85, 19 Del. Admin. Code 1202 twice,
  11.3.300 NMAC, 56 Ill. Adm. Code 2920, Arkansas Act 196 of 2023).
- `same-document` (2): the same file under a second URL (EDD DE 44, RSMo 288.060).
- `blocked` (32): see below.

Whole cited volumes give most of the page records: the 2002 California Statutes volume 6
(1,724 pages), C.R.S. 2026 title 8 (1,654), the 2025 and 2026 Tennessee Code Commission bills
(1,357 and 1,289), Montana Session Laws 2009 volume 1 (1,351) and the 1943 Washington
session-law notes (1,071). PolicyEngine-US cites these volumes by page.

Selectors: the default HTML segmentation dropped the content of a few pages as navigation or
as part of an open `<header>`/`<nav>` element. Those rows name an `html_content_selector`
(and `html_keep_default_drop_selectors` where needed) in the CSV. Three scanned PDFs use
`force_ocr` (DETR MWB 2024 memo, two Vermont annual determinations).

`data/certs/digicert-g5-tls-rsa4096-sha384-2021-ca1.pem` is the DigiCert intermediate that
spl.cde.state.co.us does not send (Colorado State Publications Library).

## Missing rows that this run cannot ingest

| Rows | Jurisdiction | Reason |
|---|---|---|
| 7 | us-ny | N.Y. Labor Law 517, 520–523, 525, 652: nysenate.gov returns a Cloudflare challenge page; the OpenLegislation API needs an API key (an account) |
| 6 | us-ar | Ark. Code 11-10-201, -214, -215, -502, -503, -504 (cited from a mirror): the official code is on LexisNexis (CAPTCHA, terms of use) |
| 1 | us-tn | Tenn. Code 50-7-211 (cited from Justia): same LexisNexis limit; the 2025 and 2026 Code Commission bills in this run hold chapter 50-7 text |
| 3 | us-az | DES information bulletins and UIB-1240A: HTTP 403 access-block page |
| 3 | us-nh | NHES 0177, 0188 and the eligibility page: HTTP 403 access-block page |
| 2 | us-nv | DETR claimant handbook and FAQ: HTTP 403 access-block page |
| 2 | us-nm | DWS handbook and UI tax page: F5 "Request Rejected" page |
| 1 | us-co | FAMLI average weekly wage article: HTTP 403 access-block page |
| 1 | us-tn | LWD support article: HTTP 403 access-block page |
| 1 | us-tx | TWC glossary (apps.twc.texas.gov): JavaScript robot check |
| 1 | us-oh | ODJFS "How UI benefits are calculated": the text loads by JavaScript |
| 1 | us-ct | 2020 ctdol.state.ct.us press release: the page is gone |
| 1 | us-nj | retired NXT gateway link to N.J.S.A. 43:21 |
| 2 | us-ga | Ga. Laws 1991 and 2007 (Digital Library of Georgia scans): not the official publisher |

The access-blocked hosts may answer a browser-impersonation request. This run did not use
browser impersonation or work around a challenge page.

The west-virginia-code adapter writes the chapter token in the scope name
(`…-chapter-21A-article-1A`), which the lock rule refuses (scope parts are lower case), so the
ten cited W. Va. Code sections come from their own pages instead. Fix for a later run: lower
the chapter and article tokens in the adapter's version suffix.

## Rebuild

```bash
B=data/corpus
export REQUESTS_CA_BUNDLE=<certifi + data/certs/*.pem>
uv run python scripts/build_ui_tier1_gap_manifests.py
for m in manifests/us*-ui-tier1-gaps-*.yaml; do
  uv run axiom-corpus-ingest extract-official-documents --base $B --manifest $m \
    --version "$(grep -m1 '^version:' $m | awk '{print $2}')" --allow-incomplete
done
for c in 192-100 192-270; do
  uv run axiom-corpus-ingest extract-washington-wac --base $B --version 2026-12-20-ui-tier1-gaps-regulation-wa \
    --only-title 192 --only-chapter $c --source-as-of 2026-12-20 --expression-date 2026-12-20
done
uv run python scripts/export_policyengine_references.py   # policyengine-us 2.239.12 checkout
uv run python scripts/build_program_bundle.py manifests/program-bundles/programs.config.yaml --only ui
```

Impact analysis: no library code changed in this run.

## Signed 2026-12-20

The 94 scopes (`2026-12-20-ui-tier1-gaps-*`) are signed and locked (recorded command
`rebuild: see docs/ingest-runs/2026-12-20-ui-tier1-gaps.md`), and their 572 new objects are in
R2. `content-check`: 10 navigation findings in 8 scopes (link blocks on CT, DE, FL, HI, MA, PA,
VA and WI agency pages), recorded in `manifests/release-content-baseline.json`. The scopes add
1,159 block-N, 13,889 page-N and 20 upper-case-segment paths; `schema/citation-path.v1.json`
records the measurement. No selector is cut and nothing is published or loaded.
