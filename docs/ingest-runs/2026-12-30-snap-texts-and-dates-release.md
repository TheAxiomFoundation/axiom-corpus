# 2026-12-30: SNAP law rows, a formula text and printed dates

`us-rulespec-2026-12-30-snap-texts-and-dates` is a pin release for rulespec-us. It carries the scopes of
`us-rulespec-2026-12-26-fourteen-states`, adds one and swaps eight, so it has 1,051 scopes in place of 1,050.
The scopes that are new in it:

| Scope |
| --- |
| `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas` |
| `us/statute/2026-12-27-usc-7-snap-subparagraphs` |
| `us-az/manual/2026-11-24-az-des-snap-screener-pages-r2026-12-27-section-dates` |
| `us-ia/manual/2026-07-17-ia-snap-manual-r2026-12-28-page-dates` |
| `us-mt/manual/2026-07-17-mt-snap-policy-manual-r2026-12-27-section-dates` |
| `us-nj/regulation/2026-07-17-nj-snap-rules-r2026-12-28-section-dates` |
| `us-nm/regulation/2026-07-17-nm-snap-regulations-r2026-12-28-section-dates` |
| `us-or/regulation/2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-27-rule-dates` |
| `us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates` |

## What changes

- 35 rows are new: the subparagraphs of 7 U.S.C. 2014(e)(6) and (k)(4) and of 2015(o)(4), (6) and (7), with their parts.
- 6 rows change their text: 7 CFR 273.10, (a), (a)(1), (a)(1)(iii) and its (A) and (B). eCFR prints two formulas
  there as images, and the stored text had left them out.
- In the other seven swaps no text and no path changes. They write down dates that the publisher prints: 74 rows of
  Arizona's, 421 of Iowa's, 411 of Montana's, 123 of New Jersey's, 313 of New Mexico's, 536 of Oregon's and 67 of
  Vermont's SNAP texts. The run notes of December 27 and 28 say how each date was read, and which rows have none.

## The swaps

- `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs-r2026-12-27-273-10-formulas`
  takes the place of
  `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs`.
- `us-az/manual/2026-11-24-az-des-snap-screener-pages-r2026-12-27-section-dates`
  takes the place of
  `us-az/manual/2026-11-24-az-des-snap-screener-pages`.
- `us-ia/manual/2026-07-17-ia-snap-manual-r2026-12-28-page-dates`
  takes the place of
  `us-ia/manual/2026-07-17-ia-snap-manual`.
- `us-mt/manual/2026-07-17-mt-snap-policy-manual-r2026-12-27-section-dates`
  takes the place of
  `us-mt/manual/2026-07-17-mt-snap-policy-manual`.
- `us-nj/regulation/2026-07-17-nj-snap-rules-r2026-12-28-section-dates`
  takes the place of
  `us-nj/regulation/2026-07-17-nj-snap-rules`.
- `us-nm/regulation/2026-07-17-nm-snap-regulations-r2026-12-28-section-dates`
  takes the place of
  `us-nm/regulation/2026-07-17-nm-snap-regulations`.
- `us-or/regulation/2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-27-rule-dates`
  takes the place of
  `us-or/regulation/2026-09-10-tanf-state-policy-manual-chapter-461-r2026-09-14-150-316-consolidated-r2026-10-07-414-175-consolidated-r2026-12-20-ui-hhapi-consolidated`.
- `us-vt/manual/2026-07-21-vt-3squaresvt-manual-r2026-12-27-section-dates`
  takes the place of
  `us-vt/manual/2026-07-21-vt-3squaresvt-manual`.

## The base

rulespec-us pins `us-rulespec-2026-12-26-fourteen-states`. This release starts from it and not from
`us-rulespec-2026-12-26-federal-tax-texts`, because a pin of that one needs repairs in rulespec-us first. So its nine
new scopes aren't in here. `manifests/selector-lineage-baseline.yaml` records the fork, and that the line continues
through this release. A later release brings the tax scopes in.

## Before you use the texts

- **Hold ten units of 7 U.S.C. by name:** 2014(e)(6)(E); 2014(k)(4)(A) and (B); 2015(o)(4)(A), its (ii) and (C); and
  2015(o)(7)(A), (B), (C) and (E). Public Law 119-21 changed them and prints no effective date for the changes.
  `docs/ingest-runs/2026-12-27-usc-7-snap-subparagraphs.md` has the reasons.
- A date with the kind `section-revision` is the day of an edition, not a day on which a rule took effect.

`scripts/repro/us_rulespec_2026_12_30_snap_texts_and_dates.py` prints the selector again.
