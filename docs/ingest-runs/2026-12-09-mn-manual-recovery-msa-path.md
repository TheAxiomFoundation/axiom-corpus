# Minnesota manual recovery scope without the rows misfiled under the MSA path

Date: 2026-12-09. Branch `claude/mn-manual-recovery-msa-path`, cut from `origin/main` 6ff7ae198.

Scope: `us-mn/manual/2026-07-13-recovery-r2026-12-09-msa-path-fix` (1,354 rows), a successor of
`us-mn/manual/2026-07-13-recovery`.

## Why

A source-staleness triage of rulespec-us (2026-12-09) flagged
`us-mn/policies/dhs/combined-manual/0020-21/msa-assistance-standards-2026.yaml` as number_changed. The
module cites `us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01` for the 2026 MSA standards
(person living alone $1,055.00 … personal needs allowance $132). Through the pinned release that path
served the whole Combined Manual, "ISSUE DATE 08/2020" ($844.00, personal needs allowance $104).

## Cause

An ingest error in the July recovery, not in a selector or the extractor:

- `manifests/us-mn-combined-manual.yaml` registers `…/msa-revised-sections-2026-01` for the DHS "MSA
  revised sections, issued 01/2026" PDF
  (`https://www.dhs.state.mn.us/main/groups/county_access/documents/pub/mndhs-073585.pdf`).
  `us-mn/manual/2026-06-27-mn-dhs-msa-revised-sections-2026-01` holds that PDF (9 rows, provisions
  sha256 `f8bdc86c…`, signed). No release of rulespec-us's pin line selects it.
- `us-mn/manual/2026-07-13-recovery`, which every cut of the line selects, holds the whole-manual PDF
  (`dhs-327301.pdf`, sha256 `3f70f7b5…61b5`) twice, 1,354 rows each: once at
  `us-mn/manual/recovery/release-scope-us-mn-manual-2026-05-27-mn-combined-manual` and once, as document
  `us-mn-combined-manual`, at `…/msa-revised-sections-2026-01`. The second copy is the wrong document at
  that path.
- `validate-release` on a selector that adds the 2026-06-27 scope beside the recovery reports
  `duplicate_release_citation` for `…/msa-revised-sections-2026-01` and its pages 1 to 8, so the
  correct scope cannot be selected without this fix.

## Official source check

- `mndhs-073585.pdf`, fetched again on 2026-12-09 with a plain client: HTTP 200, `application/pdf`,
  245,630 bytes, sha256 `d3f5ff517798980e6b4eab7bd273048154768f9a3d62b09de776032d82130506`, the bytes
  the 2026-06-27 scope holds. No new ingest of the PDF is needed.
- Its pages print 0020.21 (ISSUE DATE 01/2026): person living alone $1,055.00, living with others
  $755.33, married couple living alone $1,582.00, with others $1,058.00, pre-1994 couple $1,597.00 and
  $1,321.00; and 0020.24: "MSA: The personal needs allowance is $132."
- The DHS HTML page for 0020.24 (`dDocName=cm_002024`) answers automated clients with a Radware
  CAPTCHA page; it was not passed or bypassed. The PDF above is the official source for $132.

## Build

`scripts/repro/us_mn_manual_recovery_msa_path.py` reads the recovery scope and:

- drops the 1,354 rows and 1,354 inventory items under `…/msa-revised-sections-2026-01` (it checks that
  each is read from the whole-manual copy with sha256 `3f70f7b5…`);
- carries the other 1,354 rows and items; only `version`, the version segment of `source_path`, and
  `id`/`parent_id` change (the recovery derived ids from the path alone; the successor derives them
  from its version);
- copies the source tree file for file. Nothing is fetched or extracted.

```bash
uv run --extra dev python scripts/repro/us_mn_manual_recovery_msa_path.py --base data/corpus
```

## Results

- 1,354 rows, coverage complete. Provisions sha256
  `60e63290e5a1d9a8b5713318ee7e3f6dd1d25a4913371ecf528d72f6398747a7`, inventory
  `2e1c5579d83463a8a7dee9b749a662e0211870286c26b057a3449f1e54aed322`, coverage
  `09777130c06c3e08c25b08296a0bec85109a9c4525305a454d9eb73c99bd8e52`.
- Citation-path ratchet: the successor's paths are a subset of the recovery's; every family is +0.

## Use

A cut of the pin line swaps `us-mn/manual/2026-07-13-recovery` for this scope, one for one, and adds
`us-mn/manual/2026-06-27-mn-dhs-msa-revised-sections-2026-01`. rulespec-us cites no path that the
swap removes other than `…/msa-revised-sections-2026-01`, which the added scope then serves.
