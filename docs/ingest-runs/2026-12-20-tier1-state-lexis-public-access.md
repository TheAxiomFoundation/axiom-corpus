# Tier 1 state code sections from state public-access sites (2026-12-20)

Follow-up to `docs/ingest-runs/2026-12-20-tier1-core-programs.md` (axiom-corpus#1089). That change left 27 OUTREACH rows whose only official text is a state code that the legislature publishes through a LexisNexis public-access site: the Arkansas Code, the Mississippi Code, the Official Code of Georgia and the New Jersey Administrative Code. PolicyEngine-US cites these sections through Justia, FindLaw or a Lexis document address. This change reads 20 of those sections from the public-access sites and closes 26 of the 27 rows.

Selector list: `docs/ingest-runs/2026-12-20-tier1-state-lexis-public-access-selector.md`.

## Source decision

The user accepted the state Lexis public-access site as the official source for these rows on 2026-12-20. Each legislature links its code to that site:

| State | Code | Entry page | Legislature link |
|---|---|---|---|
| Arkansas | Arkansas Code of 1987 Annotated | <http://www.lexisnexis.com/hottopics/arcode/> | <https://www.arkleg.state.ar.us/> |
| Georgia | Official Code of Georgia Annotated | <http://www.lexisnexis.com/hottopics/gacode/> | <https://www.legis.ga.gov/> |
| Mississippi | Mississippi Code of 1972 | <http://www.lexisnexis.com/hottopics/mscode/> | <https://www.legislature.ms.gov/> |
| New Jersey | New Jersey Administrative Code | <http://www.lexisnexis.com/hottopics/njcode/> | <https://www.nj.gov/oal/> |

The public-access terms allow reuse of section numbers, captions, text and legislative history. They do not cover the Lexis editorial annotations. The Georgia page carries annotations (Annotations, Notes, Research References) after the History block; they were cut from the stored file after capture. The manifest records the hash before the cut (`capture_sha256`) and the stored hash (`stored_sha256`), and the provenance sidecar records both. The other 19 pages have no annotation block.

## Capture

advance.lexis.com answers unattended clients with a robot check, so no HTTP fetch works (recorded blocked in `docs/ingest-runs/2026-09-14-state-tax-statute-ty2026.md`). The capture used the Claude desktop in-app browser:

1. The person accepted the public-access terms and solved the robot check on the first document.
2. For each section, Claude searched the section number on the entry page and opened the result.
3. A script in the page read the rendered section (`innerText` of `section#document`, with navigation links, buttons and the Lexis copyright footer removed) and wrote it as one `<h2>` or `<p>` line per block.
4. The script computed the sha256 in the page. The file was saved through the clipboard, and the hash was checked again on disk.

The stored file is a faithful text rendering of the section, not the byte-for-byte served HTML. No browser impersonation was used. Each manifest header records this method. The files are kept where the corpus locks them (`sources/<scope>/official-documents/`) and read through the manifest's `local_path`, as in `manifests/us-az-des-faa6-utility-allowance-ffy-2027.yaml`. A provenance sidecar per file sits in `provenance/`.

Captures ran from 9:47pm to 10:01pm EST on 2026-12-20. Each page states its currency:

- Arkansas: current through the First Extraordinary Session, 2026.
- Georgia: current through the 2026 Regular and Special Sessions.
- Mississippi: current with legislation from the 2026 Regular and First Extraordinary Sessions.
- New Jersey: current through the New Jersey Register, Vol. 58 No. 23, December 7, 2026.

## Scopes

| Scope version | Documents | Provisions |
|---|---:|---:|
| `us-ar/statute/2026-12-20-tier1-state-lexis-public-access` | 12 | 48 |
| `us-ga/statute/2026-12-20-tier1-state-lexis-public-access` | 1 | 4 |
| `us-ms/statute/2026-12-20-tier1-state-lexis-public-access` | 6 | 24 |
| `us-nj/regulation/2026-12-20-tier1-state-lexis-public-access` | 1 | 4 |

Sections: A.C.A. §§ 26-51-201, 301, 307, 404, 423, 430, 437, 447, 501, 502, 503 and 815; O.C.G.A. § 48-7-27.1; Miss. Code Ann. §§ 27-7-15, 27-7-17, 27-7-18, 27-7-21, 27-7-22.39 and 43-17-1; N.J.A.C. 18:35-2.5.

Citation paths follow the paths the corpus already uses for these codes: `us-ar/statute/26-51-447`, `us-ms/statute/27-7-15` (as `us-ms/statute/27-7-5`), `us-ga/statute/48/48-7-27.1` (as `us-ga/statute/48/48-7-27`) and `us-nj/regulation/njac-18-35/18-35-2.5` (as `us-nj/regulation/njac-10-87/10-87-1.1`). No path overlaps another locked scope.

Checks: `content-check` gives 0 findings on all four scopes. The word count of the extracted provisions matches the stored files within the heading words. The citation-path validator raises `block_n` by 60 (112,342 to 112,402) and no other family; the reason is recorded in `schema/citation-path.v1.json`. All four scopes are signed, locked and pushed to R2 (52 objects).

## Bundles

`manifests/program-bundles/addresses.yaml` maps the 26 cited addresses (Justia, FindLaw and Lexis document addresses) to the 20 held sections. Two Lexis addresses (§§ 26-51-423 and 26-51-437) name an older Lexis version of the section; they map to the current section, as Tier 1 keeps the current law only. The untitled Mississippi Lexis address (`67NM-4K73-CGX8-048B`) is § 27-7-17: PolicyEngine-US cites it in `gov/states/ms/tax/income/deductions/standard/amount.yaml` with that section's title.

The rebuilt bundles change `income_tax.yaml` and `tanf.yaml` only. Missing documents after the rebuild (same counter as the parent run note):

| Program | Before | After |
|---|---:|---:|
| state income tax | 53 | 28 |
| TANF | 24 | 23 |

Every other program is unchanged. UI stays with axiom-corpus#1088.

## Still on the list

`docs/ingest-runs/2026-12-20-tier1-core-programs-remaining.csv` drops the 26 rows and now has 56: 33 OUTREACH, 14 ABSENT, 6 WHOLE-TITLE, 2 OPEN-PR and 1 BLOCKED. The one Lexis-family row that stays is the 2020 Justia page of the whole of A.C.A. title 26, chapter 51, subchapter 3. It cites no single section, so it moves from OUTREACH to WHOLE-TITLE; the corpus holds §§ 26-51-301 and 26-51-307 of that subchapter.
