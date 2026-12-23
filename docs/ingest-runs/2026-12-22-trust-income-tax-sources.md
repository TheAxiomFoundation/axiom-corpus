# 2026-12-22: trust income tax sources, second batch

The first batch ([2026-12-19](./2026-12-19-trust-income-tax.md)) added 26 USC 641 to 643, 651, 661
and 662 and three regulation sections. Encoding them showed what was still missing: paragraph rows
for the net investment income tax regulation, five short regulation sections, and the IRS
instructions that say how a trust's qualified dividends and capital gains are split. This note
covers those, and the pin release that selects them.

## Scopes

| Scope | Rows | What it holds |
| --- | --- | --- |
| `us/regulation/2026-12-22-trust-income-tax-title-26-part-1` | 6 | 26 CFR 1.652(b)-3, 1.661(b)-1, 1.661(b)-2, 1.661(c)-1 and 1.662(b)-1, and the part row |
| `us/regulation/2026-07-24-1401-coordination-repair-title-26-part-1-r2026-12-19-trust-income-tax-consolidated-r2026-12-20-ui-hhapi-consolidated-r2026-12-22-ecfr-paragraphs` | 417 | The 26 CFR part 1 scope of the pin line (382 rows, unchanged) with 35 paragraph rows below 26 CFR 1.1411-3 |
| The same name with `-r2026-12-22-trust-income-tax-consolidated` | 422 | The scope above with the five sections merged in |
| `us/form/2026-12-22-irs-form-1041-instructions` | 114 | IRS instructions for Form 1041 and Schedule D (Form 1041), tax years 2022 and 2025 |

The pin release selects the third and the fourth. The first two are signed and locked too, so the
third can be rebuilt from locked inputs.

## The five sections

They come from the eCFR XML of title 26, part 1 as of 2026-12-17, the file that the first batch
already holds. Nothing was fetched again.

```
axiom-corpus-ingest extract-ecfr --base data/corpus --version 2026-12-22-trust-income-tax \
  --as-of 2026-12-17 --expression-date 2026-12-17 --source-xml <title-26-part-1.xml> \
  --only-title 26 --only-part 1 --section 1.652(b)-3 --section 1.661(b)-1 \
  --section 1.661(b)-2 --section 1.661(c)-1 --section 1.662(b)-1
```

## Paragraph rows below 26 CFR 1.1411-3

`scripts/fetch_ecfr_paragraph_ids.py` read eCFR's page for the section once and recorded its
paragraph blocks in `sources/ecfr-paragraph-ids/title-26-part-1.json` (66 blocks). The builder
(`docs/ecfr-paragraph-units.md`) then added a row for each block it could match to the stored text.

- Paragraphs (a), (b), (e) and (f) and everything below them have rows, 35 in all.
- Paragraphs (c) and (d) hold tables, so the builder refuses them. Their text stays in the section
  row only.
- eCFR gives the examples in (e)(5) no blocks of their own. They stay in the (e)(5) row.

Every row id in this scope is made from the citation path and the scope's version, so all 382 ids
move with the new version. Paths, bodies and headings don't change. The builder used to refuse such
a scope, because it gave each new row an id made from the path alone. It now gives a new row the
kind of id that its section has, and refuses a section whose id is neither kind.

```
python -m scripts.repro.ecfr_paragraph_successors --key title-26-part-1 \
  --evidence sources/ecfr-paragraph-ids/title-26-part-1.json
```

Then the five sections were merged in. The paragraph scope is the incumbent, so every row that the
pin line already had keeps its relative source path:

```
scripts/consolidate_release_scopes.py --base data/corpus --jurisdiction us \
  --document-class regulation --target-version <third scope> \
  --source-version <second scope> --source-version 2026-12-22-trust-income-tax-title-26-part-1 \
  --incumbent <second scope> \
  --include-citation-from 2026-12-22-trust-income-tax-title-26-part-1=<path>   # one per section
```

## IRS instructions for Form 1041

`manifests/us-irs-trust-income-tax-instructions.yaml` reads four PDFs from irs.gov:

| File | Pages | SHA-256 |
| --- | --- | --- |
| [i1041--2022.pdf](https://www.irs.gov/pub/irs-prior/i1041--2022.pdf) | 52 | `83bbe0628f977125dd24327598127c2fb1380685e58223559228ae10a471d806` |
| [i1041--2025.pdf](https://www.irs.gov/pub/irs-prior/i1041--2025.pdf) | 55 | `46b0412208e267bc26c3fd1542983a9a376c2685279286f5e285773b3196ffbb` |
| [i1041sd--2022.pdf](https://www.irs.gov/pub/irs-prior/i1041sd--2022.pdf) | 12 | `dd2201f461241c59659bd0e2c5157b3224e1f43b42361cb840ec0f1be54f9645` |
| [i1041sd--2025.pdf](https://www.irs.gov/pub/irs-prior/i1041sd--2025.pdf) | 13 | `edd9b0d88fac965c62da8e9ba5fb8f7ee18a90a3b57f03bac3cc6ea0fdec97c8` |

The 2025 instructions for Form 1041 are the same bytes as the copy in
`us/form/2026-12-18-hhapi-federal-docs`, which has one row per page. A page row cuts lines in two
and joins unrelated ones, so this scope reads the document again, by form line.

Each tax year has nine documents:

- `i1041-lines`, `i1041-schedule-b`, `i1041-schedule-g` and `i1041-schedule-d` have one row per
  printed heading, for one form line or a few: Form 1041 lines 1 to 8 and 18 to 30, Schedule B,
  Schedule G Part I lines 1a to 2b, and Schedule D lines 1a to 18a.
- Five worksheets are one document each, with the whole worksheet in one row: Qualified Dividends
  Tax, Schedule D Tax, Unrecaptured Section 1250 Gain, 28% Rate Gain and Capital Loss Carryover.

The scope's 114 rows are 86 rows for form lines, 10 for worksheets and 18 document rows, which hold
no text themselves.

These are left out:

- Everything printed before line 1 of Form 1041, of Schedule B and of Schedule D, general
  instructions included. Schedule B's general instructions hold the separate share rule and the
  rule for pooled income funds.
- The general text on deductions and their limits that stands before Form 1041 line 10, and lines 10
  to 15b.
- Schedule G from Part I line 2c to the end of Part II, and the sections "Net Investment Income Tax"
  and "Other Information" that follow it.
- Schedule D lines 18b, 18c, 19, 20, 26 and 45, with the text of Part IV on the capital loss limit
  and of Part V on the tax computation. The worksheets for lines 18b and 18c have their own rows.
- Schedule A, Schedule J and Schedule K-1, and what follows them: the Paperwork Reduction Act notice
  and the index.

Two printed worksheets cut the text for line 18b in three. A row that joined the pieces would show
text that the page does not print in that order. The rest is left out because no encoding needs it yet.

The instructions print nothing of their own for Form 1041 lines 9, 13, 16, 17, 22, 24, 26 and 29.

Instructions are guidance, not law. A rule that takes a method from them should cite them as such.

## Citation-path grammar ratchet

`uppercase_segments` rises by 4, from 21042 to 21046. The four paths are the capital-letter
paragraphs of 26 CFR 1.1411-3(a)(1)(ii): `us/regulation/26/1/1411-3/a/1/ii/A`, `B`, `B/1` and
`B/2`, as eCFR numbers them. The other 150 new paths belong to no irregular family.

## Release selector

`manifests/releases/us-rulespec-2026-12-24-trust-income-tax-sources.json` succeeds
`us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources` (909 to 910 scopes): one scope replaced,
one added. `scripts/repro/us_rulespec_2026_12_24_trust_income_tax_sources.py` composes it, and
`tests/test_us_rulespec_2026_12_24_trust_income_tax_sources.py` checks that every row of the
replaced scope is still there with the same body, heading and relative source path.

It keeps the three withdrawn ME, MI and MN 2026-07-13 recovery scopes under recorded
`manifests/withdrawn-scopes.yaml` exceptions, for the same reason as its base
(TheAxiomFoundation/rulespec-us#1365 closed without a merge). It is a pin release for rulespec-us.
Publish and mirror it; do not activate it.

## Checks

- The third scope against its inputs: 422 rows, which are the 417 of the paragraph scope and the
  five sections. All 382 rows of the pin line's scope are there with the same body and heading.
- The paragraph builder compared every kept row with its predecessor, and each new row's text with
  the text of its section.
- `tests/test_us_rulespec_2026_12_24_trust_income_tax_sources.py` checks the selector, the replaced
  scope and the added rows against the locked files.
- All 96 instruction rows with text were read against the PDF pages. No number, line or footnote is
  wrong or missing. Four small marks of the page layout remain: the heading of the row for Schedule D
  lines 1b, 2, 3, 8b, 9 and 10 lacks the word "Column" before "(h)", Schedule G line 1a has
  "Work- sheet", the 2025 row `making-a-payment` has a space inside a web address, and each 28% Rate
  Gain Worksheet has a line that holds only a period.

## Gate before the pull request leaves draft

The cut replaces a scope, so the guard carry dry run of rulespec-us must report no new refusal
against the release that rulespec-us pins.

Result, 2026-12-22: no new refusal. A one-off GitHub job built this release and its predecessor,
`us-rulespec-2026-12-23-tier1-hhapi-gaps-stable-sources`, with the publish code and a key made in
the job. It built them from commit `f41c54e9d`; the commits after it change only this note, a test
and the changelog. The job then ran `axiom-encode corpus-attestation-carry` for each, with
axiom-encode `63ae16cdb` (the verifier that rulespec-us holds) against rulespec-us `9d7e3ab8e`.
The 1,970 encoding manifests give 1,971 results, because one holds two attestations. Both releases
gave the same status for each result:

| Status | Results |
| --- | ---: |
| Attestation carried | 661 |
| No attestation | 1,309 |
| Malformed | 1 |

The malformed one is the outer attestation of
`us/policies/usda/snap/fy-2024-cola/income-eligibility-standards.json`. Its record of
`known-validation-gaps.yaml` differs from the file in rulespec-us, whichever release is the target.
The attestation nested in the same file's `replacement_manifest` carries.

rulespec-us pins an older release, `us-rulespec-2026-10-29-ecfr-section-text`. The result holds
against that one too, because the only refusal does not depend on the target release.

## After merge

1. Dispatch `publish.yml` on `main` with this release. **Publish only. Do not activate it.**
2. Once that run has succeeded, dispatch `mirror-release.yml` with its run id, this release's name
   and the run's `content_sha256`.
