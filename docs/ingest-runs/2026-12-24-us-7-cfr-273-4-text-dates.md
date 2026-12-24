# Since when the text of 7 CFR 273.4 stood unchanged

Date: 2026-12-24.

## Why

The rows of 7 CFR 273.4 (citizenship and alien status for SNAP) carry one date, the day they were
captured, 2026-04-29. A rule encoded from a paragraph that states no date can't start before that
day, so a replacement of the landed module would have no value for January to April 2026.

## Source

- eCFR change list: <https://www.ecfr.gov/api/versioner/v1/versions/title-7.json?part=273>, read on
  2026-12-22. Its last entry for 273.4 is 2019-06-14.
- eCFR renderer page of the section on each date of its entries, up to the capture day.

`sources/ecfr-text-history/title-7-part-273.json` keeps the dates, URLs and digests of the whole
part, no source text. The successor holds a copy.

## Scope

`us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs-r2026-12-24-273-4-text-dates`

It is a metadata-only successor of the scope without the last suffix, which was published with
`us-rulespec-2026-12-05-ecfr-273-paragraphs`. `metadata.text_unchanged_since` goes on the 73 rows of
273.4. The other 1,317 rows, and every text, heading, path and `expression_date`, stay the same.

| First day of the unchanged text | Rows of 273.4 |
| --- | ---: |
| 2017-01-01 (start of eCFR's history, the text can be older) | 26 |
| 2017-05-08 | 16 |
| 2019-04-30 | 7 |
| 2019-06-14 | 24 |

## What a release has to do

A release takes this scope in place of
`…-r2026-12-14-ecfr-273-2-8-text-r2026-12-02-ecfr-paragraphs`, never both. That scope kept an older
rendering of 273.4 on purpose, with the footnotes inside the paragraphs and no paragraph rows, so
that the landed module could be carried. Against it, this scope adds the 72 paragraph rows, changes
the text of the 273.4 row and nothing else (a test checks that).

So `us/regulations/7-cfr/273/4.yaml`, whose attestation is for the older text, can't be carried over
the change and needs a replacement. Five more files import that module and depend on the names it
exports, `us/policies/usda/snap/state-plan-composition.yaml` among them, and ten files named
`programs/us-*/snap/fy-2026.yaml` list it.

rulespec-us can pin a release with this scope when both are true:

1. Its axiom-encode has TheAxiomFoundation/axiom-encode#2966 at ae29b311f or later. Before that head
   the footnotes of 273.4 keep every row from its proved date, and a row with the field has no start
   on its capture day either. In the scope without the field, 52 of the 73 rows have that start.
2. The replacement of the module is ready, in the order that axiom-encode's re-pin allowance asks
   for: the allowance, the pin, then the replacement.

## Limits

- The field proves that the text stood. It is not an effective date and not proof that the rule was
  the law. Section 10108 of Public Law 119-21 changed who is eligible on 2025-07-04, and eCFR shows no
  change to 273.4 since. For months from July 2025, 7 U.S.C. 2015(f) can override this text.
- Of the 57 paragraphs without a paragraph below them, axiom-encode#2966 at ae29b311f gives 41 their
  proved date and 7 the capture day. Nine have no start, with or without the field. The field proves
  nothing for a paragraph that prints a date, or for one that stands under text that prints one.
