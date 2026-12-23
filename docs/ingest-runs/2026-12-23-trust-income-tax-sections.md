# 2026-12-23: 26 CFR sections on the income tax of trusts

26 CFR part 1 explains 26 USC 641 to 663 in short sections, many of them one paragraph long. The
first two batches ([2026-12-19](./2026-12-19-trust-income-tax.md),
[2026-12-22](./2026-12-22-trust-income-tax-sources.md)) added eight of them. Encoding 26 USC 651
showed that the others are needed too: 26 CFR 1.651(b)-1 says how deductions are allocated, and
gets a rule of its own. This batch adds the 81 sections that were left, so no later encoding stops
for one of them.

## Scopes

| Scope | Rows | What it holds |
| --- | ---: | --- |
| `us/regulation/2026-12-23-trust-income-tax-title-26-part-1` | 82 | The 81 sections and the part row |
| `us/regulation/2026-12-23-trust-income-tax-title-26-part-1-consolidated` | 498 | The base release's 26 CFR part 1 scope (377 rows, unchanged), the 81 sections, and the second batch's five sections and 35 paragraph rows below 1.1411-3 |

The release selects the second. The first is signed and locked too, so the second can be rebuilt
from locked inputs.

## The sections

They come from the eCFR XML of title 26, part 1 as of 2026-12-17, the file that the two earlier
batches hold. Nothing was fetched again.

| Subject | Sections added |
| --- | --- |
| Estates and trusts in general | 1.641(a)-0 to -2, 1.641(b)-1 to -3, 1.641(c)-0 and -1 |
| Deductions and credits | 1.642(b)-1, 1.642(c)-0 to -7, 1.642(d)-1, 1.642(e)-1, 1.642(f)-1, 1.642(g)-1 and -2, 1.642(h)-1 to -5, 1.642(i)-1 and -2 |
| Definitions | 1.643(a)-0 to -2 and -4 to -8, 1.643(b)-1 and -2, 1.643(c)-1, 1.643(d)-1 and -2, 1.643(f)-1, 1.643(h)-1 |
| Simple trusts | 1.651(a)-1 to -5, 1.651(b)-1, 1.652(a)-1 and -2, 1.652(b)-1 and -2, 1.652(c)-1 to -3 |
| Complex trusts and estates | 1.661(a)-1 and -2, 1.662(a)-1 to -4, 1.662(b)-2, 1.662(c)-1 to -4 |
| Special rules | 1.663(a)-1 to -3, 1.663(b)-1 and -2, 1.663(c)-1 to -6 |
| 2-percent floor | 1.67-3 and 1.67-4 |

The earlier batches hold 1.643(a)-3, 1.652(b)-3, 1.652(c)-4, 1.661(b)-1, 1.661(b)-2, 1.661(c)-1,
1.661(c)-2 and 1.662(b)-1.

```
axiom-corpus-ingest extract-ecfr --base data/corpus --version 2026-12-23-trust-income-tax \
  --as-of 2026-12-17 --expression-date 2026-12-17 --source-xml <title-26-part-1.xml> \
  --only-title 26 --only-part 1 --section '1.641(a)-0' ...   # one --section per section above
```

These are left out:

- 1.642(c)-6A, and the temporary regulations 1.67-1T, 1.67-2T and 1.67-3T. Their numbers end in a
  capital letter, and no encoding needs them yet.
- 1.641(a)-0(c) and the like have no rows of their own. A section is one row here. Paragraph rows
  need eCFR's own paragraph marks (`docs/ecfr-paragraph-units.md`), which the XML file doesn't hold.

Then they were merged into the base release's part 1 scope. That scope is the incumbent, so every
row that it already had keeps its relative source path. The rows of the second batch come from the
part 1 scope that the 2026-12-24 release selects:

```
scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction us \
  --document-class regulation --target-version 2026-12-23-trust-income-tax-title-26-part-1-consolidated \
  --source-version <base's part 1 scope> --source-version <2026-12-24 release's part 1 scope> \
  --source-version 2026-12-23-trust-income-tax-title-26-part-1 \
  --incumbent <base's part 1 scope> \
  --include-citation-from <2026-12-24 release's part 1 scope>=<path> \      # one per row, 40
  --include-citation-from 2026-12-23-trust-income-tax-title-26-part-1=<path>  # one per section, 81
```

## Citation-path grammar ratchet

No family rises. None of the 81 new paths has a capital letter, a page or a block.

## Release selector

`manifests/releases/us-rulespec-2026-12-23-trust-income-tax-sections.json` succeeds
`us-rulespec-2026-12-19-trust-income-tax` (440 to 441 scopes): it replaces the 26 CFR part 1 scope
and adds the scope with the IRS instructions for Form 1041 from the second batch.
`scripts/repro/us_rulespec_2026_12_23_trust_income_tax_sections.py` composes it.

It is a side branch. The base is older than the newest release of rulespec-us's pin line, because
the trust income tax encodings read only the base's scopes, and a successor of the newest release
would make them load 469 more. `manifests/selector-lineage-baseline.yaml` records the split.
rulespec-us shouldn't pin this release. The next cut of the pin line
should merge the 82-row scope into its own part 1 scope. If it took the merged scope of this
release, rows that it already holds would move to other source paths.

It keeps the three withdrawn ME, MI and MN 2026-07-13 recovery scopes under recorded
`manifests/withdrawn-scopes.yaml` exceptions, for the same reason as its base
(TheAxiomFoundation/rulespec-us#1365 closed without a merge). Publish and mirror it; do not
activate it.

## Checks

`tests/test_us_rulespec_2026_12_23_trust_income_tax_sections.py` checks the selector and compares
the locked files:

- Every row of the base's part 1 scope (377) is in the new scope with the same body, heading and
  relative source path.
- The new scope adds the 81 sections, the five sections and the 35 paragraph rows, and nothing else.
  Each has the text and heading of the scope that it comes from.

## Gate before the pull request leaves draft

The cut replaces a scope, so the guard carry dry run of rulespec-us must report no new refusal.

Result, 2026-12-23: no new refusal. A one-off GitHub job built this release and its predecessor
with the publish code and a key made in the job. It built them from commit `e3d6ebafd`; the commit
after it changes only this note and the record of the split. The job then ran
`axiom-encode corpus-attestation-carry` for each, with axiom-encode `207f6e062` (the verifier that
rulespec-us holds) against rulespec-us `88499b467`. Both releases gave the same status for each of
the 1,971 results: 661 attestations carried, 1,309 manifests without one, and one malformed. The
malformed one is the same as in the [2026-12-22 run](./2026-12-22-trust-income-tax-sources.md), and
doesn't depend on the target release.
