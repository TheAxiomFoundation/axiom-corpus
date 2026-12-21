# 2026-12-20: household-API demand gaps after the recount

Date: 2026-12-20, from `main` c3f06d3c6.

## Why

The household-API demand list of 2026-12-18 (PolicyEngine-US 6eac550480, partner demand to
2026-11-07; run note `2026-12-18-hhapi-partner-gaps.md`) named the documents that the
encoding queue cites. A recount on 2026-12-20 matched every document the first count had
not found against the corpus: every source URL in the US inventories, manifests,
provenance files and bundle address maps, plus citation-path rules for Cornell LII,
Justia and legislature copies of sections the corpus holds. 97 documents stayed missing.
Existing adapters reach 45 of them; this run ingests those 45.

## Scopes

Version `2026-12-20-hhapi-final-gaps`, 15 scopes, 45 documents, 419 rows, all coverage-complete.

| Scope | Documents | Rows |
| --- | ---: | ---: |
| `us-ca/form` | 1 | 5 |
| `us-ca/guidance` | 1 | 2 |
| `us-me/statute` | 1 | 2 |
| `us-mo/guidance` | 4 | 16 |
| `us-ms/guidance` | 1 | 36 |
| `us-ms/manual` | 4 | 26 |
| `us-nj/guidance` | 1 | 3 |
| `us-ok/guidance` | 1 | 2 |
| `us-pa/guidance` | 1 | 2 |
| `us-sd/regulation` | 1 | 2 |
| `us-tx/guidance` | 20 | 290 |
| `us-tx/rulemaking` | 3 | 6 |
| `us-tx/statute` | 1 | 2 |
| `us-wi/guidance` | 1 | 9 |
| `us/guidance` | 4 | 16 |

## Routes

- **Internet Archive captures (39 documents).** 34 documents whose publisher no longer serves
  them at the cited address (TWC letters and rate tables, Texas Register issues, Missouri FSD
  memos, FNS SNAP and CSFP files, OKDHS, Wisconsin DMS, New Jersey DMAHS, the Pennsylvania
  Governor's release, Riverside DPSS, San Francisco HSA, three Texas workforce boards), and
  5 Mississippi Division of Medicaid files that medicaid.ms.gov answers with a bot-check page
  or a timeout. Each `download_url` is the newest capture with the full document
  (`id_` form, so the stored bytes are the archived payload); the payload's SHA-1 matches
  the archive's CDX digest for every document, and `metadata.archive_payload_sha256`
  records the payload. `source_as_of` is the capture date.
- **SD rules API (1).** ARSD 67:46:01:02 from `sdlegislature.gov/api/Rules`, the JSON the
  rule page reads (`extraction.json_html_field: Html`), fetched without browser impersonation.
- **Official page at its correct address (1).** 20-A M.R.S. 6602: the demand list holds a
  lower-case address that the server answers with navigation only; the official address
  uses `20-A`.
- **`request.browser_render` (4).** Texas Utilities Code chapter 55 and three DART fare
  pages, rendered in headless Chrome.
- **OCR (1).** Workforce Solutions Greater Dallas policy S0408 is a scanned file with no text
  layer (`extraction.force_ocr`).

## Renderer change

The DART pages add and remove tracking iframes while the page settles, so reading a child
frame raised `Frame has been detached`. `_render_page_in_browser` now skips a child frame
that the page removed (it has no iframe element left to replace) and raises any other error
as before.

## Extraction settings

- FNS "SNAP COVID-19 Emergency Allotments Guidance": `html_content_selector: main` and
  `html_drop_selectors: [dl.ckeditor-accordion, table]`. The per-month lists of states with
  emergency-allotment extensions are lists of links that `content-check` treats as navigation,
  so they are dropped before the blocks are numbered. The stored source file keeps them; the
  extracted text keeps the page's statement and its list of FNS guidance memos, and the phase 3
  guidance memo is a document of its own in this scope.
- OKDHS OAC 317:35-7-40: `html_content_selector: div.placeholderarea` (the policy text
  without the page's skip link and breadcrumb).
- DART pages: `html_content_selector: [div.extended-section]`.
- 20-A M.R.S. 6602: `html_content_selector: div.MRSSection`, as in the other Maine statute manifests.

## Not ingested (52 of the 97)

| Group | Documents | Reason |
| --- | ---: | --- |
| Not law or no official source | 22 | legal-aid summaries, data series, private Google Drive files, a 4,000-page joint explanatory statement |
| Publisher blocks the fetcher, no usable capture yet | 16 | CA leginfo bill pages, NY Tax Law 863 and 870, an OTDA attachment, TWC letters 02-20 and 20-24 (live addresses), county pages |
| Needs permission or outreach | 11 | 6 DHCS letters and a DHCS estimate; N.J.A.C. 18:35-4.3 and Miss. Code 27-35-4 (published only through LexisNexis); an Arkansas rule; the San Francisco Administrative Code |
| Archive capture unusable | 2 | MO DSS manual 1010.000.00 (the capture is the password page); OKDHS form C-1 (an XFA form whose captures hold only the "requires Adobe Reader" stub) |
| In an open PR | 1 | SSA 2027 COLA fact sheet (axiom-corpus#1037) |

## Terms and robots rules for the non-archive routes

I checked these on 2026-12-21, after the fetch. The fetch used the plain corpus user agent with no browser impersonation, and no page showed a bot check.

| Route | robots.txt | Site terms |
|---|---|---|
| SD rules API (`sdlegislature.gov/api/Rules`), ARSD 67:46:01:02 | Disallows only browser logos, `Unsupported.js` and `/pdfviewer`. The site lists `Rules.xml` as a sitemap. `/api/Rules` is not disallowed. | `/Disclaimer` is a warranty and accuracy disclaimer. It has no clause on automated access or reuse. |
| Texas statutes site (`statutes.capitol.texas.gov`), Utilities Code ch. 55 | None: `/robots.txt` returns the application page. | The Texas Legislative Council site information and privacy policy cover log collection and prohibit attempts to upload, change or damage content. They have no clause on automated reading or reuse. The site also offers a bulk download page. |
| DART fare pages (`www.dart.org/fare/...`), 3 pages | Disallows only `/docs/`. `/fare/` is allowed. | The legal notice has no clause on automated access. It says that "commercial use of the materials ... is prohibited without the written permission of DART", to the extent that Texas law allows. **Flag:** the fare amounts are facts that a public transit authority publishes, and the corpus use is non-commercial. The reviewer can still drop these 3 documents if the reuse clause is a concern. |
| Maine statute page (`legislature.maine.gov/statutes/20-A/...`), 20-A M.R.S. 6602 | Disallows only bill-search pages and `LawMakerWeb`. `/statutes` is allowed. | The disclaimer gives a warranty disclaimer and says that "All copyrights and other rights to statutory text are reserved by the State of Maine". It has no clause on automated access. Other `us-me/statute` scopes on `main` already use the same site and route. |

None of the four forbids automated access, so no scope was taken out.

## Checks

- Citation paths: 419 new paths, 0 pattern failures; block_n +62 (112342 to 112404), page_n
  +306 (231661 to 231967); the ratchet baselines are raised to match.
- `content-check` on the 15 scopes: see the PR.
- `tests/test_browser_render.py`: 18 passed.
