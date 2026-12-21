# Tier 1 documents of the core programs (2026-12-20)

The release selector list (all scope versions, overlap notes, ratchet values and the provenance of every archive capture and OCR read) is in `docs/ingest-runs/2026-12-20-tier1-core-programs-selector.md`.

Date: 2026-12-20

Goal: every in-scope Tier 1 (screener) document of the 13 core programs is in
the corpus, or is excluded with a recorded reason, or is on a dated list with
its blocker. Head Start and housing assistance get a program bundle.

The programs: federal income tax, state income tax, SNAP, Medicaid, CHIP, WIC,
TANF, CCDF, LIHEAP, unemployment insurance (UI), Head Start, Medicare and
housing assistance.

## How "missing" is counted

`econ planning documents` (axiom-encode-economics) counts a Tier 1 document as
missing by axiom-encode's `delivery.scope.bundle_scope` rule:

- an in-scope screener document with no `citation_path` is not ingested;
- a document with a path is ingested only if the corpus has rows with body
  text under that path.

The planning refresh of 2026-12-20 reads the corpus of the encode pin, release
`us-rulespec-2026-12-15` (`bb80d145`). Documents that main holds but that
release does not are counted as missing. Most of the starting gap is that:

| Program | Pin release, main bundles | Main corpus, main bundles | This change |
|---|---:|---:|---:|
| federal-income-tax | 119 | 2 | 0 |
| state-income-tax | 1,445 | 244 | 53 |
| snap | 3 | 3 | 1 |
| medicaid | 13 | 12 | 1 |
| chip | 14 | 13 | 1 |
| wic | 2 | 0 | 0 |
| tanf | 363 | 85 | 24 |
| ccdf | 316 | 31 | 1 |
| liheap | 18 | 0 | 0 |
| ui | 3 | 3 | see below |
| medicare | 7 | 0 | 0 |
| head-start | no bundle | no bundle | 0 |
| housing-assistance | no bundle | no bundle | 1 |

The counts were measured with `bundle_scope` from the planning tool's own
axiom-encode export, on the bundles and the fetched locked provisions. At the
pin the measurement gives the planning tool's numbers exactly.

Corpus units in the Tier 1 scope of each program (`len(scope.units)`). The
last column has the forms rule (decision B, below): without it, federal income
tax has 9,126 units and state income tax 16,491.

| Program | Pin release, main bundles | Main corpus, main bundles | This change |
|---|---:|---:|---:|
| federal-income-tax | 5,206 | 9,126 | 7,949 |
| state-income-tax | 774 | 14,704 | 14,434 |
| snap | 6,747 | 6,920 | 6,945 |
| medicaid | 8,212 | 8,471 | 8,571 |
| chip | 5,893 | 5,976 | 6,082 |
| wic | 234 | 857 | 857 |
| tanf | 7,730 | 15,139 | 15,902 |
| ccdf | 3,108 | 14,447 | 14,855 |
| liheap | 107 | 415 | 422 |
| ui | 1,562 | 1,832 | see below |
| head-start | no bundle | no bundle | 107 |
| medicare | 221 | 582 | 582 |
| housing-assistance | no bundle | no bundle | 348 |

To see these numbers in `econ planning documents`, the planning pin must move
to a release cut from main after this change.

## Program bundles

- `manifests/program-bundles/head_start.yaml` and `housing_assistance.yaml`
  are new. Their references come from policyengine-us 2.239.12
  (`sources/policyengine-us/head_start-references.json`,
  `housing_assistance-references.json`). Head Start: 6 federal screener
  documents. Housing assistance: 20 federal and 8 state screener documents.
- The other programs keep their reference exports. Their bundles are rebuilt
  on main's manifests.
- axiom-encode's `delivery_targets.yaml` lists `head-start` and
  `housing-assistance` with `bundle: null`. To use the new bundles it needs
  `bundle: head_start` and `bundle: housing_assistance` (an axiom-encode change,
  not in this change).

### Builder changes (`scripts/build_program_bundle.py`)

- `container_sections`: a container path (a chapter, subchapter or article)
  that a reference cites stands for its sections. The container rows hold no
  body text, so the bundle names the sections instead.
- `addresses`: the config names `manifests/program-bundles/addresses.yaml`,
  read after the joins, with the fields `same_document`, `document_paths`,
  `not_sources`, `path_moves` and `container_sections`.

### `addresses.yaml`

- 155 `document_paths`: mirror and moved addresses (Justia, legislature pages,
  older annual editions, eclkc and headstart.gov, uscode.house.gov, govinfo
  annual CFR) joined to the section that the corpus holds at the same number
  in the official code, and the documents of this change. 26 more name
  copy-site addresses (Cornell LII, Justia, OSCN) of sections that the corpus
  holds from the official publisher (21 Texas Administrative Code sections,
  Cal. Rev. & Tax. Code 24344, 68 O.S. 2355 and 2357) and two other ilga.gov
  addresses of Public Act 102-0700. Two more join an archived rules.mt.gov
  address of ARM 42.15.524 to its held edition and an older Iowa address to
  its page in the archive-absent scopes, and one joins the OLIS overview of
  Oregon 2026 SB 1507 to its held session law, and two join the ilga.gov
  pages of 35 ILCS 5 to the act (read by `reference_sections`): 186 in all.
- `reference_sections`: five whole code titles or chapters that a code host
  serves at one address (IC titles 6 and 12 on iga.in.gov, NMSA chapter 7 on
  nmonesource.com, Oklahoma title 68 in the oklegislature.gov title PDF, and
  the ilga.gov 35 ILCS 5 act page). The builder used to join every reference
  on such a page to the whole title. It now reads the section from the
  address fragment (the link target), else from every reference title, so
  each reference stands for the sections it names: for example
  `iga.in.gov/.../titles/6#6-3-2-10` is IC 6-3-2-10, and "7-2-18.15 - Working
  families tax credit" is NMSA 7-2-18.15. A bare fragment takes the sections
  a titled reference to the same fragment names. All the named sections are
  held. Two Indiana Code chapters cited by fragment (IC 6-3-2, 47 sections,
  and IC 6-3.1-21, the earned income tax credit, 9 sections) are added to
  `container_sections`.
- 4 `not_sources`, each repealed: 26 U.S.C. 199 (Cornell), 26 U.S.C. 222
  (Bloomberg Tax), La. R.S. 47:298 (Justia) and La. R.S. 47:79 (legis.la.gov).
- 1 `path_move`: 45 CFR 1305.2 to 45 CFR 1301.20 (part 1305 is reserved).
- 20 `container_sections` (1,624 sections in all): 42 CFR 435 subpart D;
  California WIC code nodes 16.7.2 and 16.7.3; Connecticut chapter 319t; DC
  4/chapter-2/subchapter-i and 47/chapter-18/subchapter-iii; Delaware 30/11
  subchapters I and II; Indiana 4-10-22; Michigan chapter 206; Missouri
  chapter 143; Oregon chapters 315 and 316; Rhode Island 40-5.2; South Carolina
  12/6 and 59/2; West Virginia 11/21 and 9/9; Indiana 6-3-2 and 6-3.1-21.
- A whole title or article is not expanded. A reference to Indiana titles 6
  or 12, New Mexico chapter 7 or Oklahoma title 68 that names a section
  resolves to it (`reference_sections`); one that names no section, or names
  a whole Indiana article, stays on the remaining list until the cited
  sections are named.

Note for review: the container expansion raises the screener document counts
of the bundles that cite those chapters (before the forms rule: income_tax
state 1,620 to 2,962; eitc 195 to 561; ctc 85 to 284), because chapters such as
ORS 316 are cited by the EITC and CTC references too. With the forms rule the
counts are income_tax state 2,317, eitc 467 and ctc 247 (with `reference_sections`).

Note for review: the Head Start bundle names 45 CFR 1302.12 as PolicyEngine-US
cites it. The corpus and the rulespec use that section too.

## Scopes added

| Scope | Provisions | Source |
|---|---:|---|
| `us-wa/rulemaking/2026-12-20-tier1-core-programs` | 2 | WSR 26-19-077 (emergency rules, chapters 182-525, 182-525A and 182-525B WAC); the WAC 182-525-0300 reference redirects to the Title 182 disposition page |
| `us-de/guidance/2026-12-20-tier1-core-programs` | 5 | Delaware Healthy Children Program page (DMMA), with the cited flyer address as an archive original |
| `us/guidance/2026-12-20-tier1-core-programs` | 107 | DOE Home Energy Rebates program requirements and application instructions (December 2024) |
| `us-ny/guidance/2026-12-20-tier1-core-programs` | 6 | `manifests/us-ny-medicaid-income-levels-2026.yaml` (merged earlier, never ingested) |
| `us/regulation/2026-12-20-tier1-core-programs-ecfr-title-24-part-5` | 3 | 24 CFR 5.632 |
| `us/regulation/2026-12-20-tier1-core-programs-ecfr-title-24-part-888` | 3 | 24 CFR 888.113 |
| `us/regulation/2026-12-20-tier1-core-programs-ecfr-title-24-part-982` | 3 | 24 CFR 982.514 |
| `us-dc/statute/2026-12-20-tier1-core-programs-title-47` | 2,174 | DC Code title 47 from the DC Council codified XML; 154 sections are new to the corpus, among them subchapter III of chapter 18 |
| `us-va/regulation/2026-12-20-tier1-core-programs` | 2 | 8VAC20-790-30 (child care subsidy program categories); sections 20 and 40 are in wave 6 |
| `us-ca/guidance/2026-12-20-tier1-core-programs-archive` | 55 | DHCS letters 23-03 (2023 FPL) and 25-14 (Non-MAGI asset limit), the Asset Limit Changes page and the Working Disabled Program page, from Internet Archive captures |
| `us-la/guidance/2026-12-20-tier1-core-programs-archive` | 3 | LDH FAQ: LaCHIP Affordable Plan, from an Internet Archive capture |
| `us-ny/guidance/2026-12-20-tier1-core-programs-archive` | 8 | OTDA 16-ADM-06, from an Internet Archive capture |
| `*/2026-12-20-tier1-core-programs-archive-outreach` (13 scopes) | 671 | 32 documents: 31 of wave 6 OUTREACH rows and the DHCS Former Foster Youth page, from Internet Archive captures; see "The archive route" below |
| `us-ks/guidance`, `us-tx/guidance`, `us-az/manual` `/2026-12-20-tier1-core-programs-archive-remaining` | 15 | Topeka and Wichita utility allowance schedules and the Houston Housing Authority payment standards (Internet Archive captures), and the 2023-11-27 Arizona DES "What's Changed" notice read by OCR (`force_ocr`, 300 dpi) |
| `us-il/statute/2026-12-20-tier1-core-programs-archive-remaining` | 2 | 35 ILCS 5/502 (returns and notices), from an Internet Archive capture of the official ILCS file (ilga.gov fails TLS verification for the corpus client); the 35 ILCS 5 references name it |
| `*/2026-12-20-tier1-core-programs-archive-absent` (18 scopes) | 972 | 48 documents of wave 6 ABSENT rows (no longer served by their publishers), from Internet Archive captures; see "The archive route" below |

The DC title 47 coverage reports 2 source items without a provision:
`47-4683` and `47-4684`, which the source carries as bracketed placeholders.

Commands (the signed ingest manifests under `.axiom/ingest-manifests/` record
each one):

- `uv run axiom-corpus-ingest extract-official-documents --base data/corpus --version 2026-12-20-tier1-core-programs --manifest <manifest>` for the WA, DE, US guidance, NY and VA manifests.
- `uv run axiom-corpus-ingest inventory-ecfr --base data/corpus --version 2026-12-20-tier1-core-programs-ecfr --as-of 2026-12-16 --only-title 24 --only-part <part> --section <section>`, then `extract-ecfr` with the same selectors, `--expression-date 2026-12-16 --workers 2`.
- `git clone --depth 1 https://github.com/DCCouncil/law-xml-codified.git` (commit `6231fae42de60c3c498548c489b0ca84ef60353a`, 2026-05-19), then `uv run axiom-corpus-ingest extract-dc-code --base data/corpus --version 2026-12-20-tier1-core-programs --source-dir <clone>/us/dc/council/code/titles --only-title 47 --source-as-of 2026-12-20 --expression-date 2026-05-19`.

Checks: `content-check` on the forty-seven scopes gives 0 findings. `corpus push`
uploaded the new objects to R2 (0 failed).

## Citation-path grammar ratchet

This change raises three families of `schema/citation-path.v1.json` above
the values on `main` (after the merge of `main` on 2026-12-20): `block_n` +396
to 112342, `page_n` +1,354 to 231661 and `uppercase_segments` +1 to 21042
(`us/regulation/24/888/subpart-A`). Every other family is +0. By scope group:
the first nine scopes add 6 blocks (the five Delaware page blocks and the
Virginia section block) and 109 pages (the New York and DOE PDFs); the three
archive scopes add 22 blocks of three HTML pages and 38 pages (the two DHCS
letters and 16-ADM-06); the thirteen archive-outreach scopes add 329 blocks
and 310 pages; the eighteen archive-absent scopes add 37 blocks and 887 pages;
the three archive-remaining scopes add 1 block and 10 pages; the Illinois archive-remaining scope adds 1 block (`block_n` 112342). The counts are the paths of these
scopes that no other fetched locked scope holds, measured with the
validator's predicates. The merged-tree scan runs in PR CI. Grammar,
jurisdiction, document-class and identity-drift checks on these scopes give 0
failures.

## Remaining documents

UI: after the merge of `main`, `ui.yaml` is the bundle that axiom-corpus#1088 rebuilt from PolicyEngine-US 2.239.12. #1088 measures it with its own matcher (host aliases and section parsers for the state code hosts) and lists its 32 missing rows, with reasons, in `docs/ingest-runs/2026-12-20-ui-tier1-gaps.md`. This change adds no UI document, and the UI rows are not in this change's list.

`2026-12-20-tier1-core-programs-remaining.csv` listed the 82 documents that
stayed missing at the merge of #1089, with program, jurisdiction, status, blocker and decision date. The follow-up
`docs/ingest-runs/2026-12-20-tier1-state-lexis-public-access.md` reads 20 Arkansas, Georgia, Mississippi and New Jersey
code sections from the state public-access sites and drops 26 OUTREACH rows; the file now has 56 rows. The counts
below are those at the merge of #1089:

| Status | Count | Meaning |
|---|---:|---|
| OUTREACH | 60 | The publisher blocks the fetcher or publishes only through a paid service (wave 6 decision, 2026-10-06), and the archive route gives no official copy (checked 2026-12-20; the row says why) |
| ABSENT | 14 | The document is gone at the publisher (404 or removed; wave 6 decision, 2026-10-06), and the archive route gives no official copy (checked 2026-12-20; the row says why) |
| WHOLE-TITLE | 5 | References that name no section: one to all of IC title 6, three to NMSA chapter 7, and three to whole Indiana Code articles (6-3, 6-3.1, 6-3.6) |
| BLOCKED | 1 | Housing: PIH-2026-15 (hud.gov answers HTTP 520; the Internet Archive has no capture) |
| OPEN-PR | 2 | Maine 1040ME schedule 1S ty2025 and 1040ES-ME ty2026: held in the scope of open PR #754; maine.gov answers 403 to the plain fetcher |

### The archive route

First for SNAP, Medicaid and CHIP, then for every OUTREACH row.

The publishers of these documents refuse unattended clients (dhcs.ca.gov with
an Incapsula challenge, also on its `wp-content` paths; ldh.la.gov with a
Cloudflare 403; otda.ny.gov with a connection reset). No browser impersonation
or challenge workaround was used. Each document comes from the newest Internet
Archive capture that holds the full document, as in
`manifests/us-az-des-snap-ece-dated-authority.yaml`: `source_url` is the
official address, `download_url` the capture (`id_` form), and the metadata
records the capture, the CDX digest (the stored payload's SHA-1 matches it),
the payload's SHA-256 and its content encoding. Smaller captures that hold the
challenge page were skipped. `source_as_of` is the capture date.

| Document | Capture | Programs |
|---|---|---|
| DHCS letter 23-03 (2023 FPL) | 2025-05-07 | Medicaid, CHIP |
| DHCS letter 25-14 (Non-MAGI asset limit) | 2026-02-26 | Medicaid, CHIP |
| DHCS Asset Limit Changes for Non-MAGI Medi-Cal | 2025-09-03 (newer captures show only a "Resource Has Moved" notice) | Medicaid, CHIP |
| DHCS Working Disabled Program | 2026-10-18 | Medicaid, CHIP |
| LDH FAQ: LaCHIP Affordable Plan | 2026-06-10 | CHIP |
| OTDA 16-ADM-06 | 2025-10-31 | SNAP, TANF |
| DHCS Medi-Cal for Former Foster Youth | 2025-03-16 (read with `html_text_selector`, because its text sits directly in `div` elements) | Medicaid, CHIP |

The same route then went through every OUTREACH row (119 addresses). For
each official address the Internet Archive CDX index was read, and the newest
capture over 2.5 kB that was not a challenge page was downloaded and checked
against its digest. 31 documents came in, in the
`2026-12-20-tier1-core-programs-archive-outreach` scopes:

| Scope | Documents |
|---|---|
| `us-ny/guidance` | OCFS 22-OCFS-ADM-18, 23-OCFS-ADM-18, 24-OCFS-LCM-22, 19-OCFS-LCM-23; OTDA 97 ADM-17, 97 ADM-23, 22-ADM-11, 23-ADM-04, 24-ADM-04, 25-ADM-04, GIS 22 DC052 |
| `us-ny/regulation` | 18 NYCRR parts 404 and 415, as OCFS publishes them |
| `us-ca/statute` | AB 99 (2017), SB 80 (2019) and AB 135 (2021) bill text (read with `html_text_selector`) |
| `us-az/manual`, `us-az/policy` | DES contracted child care provider resources, Cash Assistance income eligibility guidelines, TANF State Plan (2023-10-01) |
| `us-md/guidance` | MSDE child care scholarship rates; Comptroller pension exclusion and "What's New for the Tax Year" |
| `us-il/statute` | Public Act 102-0700; HB 4917 (103rd GA) |
| `us-pa/guidance` | Department of Revenue answers 1470 and 274 |
| `us-oh/manual` | ODJFS Cash Assistance Manual ACT index and ACT 262 |
| `us-mn/manual` | Combined Manual 0018.18 (earned income disregards) |
| `us-vt/guidance` | VT529 benefits |
| `us/statute` | S. 3209 (101st Congress) text |

The copy-site rows (Cornell LII, Justia, FindLaw, Lexis, Westlaw, LegiScan,
American Legal) were checked against the sections that the corpus holds: 22
match and are joined in `addresses.yaml` (above), with the two OSCN pages.
An archive copy of a copy site is not an official source, so none was used
for the other copy-site rows. The OUTREACH rows that stay have no capture,
only challenge or error captures, or a copy-site address.

Last, the same route went through the ABSENT rows (64 addresses that their
publishers no longer serve). 48 documents came in, in the
`2026-12-20-tier1-core-programs-archive-absent` scopes:

| Scope | Documents |
|---|---|
| `us-ma/form` | Form 1 instructions 2011 to 2020 and 2022; 2021 Schedule B and Schedule NTS-L-NR/PY |
| `us-ma/guidance` | EEC interim income eligible child care financial assistance policies (2023-10-01) |
| `us-mi/form`, `us-mi/manual`, `us-mi/guidance` | MI-1040CR-7 claim and booklet, 2021 to 2024; Taxpayer Assistance Manual, 2021 and 2023 editions; Table A 2022 home heating standard allowance; Michigan standard deduction page |
| `us-md/form`, `us-md/guidance` | Form 502CR 2020 to 2022; the 2016 tax table and computation worksheet served at the current_forms address (the PDF's text layer holds the worksheet; the 90,000 to 100,000 table rows are not in it); MSDE scholarship brochure and January 2025 information session |
| `us-ky/form` | Schedule P 1999 and 2000 |
| `us-mt/form`, `us-mt/regulation` | MPTR22, Form 2441-M 2021; ARM 42.15.215, 42.15.217, 42.15.523 (effective 2010-04-30) and 42.4.502 (effective 2017-11-10) |
| `us-sc/form`, `us-sc/guidance` | SC1040ES 2023; the 2022 income tax rebate page |
| `us-ny/guidance` | DTF page on additional child and earned income tax payments |
| `us-ia/guidance` | 2023 changes to Iowa individual income tax |
| `us-ar/guidance` | Arkansas individual income tax brackets, 2014 |
| `us-pa/guidance` | OCDEL maximum child care allowance daily rates (2025-01-01) |
| `us-tx/guidance` | TWC Workforce Development Letter 19-24, Change 1 |
| `us-la/policy` | Louisiana TANF State Plan (2014-01-01) |

Under the forms rule (decision B) the form editions of past tax years leave
the screener tier once they are held, as other back-year editions do; they
stay in the full tier. None of the new paths is held by another locked scope
of the same jurisdiction and class.

Still missing:

- SNAP (1): the FNS simplified homeless housing cost Q&A. The address answers
  404, and the Internet Archive has no capture of it.
- Medicaid and CHIP (1 each): the DHCS "Program descriptions by FPL,
  enclosure 3" page, whose only capture is the challenge page (the 2023
  edition of the same enclosure is pages 6 to 8 of letter 23-03).

UI: the UI corpus work owns `ui.yaml` and this change does not touch it.
The three UI documents (Alabama title 25 chapter 4 and two Oklahoma OSCN
pages) come from the older PolicyEngine-US references. PolicyEngine-US
2.239.12 no longer cites them: it cites Alabama sections 25-4-1, 25-4-3,
25-4-16 and 25-4-71 to 25-4-77, which main holds, and Oklahoma through the
held title 40 PDF. The rebuilt `ui.yaml` in axiom-corpus#1088 drops all three.
That bundle has its own gaps against PolicyEngine-US 2.239.12: 32 cited
documents that cannot be fetched (publisher challenges, LexisNexis-only codes,
access-blocked hosts) and 12 rows that wait on adapter fixes, listed in
`docs/ingest-runs/2026-12-20-ui-tier1-gaps.md` on that PR.

## Forms: decision B (2026-12-20)

PolicyEngine-US cites many tax forms and instructions. In the income_tax
bundle on main, 933 form documents were in scope for Tier 1, and the corpus
holds all but 4 of them (about 5,881 units):

| Tax year | Documents | Units |
|---|---:|---:|
| 2023 or older | 588 | 3,130 |
| 2024 | 134 | 591 |
| 2025 or later | 172 | 2,069 |
| No year | 39 | 91 |

The options were: A, keep every form in Tier 1; B, keep the current-year forms
and exclude the back-year editions with the existing reason "Back-year table:
not current law"; C, exclude all forms from Tier 1 and keep them in the full
tier. Pavel chose B on 2026-12-20.

Rule (`form_tax_years: 2` in `programs.config.yaml`, `form_back_year` in the
builder): a document under a `form/` path whose tax year is before the as-of
year's last two years (so before 2025) is excluded with the back_year reason.
The tax year is the path's `tyYYYY` segment, else the latest year that the
document's title names. A form page with neither is the current edition and
stays in. Like any back_year exclusion, the excluded editions also leave the
full tier, unless the program's manifests bring them in (the state form
manifests do; the federal back-year forms leave the full tier).

Result in Tier 1:

| Bundle | Form editions excluded (federal / state) | Form documents kept (federal / state) |
|---|---:|---:|
| income_tax | 57 / 692 | 37 / 147 |
| eitc | 0 / 101 | 0 / 29 |
| ctc | 5 / 37 | 1 / 14 |

The DC D-40 booklets of tax years 2022 and 2023 leave the remaining list. The
Maine 2025 Schedule 1S and 2026 Form 1040ES-ME are current editions and stay
in Tier 1; open PR #754 holds them.

Note for review: a state whose newest held edition of a form is from 2024 or
before keeps no edition of that form in Tier 1. The rule is by tax year, not by
the newest edition of each form. In income_tax, three states keep no form in
Tier 1 after the rule: Iowa (12 editions excluded), New Hampshire (8) and
Washington (2).

## Not in this change

- No release cut, no Supabase load, no activation.
- The other programs' references stay on their policyengine-us releases; only
  the two new programs use 2.239.12.
- The axiom-encode `delivery_targets.yaml` change and a new planning pin.
