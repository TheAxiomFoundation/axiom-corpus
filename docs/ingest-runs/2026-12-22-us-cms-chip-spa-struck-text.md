# CHIP state plan amendments: struck-out text

Date: 2026-12-22
Branch `claude/chip-spa-struck-text`, stacked on `claude/state-plan-governed-jurisdiction`
(axiom-corpus#1109).

States send CMS an amended plan with the deleted words struck through. The PDF text layer does not
show the strike, so a page body reads deleted and live text the same way. This run builds a
metadata-only successor of `us/policy/2026-07-05-cms-chip-fcep-spa-r2026-12-22-governed-jurisdiction`
that records the struck text of each page. Its version is
`2026-07-05-cms-chip-fcep-spa-r2026-12-22-struck-text`. No body, citation path or source byte
changes. No publisher traffic.

```bash
uv run --extra dev python scripts/repro/us_cms_chip_spa_struck_text.py
```

## What it records

`struck_spans`, `struck_line_count` and `struck_text_source` on 14 of the 2,235 PDF pages, 179 lines
of the PDF text layer in all. See "Struck text recorded beside the body" in `docs/corpus-pipeline.md`.

A list marker or a table cell can be a line of its own in the text layer. Counted by their height on the
page, the struck lines are 148 printed lines.

| Document | Pages | Struck text-layer lines | Source |
| --- | --- | ---: | --- |
| `al/al-23-0026-rim2` | 20, 21, 22, 23, 38, 42 | 142 | scanned image |
| `al/al-24-0031-fcep-and-al-24-0031-absc` | 18, 20, 21, 22 | 17 | drawn line |
| `mn/mn-chipspa-4` | 26 | 1 | drawn line |
| `mo/mo-15-0009` | 91 | 1 | drawn line |
| `sd/sd-16-0006` | 9, 10 | 18 | scanned image |

On `mn/mn-chipspa-4` page 26 the struck words are the end of the coverage period.

## How the text was found, and the error counts

**Digital pages (2,211).** The `amendment_markup` classifier reads the drawn lines. A run counts only
with two letters or more. That drops lines that touch a page number (Washington 115 and 165), chart
labels (Missouri 12) and a bullet (Missouri 36). It also leaves out one letter that is struck: the "s" of
"has" on page 43 of Alabama 19-0017 and of 21-0022. It does not change the meaning, so it is not recorded.
The struck word "Strikethrough" in the footer of the Missouri pages is the key to their marks and does
not count. The classifier stops on one page, Alabama 19-0017 page 106, where an underline passes
through a superscript. That page was read by eye and has no struck text.

- False: 0. All 6 pages were read by eye.
- Missed: the one letter above, and nothing else found. The rule for scans, run on all 2,211 pages, finds
  5 of the 6 pages and no other. 24 pages without a mark (`random.sample`, seed 20261222) were read by eye:
  none has struck text.
  The independent review searched all pages with two methods of its own and found no other struck text.

**Scanned pages (24, with 1,018 text lines).** All were read by eye, and that reading is what the scope
records: 160 struck lines on 8 pages. A rule on the picture checks the reading. It looks for a thin dark stroke through
the middle of a line that also crosses the space next to a word.

- Found: 125 of the 160 struck lines, with a hit on each of the 8 pages.
- Missed: 35 lines. Most are list markers, short table cells and short lines. The faint print of the two South Dakota
  pages accounts for 7. `SEEN_BY_EYE_ONLY` in the script names them, and the build fails if that list changes.
- False: 0 of the 858 other lines.

The rule was tuned on these same 24 pages, so its counts are not an estimate for other documents. To use it on
another scope, read a sample of that scope by eye first.

## Limits

- The limits of a struck part follow the words of the text layer. On the two South Dakota pages the OCR
  text is badly damaged, and where struck and live text share one OCR word the limit was set by eye.
- In the footer of South Dakota page 10 a date looks partly struck. That is damage from the image compression,
  so it is not recorded.
- Struck text only. Text that a state inserted (underlined or in red) is not marked.
- Only the CHIP plan amendment scope was searched. `us/policy/2026-10-06-w6-federal-cms-state-plans`
  holds similar documents and was not.

## Content baseline

The 40 recorded content findings of the predecessor carry over: the bodies are the same.

## Checks run

- `tests/test_us_cms_chip_spa_struck_text.py` and `tests/test_metadata_successor.py`
  (`AXIOM_CORPUS_PARTIAL_TESTS=1`): 35 passed. They compare every row with its predecessor and the
  build with the locked bytes.
- `moved_rows` of the successor against its predecessor: none.
- `guard-ingested`, `corpus verify --attest`, `content-check --check-baseline`, ruff and mypy: clean.
- An independent review looked at all 14 pages and found every mark right. Its corrections to the build
  checks and to this note are in.
- Guard carry dry run on a local test release (verifier axiom-encode 207f6e06), with this scope in place of
  `2026-07-05-cms-chip-fcep-spa` in the 2026-12-23 release: 1 new refusal, the module under "Release limit".
- Not run: `validate-release` on a selector with the swap.

## Release limit

The limit of axiom-corpus#1109 holds here too. The rulespec-us module
`us/policies/cms/chip-spa/ca/ca-21-0032/summary/block-1` goes from carried to unit-changed when a
release takes either successor, so the release that takes this one needs only one re-encode of it. No
release selector may select this successor until the encoding coordinator confirms that the re-encode
is queued. A release selects one version of the scope: this one replaces the
`-r2026-12-22-governed-jurisdiction` version and holds its keys too.
