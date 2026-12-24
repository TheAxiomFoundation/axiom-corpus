# UK fuel duty continuation order: ingest and release selector

Date: 2026-12-23. SI 2026/1299, the Excise Duties (Surcharges or Rebates) (Hydrocarbon Oils etc.)
Order 2022 (Continuation) and Consequential Amendments Order 2026, was made on 9 December 2026.
It carries the temporary fuel duty cut through June 2027. The scopes of
`docs/ingest-runs/2026-09-27-uk-trading-allowance-fuel-duty-orders.md` predate it, and the schedule
they hold is wrong from 1 January 2027. This run captures the order, so that the supervised encoder
can cite it (TheAxiomFoundation/rulespec-uk#349). It writes no RuleSpec.

## Scope

| Scope | Provisions | Coverage |
| --- | --- | --- |
| `uk/regulation/2026-12-23-uk-fuel-duty-continuation-order` | 3 | complete: 3 sources, 3 matched, 0 missing, 0 extra |

The rows are articles 1 to 3, which is the whole order.

```bash
uv run --extra dev axiom-corpus-ingest extract-uk-legislation \
  --base data/corpus --version 2026-12-23-uk-fuel-duty-continuation-order --source clml \
  --citation uksi/2026/1299/article/1 --citation uksi/2026/1299/article/2 \
  --citation uksi/2026/1299/article/3 \
  --as-of 2026-12-23 --expression-date 2026-12-23
```

legislation.gov.uk has no revised version of the order, so each default `data.xml` redirects to
`/made/data.xml` and each row's `source_url` ends in `/made`. The text of each row equals the text
of its article in the whole order's `https://www.legislation.gov.uk/uksi/2026/1299/made/data.xml`,
fetched the same day. As for other UK rows, the extractor leaves out paragraph numbers and the
article's title.

## What the order changes

- Article 2, in force 1 January 2027: SI 2022/365 "continues in force until the end of 30th June
  2027". Its article 3 deducts 8.63% from the duty payable on unleaded petrol and heavy oil.
- Article 3, in force 31 December 2026: omits articles 1(4), 2 and 8 to 11 of SI 2026/164. Article 8
  would have deducted 3.45% in January and February 2027, and nothing would have applied from
  1 March.

For unleaded petrol and heavy oil, against the standing rate of £0.5795 a litre:

| Products charged with duty | Deduction before SI 2026/1299 | Deduction with it |
| --- | ---: | ---: |
| 1 January to 28 February 2027 | 3.45% | 8.63% |
| 1 March to 30 June 2027 | none | 8.63% |
| from 1 July 2027 | none | none |

The last row says what these orders do. It doesn't cover a change of the standing rates themselves.

## The older rows stay as captured

legislation.gov.uk hasn't applied the order to its revised text of SI 2022/365 and SI 2026/164. On
2026-12-23 the dated versions for 31 December 2026 and 1 January 2027 still show articles 8 to 11 of
SI 2026/164. Its change lists hold all four effects of the order as not yet applied, with these
dates: articles 1(4), 2 and 8 to 11 of SI 2026/164 omitted on 31 December 2026, and SI 2022/365
continued on 1 January 2027. The responses are digested in
`docs/ingest-runs/evidence/2026-12-23-uk-fuel-duty-continuation-order/legislation-gov-uk-feeds-2026-12-23.json`.

So `uk/regulation/2026-09-27-uk-fuel-duty-reduction-orders` still holds the text before the change.
Read its SI 2026/164 rows together with article 3 of this order. When the revised text is out, both
orders need a new capture.

Title searches over the 2026 UK statutory instruments for "surcharges" and "hydrocarbon" return only
this order, SI 2026/164 and SI 2026/555, and the search over 2027 returns none. They can't rule out
an instrument with another title or one that isn't indexed yet.

## Release selector

`manifests/releases/uk-rulespec-2026-12-23-fuel-duty-continuation-order.json`, printed by
`scripts/repro/uk_rulespec_2026_12_23_fuel_duty_continuation_order.py` and checked by
`tests/test_uk_rulespec_2026_12_23_fuel_duty_continuation_order.py`. It is
`uk-rulespec-2026-12-08-trading-allowance-fuel-duty`, the newest cut of the UK line, plus this one
scope: 199 scopes. No scope of that cut carries a path of SI 2026/1299. rulespec-uk still pins the
cut before it, so one re-pin can take both.

Publish it only as a pin release for rulespec-uk; do not activate it.
