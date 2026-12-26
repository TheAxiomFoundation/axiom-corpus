# School meals program bundle (2026-12-21)

A new bundle for the National School Lunch and School Breakfast Programs, built
with `scripts/build_program_bundle.py` and the page and reference-unit rules of
axiom-corpus#1092.

## Inputs

- policyengine-us 2.239.12 (commit 61671dedbb7224cc4e0d4f711a3b0043cd55441b),
  folders `gov/usda/school_meals` and `gov/hhs/fpg`: 39 files, 196 references
  (`sources/policyengine-us/school_meals-references.json`). PE has no
  `gov/states` folder for school meals: a state's law joins that state's layer
  by its host.
- The program is federal only in the config (like Head Start); the M1 plan has
  no school-meals documents.

## Result

| | Documents |
|---|---:|
| Screener items | 178 |
| Excluded (13 back-year tables, 4 enacting texts whose codified section is cited, 1 secondary source) | 18 |
| In scope | 160 (30 federal, 130 state, 33 states) |
| In scope and in us-rulespec-2026-12-20-ui-hhapi | 127 |
| In scope, not in the corpus release | 33 (22 federal, 11 state) |

Cited Tier 1 units, counted with the #1092 rule (units with text of
`us-rulespec-2026-12-20-ui-hhapi` at or under a `cited` path of an in-scope
screener item; an item with no `cited` list counts its whole document):

| | Items | Cited units | Units if cited whole |
|---|---:|---:|---:|
| Narrowed to pages, sections or blocks | 78 | 166 | 21,233 |
| Cited whole | 49 | 170 | 170 |
| **All** | **127** | **336** (16 federal, 320 state) | **21,403** |

The cited-whole items are small: 38 of 49 have 3 units or fewer, and the
largest is Minnesota Laws 2023, chapter 18 (25 units). No school-meals
reference is on the `whole_document` fallback list.

The narrowed items are mostly state budget and session-law volumes (New York
budget bills of 1,185 to 1,521 units, the Washington session laws, the Texas
General Appropriations Acts, the Pennsylvania budget book) that PE cites at one
to three pages.

## Changes to shared files

- `addresses.yaml`: four uscode.house.gov addresses join 42 U.S.C. 1758, 1773
  and 47 U.S.C. 1752.
- `reference-units.yaml`:
  - the four uscode.house.gov links with a subsection fragment cite that
    subsection (1758(b)(1)(A), 1758(b)(12)(A), 1773(e)(1)(A), 1752(a)(6)(B));
    each subsection's text was checked;
  - Minnesota Laws 2014, chapter 312 (1,100 blocks) cites blocks 643-650,
    article 19 sections 1-4 (school lunch aid, school breakfast aid, their
    no-fee rules, the appropriations).
- All bundles were rebuilt; only `school_meals.yaml` is new and no other bundle
  file changes.

## Documents not in the corpus release (33)

| Layer | Document |
|---|---|
| federal | nces.ed.gov/programs/statereform/tab5_14.asp |
| federal | nebraskalegislature.gov/laws/statutes.php |
| federal | uscode.house.gov/us/usc/119-124/t42/s11434a/ |
| federal | uscode.house.gov/us/usc/t20/s1087uu/ |
| federal | congress.gov/crs_external_products/R/PDF/R46681/R46681.12.pdf |
| federal | federalregister.gov/documents/2015/07/17/2015-17600/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2016/08/05/2016-18650/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2017/07/28/2017-15956/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2018/07/19/2018-15465/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2019/08/07/2019-16903/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2020/07/22/2020-15764/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2021/07/16/2021-15107/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2022/07/26/2022-15892/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2023/07/07/2023-14313/national-school-lunch-special-milk-and |
| federal | federalregister.gov/documents/2024/07/10/2024-15175/national-school-lunch-special-milk-and |
| federal | fns.usda.gov/cn/covid-19-child-nutrition-response-32 |
| federal | fns.usda.gov/cn/covid-19-child-nutrition-response-59 |
| federal | fns.usda.gov/cn/covid-19-child-nutrition-response-85 |
| federal | fns.usda.gov/cn/covid-19-response-60 |
| federal | govinfo.gov/content/pkg/FR-2025-07-24/pdf/2025-13879.pdf |
| federal | govinfo.gov/content/pkg/PLAW-117publ158/pdf/PLAW-117publ158.pdf |
| federal | irs.gov/pub/irs-prior/i1041sk1--2024.pdf |
| us-ar | adecm.ade.arkansas.gov/ViewApprovedMemo.aspx |
| us-ar | arkleg.state.ar.us/Home/FTPDocument |
| us-ar | opinionstorage.blob.core.windows.net/opinions/2023-031.pdf |
| us-co | leg.colorado.gov/sites/default/files/images/olls/crs2024-title-22.pdf |
| us-de | legis.delaware.gov/SessionLaws/Chapter/GetPdfDocument |
| us-la | legis.la.gov/legis/ViewDocument.aspx |
| us-me | 20-A M.R.S. §6602. School nutrition |
| us-mt | opi.mt.gov/Portals/182/Page%20Files/School%20Nutrition/Meal%20Eligibility/Forms%20and%20Po |
| us-pa | Governor of Pennsylvania press release: universal free breakfast program for Pennsylvania school children (2022-09-09) |
| us-ri | Rhode Island General Assembly: 16-8-10.htm |
| us-wa | app.leg.wa.gov/RCW/default.aspx |

The ten Federal Register notices of 2015-2024 and the 2025 govinfo PDF are the
annual NSLP income eligibility guidelines; the FNS COVID-19 items are
nationwide waivers. Ingesting these is a follow-up.
