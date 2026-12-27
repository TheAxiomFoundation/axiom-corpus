# Recovering table numbers in three regulation sets, 2026-12-24

Part of #814. The manifests use `^\d{1,3}$` to remove page numbers.
Before #960 this also stripped bare numbers inside a page, including
benefit amounts, list numbers and the 7 in 7 CFR 273.1. With the 7 gone,
the rest of a citation could attach to the heading. The current reader
checks the page margin. Stored rows still need a fresh reading.

## Inputs and expected outputs

Start from the three regulation sets selected by
`us-rulespec-2026-12-24-trust-income-tax-sources`. Append
`-r2026-12-24-table-numbers` to each version.

- CO uses `us-co/2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections-r2026-12-09-ccap-rv12754`. The two CCAP revisions carried the damage forward from the consolidated ancestor. Preserve the 163 rows from other documents.
- DE SNAP uses `us-de/2026-07-17-de-snap-rules`.
- DE TANF uses `us-de/2026-07-03-de-tanf-rules`.

| Set | Rows | Changed | Numbers restored | Provisions SHA-256 | Inventory SHA-256 |
| --- | ---: | ---: | ---: | --- | --- |
| CO | 224 | 2 | 91 | `6fa7c5d411c34eb12e3df3c20f379c19d25f815b157706a1a9d832ba1a98e071` | `fce6cdf0089e869d1a0b16bea10d7ddbd630e1963b1b1058394004979695018f` |
| DE SNAP | 265 | 10 | 61 | `bfa73cd386eb849e8aef89d0b7986d0971bd9d0120b3c7777182c33d74baa47c` | `455cca7b63632f5939feed70c045577d794f2904c523e4a2d24f22dcd0425744` |
| DE TANF | 41 | 2 | 9 | `eeb2b34d788e197553a8f19376308d3fa66247985744f5d64eef7a179828ba10` | `cf02cb7fc8fa53d5107d7424434cd7117510da08e9c7a5f19a3e75a6b7d5f323` |

Each row digest covers UTF-8 `json.dumps([heading, body, metadata], sort_keys=True)`.

| Set | Section | Fields | Numbers | SHA-256 |
| --- | --- | --- | ---: | --- |
| CO | 3.606.1 | body | 61 | `1e451cf8b1d6470e5777fd70adbea532799e0662aa03174e22a41d9b408fe729` |
| CO | 3.609.2 | body | 30 | `cfbdf8148aabacd8c1c8d5c38de9b349f3f4b4eaa7802bb7caa5503a3e089224` |
| DE SNAP | 9013.1 | heading, body | 1 | `076076c60301b938ce3d3c67e4a1210eb61bf792d994c7248b1c69d9bb2e0717` |
| DE SNAP | 9018.2 | body | 9 | `29d3253539dc4684ef2678089241d1dc94ee9e704d14a2de4464a9320c7c9e8a` |
| DE SNAP | 9032 | heading, body | 1 | `e2dd4a9e71893d2f5e54b41978a43fc9959afd219865c736916264ec2d6cbf1a` |
| DE SNAP | 9037 | heading, body | 1 | `874adb4e658c8b607151ffb462dec56a4975514f43bf722733f74a712e40b6d4` |
| DE SNAP | 9055 | heading, body | 3 | `23f19cd9f415e63c41440215e940370ee348a687e8cf87e74e9bb8aff8f7f3b9` |
| DE SNAP | 9060 | heading, body | 29 | `bf1d67aa3a2f5d0ea79b2f83e17edadacb779e680b4333b90cafd5907a7d4ac6` |
| DE SNAP | 9072 | heading, body | 1 | `3c3ba342567fb88bcc301003e0bea2b3598a368599bbd035729cf1d3d6cfac9f` |
| DE SNAP | 9076 | heading, body | 11 | `84cd5cb2d48bfffc2d194a4b5ac1fd95a97fa4d50d5c0b062c4ee665aa3f3dd7` |
| DE SNAP | 9093 | body | 4 | `06bf358c3354b11aa73cd43c08f85fe690a03d3852a969fb120dd560d88c3728` |
| DE SNAP | 9094 | heading, body | 1 | `939b0d417db862ea6369a23293a54dc160592b47ce6d9f2b0813a65cf6eb3aa6` |
| DE TANF | 4006 | heading, body | 1 | `35441742a08f2861b7d1ba5797967e2aff77ab3d2f042f1c17d1b85bf3d23b00` |
| DE TANF | 4007.2 | body | 8 | `59e16a3c4cb7ee99dc824675f66a78d14d866169c9f21cd228a41583275e6682` |

## Reproduce and verify

Run from the repository root with the locked inputs available. Use a fresh
output directory for each invocation. Omit `--scope` to build all three.

```sh
uv sync --extra dev
scratch=$(mktemp -d)
uv run --extra dev python -m scripts.repro.table_number_successors --output "$scratch/all"
uv run --extra dev python -m scripts.repro.table_number_successors --output "$scratch/one" --scope us-de/2026-07-17-de-snap-rules
AXIOM_CORPUS_PARTIAL_TESTS=1 uv run --extra dev pytest -q tests/test_table_number_successors.py tests/test_corpus_documents_page_number_margin.py tests/test_us_co_8_ccr_1403_1_current_edition.py tests/test_us_co_8_ccr_1403_1_sections.py
```

The builder fetches each predecessor and verifies the lock scope, file list,
sizes and hashes. It reads each locked PDF through a temporary manifest.
It checks citation sets, every inventory item and each row field including
individual metadata keys. Only the listed text changes pass. It carries
the original order and source bytes forward, moves source paths and versions,
recomputes versioned Colorado IDs and preserves path-only Delaware IDs.
Coverage must be complete before writing. Existing outputs stop the run.
A failed write rolls back files and directories created by that run.

Tests compare two builds, undo scope changes and check that every text edit
inserts only digits. Replaying the old margin rule recovers the stored text.
Independent PyMuPDF 1.26.7 page reads check the full section text in order,
after accounting for page numbers, headers, imprints, title words and the
second SNAP 9000. Expected word counts are 47,777, 73,686 and 10,222 respectively.
The Colorado ancestor has 250 rows, 189 from other documents, and the same
two repairs.

## Release handoff

The three sets were built on the signing machine on 2026-12-24. Both hashes of each set equal the
table above. Every word of the 14 changed sections was then found in the PDF's own text, in the same
order. What the PDF has besides are running heads and page numbers. The Standards of Assistance chart
of 3.606.1 was also compared with its page by eye. The sets are signed and locked, and the content
check finds nothing in them.

`us-rulespec-2026-12-25-table-numbers` swaps the three sets into
`us-rulespec-2026-12-25-student-loans`. `python -m scripts.repro.us_rulespec_2026_12_25_table_numbers`
prints it. It is a pin release for rulespec-us and isn't activated.

Nine rule files on rulespec-us main (5463bb3a3) are about the changed sections:
`us-co/regulations/9-ccr-2503-6/3.606.1/E.yaml` through `K.yaml`,
`us-co/policies/cdhs/colorado-works/basic-cash-assistance.yaml` and
`us-de/regulations/title-16/4000-financial-responsibility/4007-standards-of-need-and-payment-standard.yaml`.
Every quote of theirs that the old rows held is in the new rows too.

Two sets outside the newest selector remain open in #814.
Colorado `2026-09-14-income-tax-regulations-r2` lost four zeros in one row.
Delaware `2026-09-14-tanf-manual-whole` lost eight numbers in two rows.
