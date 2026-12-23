# uk-rulespec-2026-12-08-trading-allowance-fuel-duty: release selector

Date: 2026-12-08. Selector
`manifests/releases/uk-rulespec-2026-12-08-trading-allowance-fuel-duty.json`, printed by
`scripts/repro/uk_rulespec_2026_12_08_trading_allowance_fuel_duty.py` and checked by
`tests/test_uk_rulespec_2026_12_08_trading_allowance_fuel_duty.py`.

## What it selects

rulespec-uk's corpus pin, `uk-rulespec-2026-11-02-uc-retirement-pension-income` (195 scopes;
rulespec-uk `.axiom/toolchain.toml` on `main` 268bf066c5), plus exactly three scopes. The pin is
also the newest cut of the UK line, so the lineage check resolves it as this selector's
predecessor and finds no fork. On 2026-12-23, when `main` was merged into this selector's branch,
it was still rulespec-uk's pin and still the newest cut.

All three scopes carry signed ingest manifests and lock files, and
`manifests/withdrawn-scopes.yaml` lists none of them. axiom-corpus#759 ingested them
(`docs/ingest-runs/2026-09-27-uk-trading-allowance-fuel-duty-orders.md`):

| Scope | Provisions | Rows |
| --- | --- | --- |
| `uk/statute/2026-09-27-uk-trading-allowance` | ITTOIA 2005 Part 6A Chapter 1, ss. 783A to 783AR | 19 |
| `uk/statute/2026-09-27-uk-fuel-duty-reduction-orders` | Excise Duties (Surcharges or Rebates) Act 1979 ss. 1 and 2 | 2 |
| `uk/regulation/2026-09-27-uk-fuel-duty-reduction-orders` | every article of SI 2022/365, SI 2023/329, SI 2024/300, SI 2025/228, SI 2026/164 and SI 2026/555 | 26 |

That makes 198 scopes, a strict superset of the pin. The scopes let the supervised encoder state
the trading allowance (TheAxiomFoundation/rulespec-uk#348) and the dated fuel duty schedule
(TheAxiomFoundation/rulespec-uk#349).

The composer, `compose_successor`, builds the selector from the pin with `add` and nothing else,
so every pin scope stays as it is. The pin has no base scopes.

## Paths

A re-pin changes no existing resolution. The three scopes hold 47 citation paths. No pin scope
carries any of them, and none is a prefix of a pin path or the reverse (checked against every pin
scope's provision file, 21,796 rows). The selector keeps the pin's quality profile,
`complete-expression-dates-v1`, under which `validate-release` requires every citation path to
be unique across the release. It does not select `uk/statute/2026-06-01-uk-frs-microsim`, which
carries its own `uk/statute/ukpga/2005/5/783A` row; neither does the pin.

The pin selects no withdrawn scope, and neither do the additions, so this selector needs no
withdrawn-scope exception.

## Checks

- The reproducer prints the committed selector byte for byte, writes no file, and refuses a base
  that differs from the committed one or already selects an addition.
- The selector equals the pin plus the three scopes, sorted, and its description names the pin
  first, so the lineage check resolves the pin as its predecessor.
- Each added scope has a signed ingest manifest whose applied files match its lock, holds exactly
  the citation paths the ingest run note lists, and validates alone.
- No pin scope carries an added path.
- `axiom-corpus-ingest validate-release` with corpus data on this selector: `ok`, 198 scopes,
  0 errors and 0 warnings. It reports one notice, the baselined `navigation_body` finding of
  `uk-broxtowe/manual/2026-09-05-broxtowe-council-tax-reduction-2026-2027`, which the pin already
  carries. The result is from CI's `Validate named release selectors` job on 2026-12-23
  ([job 158833080131](https://github.com/TheAxiomFoundation/axiom-corpus/actions/runs/51404744318/job/158833080131),
  axiom-corpus#1132 at 9af365f7ab), which passed all 182 tracked selectors. It was not run
  locally: 12 of the release's 1,209 locked files are only in R2, which needs credentials.
- That CI job repeats the deep validation on every push.

## After merge

1. Dispatch `publish.yml`, then `mirror-release.yml`. **Publish only. Do not activate it.** It
   serves as a pin release for rulespec-uk; see `docs/named-release-publication.md`.
2. Re-pin rulespec-uk to this release. Three files pin the corpus: `.axiom/toolchain.toml`
   (`axiom_corpus_release` and `axiom_corpus_release_content_sha256`),
   `.axiom/workflow-toolchain.toml` (`axiom_corpus_ref`) and
   `.github/workflows/repository-checks.yml` (`axiom-corpus-ref`).
   `.github/workflows/bulk-encode.yml` reads the commit from `.axiom/workflow-toolchain.toml`, so
   it needs no edit. `docs/uk-ctr/README.md` names the pinned release and its scope count.
3. Encode the trading allowance and the fuel duty schedule, each through a signed-encoder
   dispatch.
