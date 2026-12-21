# Release selector list: Tier 1 state code sections from state public-access sites

This file is the complete list for the release cut of this change. It names every scope version that the change adds, the overlap of each with scopes already on `main`, the ratchet values, and the provenance of every document. Run note: `docs/ingest-runs/2026-12-20-tier1-state-lexis-public-access.md`.

## Scope versions (4)

Each scope is signed (`.axiom/ingest-manifests/`), locked (`.axiom/corpus-locks/`) and pushed to R2 (52 objects). `content-check` on all 4 gives 0 findings. Overlap counts the citation paths that another locked scope of the same jurisdiction and document class already holds.

| Scope version | Provisions | Overlap with other locked scopes |
|---|---:|---|
| `us-ar/statute/2026-12-20-tier1-state-lexis-public-access` | 48 | 0 |
| `us-ga/statute/2026-12-20-tier1-state-lexis-public-access` | 4 | 0 |
| `us-ms/statute/2026-12-20-tier1-state-lexis-public-access` | 24 | 0 |
| `us-nj/regulation/2026-12-20-tier1-state-lexis-public-access` | 4 | 0 |

Total: 80 provisions (20 documents, 60 blocks).

## Ratchet

`schema/citation-path.v1.json`: `block_n` 112,342 to 112,402 (+60: the generic HTML extractor carries the text under each heading of the 20 section pages in a `block-N` leaf, three per page: the citation line, the section text and its History). Every other family is +0.

## Documents (20)

Each row's `source_url` is the Lexis document address; it opens only inside a public-access session that starts from the state's entry page (`metadata.public_access_entry_url`). Capture times are 2026-12-20, America/New_York. The sha256 is the hash of the stored file.

| Citation path | Citation | Lexis document | Currency statement on the page | Captured | sha256 |
|---|---|---|---|---|---|
| `us-ar/statute/26-51-201` | A.C.A. § 26-51-201 | `6JP7-Y9G0-R03M-Y2K4-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:58pm EST | `907c0470ffe42837…` |
| `us-ar/statute/26-51-301` | A.C.A. § 26-51-301 | `4WVN-YT90-R03K-V3VY-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:58pm EST | `66d9025cc3106ecd…` |
| `us-ar/statute/26-51-307` | A.C.A. § 26-51-307 | `6FP3-63S0-R03K-4420-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:59pm EST | `0ef2ac84465cc017…` |
| `us-ar/statute/26-51-404` | A.C.A. § 26-51-404 | `62PC-RSG0-R03J-N4PC-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:59pm EST | `4b29dbe0bd118345…` |
| `us-ar/statute/26-51-423` | A.C.A. § 26-51-423 | `6FP9-PTJ0-R03K-V000-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:55pm EST | `c15c634965fbde01…` |
| `us-ar/statute/26-51-430` | A.C.A. § 26-51-430 | `649P-FBD0-R03K-54BT-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:56pm EST | `49f052668a714627…` |
| `us-ar/statute/26-51-437` | A.C.A. § 26-51-437 | `6FP9-R210-R03M-1001-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:55pm EST | `ceb7f2fdd227ed02…` |
| `us-ar/statute/26-51-447` | A.C.A. § 26-51-447 | `4WVP-0VS0-R03J-S4PK-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:54pm EST | `874852d5914809e6…` |
| `us-ar/statute/26-51-501` | A.C.A. § 26-51-501 | `6G24-10R0-R03K-P3S9-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 10:00pm EST | `68d8f8719162df74…` |
| `us-ar/statute/26-51-502` | A.C.A. § 26-51-502 | `4WVP-0VS0-R03J-S4R0-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:56pm EST | `ac695c66540ed0dc…` |
| `us-ar/statute/26-51-503` | A.C.A. § 26-51-503 | `67WT-WP30-R03K-8313-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 10:01pm EST | `bcbb81378eab79bb…` |
| `us-ar/statute/26-51-815` | A.C.A. § 26-51-815 | `5935-80Y0-R03N-0556-00008-00` | Current through the First Extraordinary Session, 2026, including revisions made by the Bureau of Legislative Research under the direction of the Arkansas Code Revision Commission. | 9:57pm EST | `8d09b8f971c5a9e1…` |
| `us-ga/statute/48/48-7-27.1` | O.C.G.A. § 48-7-27.1 | `686Y-XH93-CGX8-00NS-00008-00` | Current through the 2026 Regular and Special Sessions of the General Assembly. | 9:52pm EST | `0030a07de3be02d4…` |
| `us-ms/statute/27-7-15` | Miss. Code Ann. § 27-7-15 | `651C-R2N3-CH1B-T29T-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:50pm EST | `b45d9ebe1b97a431…` |
| `us-ms/statute/27-7-17` | Miss. Code Ann. § 27-7-17 | `67WJ-TWP3-GXF6-8472-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:49pm EST | `16297a5450755470…` |
| `us-ms/statute/27-7-18` | Miss. Code Ann. § 27-7-18 | `8P6B-81N2-8T6X-73MV-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:47pm EST | `f1d51ef140e56f45…` |
| `us-ms/statute/27-7-21` | Miss. Code Ann. § 27-7-21 | `8V3T-78H2-D6RV-H4WK-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:50pm EST | `592f1a7290c31b38…` |
| `us-ms/statute/27-7-22.39` | Miss. Code Ann. § 27-7-22.39 | `6BWT-5HB3-SBDV-2416-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:48pm EST | `082935d488f95164…` |
| `us-ms/statute/43-17-1` | Miss. Code Ann. § 43-17-1 | `65NS-SN83-CGX8-046B-00008-00` | Current with legislation from the 2026 Regular and First Extraordinary Sessions. | 9:49pm EST | `928fc70fc21e56ca…` |
| `us-nj/regulation/njac-18-35/18-35-2.5` | N.J.A.C. 18:35-2.5 | `5XKV-PWB1-F81W-24W7-00008-00` | This file includes all Regulations adopted and published through the New Jersey Register, Vol. 58 No. 23, December 7, 2026 | 9:53pm EST | `c01392db4197c5dc…` |

## Not changed

- The release selector itself (the coordinator owns it).
- `ui.yaml` and the UI rows (axiom-corpus#1088 owns them).
- Nothing is loaded to Supabase.
