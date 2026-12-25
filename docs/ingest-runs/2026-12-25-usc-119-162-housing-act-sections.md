# 2026-12-25: current text of 38 housing and banking sections of the U.S. Code

These two scopes hold the current law for sections of titles 12 and 42 that rule files of rulespec-us
cite. Public Law 119-101, the 21st Century ROAD to Housing Act of July 11, 2026, changed 36 of the 38.
The releases for rulespec-us held these sections as text from a bill comparison, which is the law before
that act. A new release may not select such text.

| Scope (`us/statute/`) | Sections | Rows |
| --- | ---: | ---: |
| `2026-12-25-usc-119-162-title-12-housing-act-sections` | 14 | 1,117 |
| `2026-12-25-usc-119-162-title-42-housing-act-sections` | 24 | 1,058 |

- **Title 12:** 1463, 1701x, 1703, 1708, 1761b, 1820, 1823, 1831f, 1852, 3332, 3338, 3342, 3350 and 3702.
  The act didn't change 1463 and 1852.
- **Title 42:** 1437u, 1472, 1474, 1490r, 3535, 3547, 5304, 5305, 5402, 5403, 5408, 11313, 11373, 12704,
  12724, 12742, 12748, 12750, 12753, 12755, 12756, 12771, 12785 and 12838.

## Where the rows come from

Nothing was downloaded or read anew. The rows are cut from two scopes that were stored on December 23:
`2026-12-23-usc-119-162-title-12` and `2026-12-23-usc-119-162-title-42`. They were read from the House's
files of release point `119-162not155`: the law through Public Law 119-162 (December 12, 2026), without
Public Law 119-155. The [run note of that day](2026-12-23-usc-119-162.md) says what the rows leave out and
where they say so.

Each section comes with every row below it, in the same order and with the same words. Only the version
and the path of the source file, which names the version, are new. Each scope keeps its House file
unchanged.

**Why not the stored scopes whole.** They hold 14 more sections, such as 42 U.S.C. 1396a. Other scopes of
the release hold those, and a release refuses the same citation in two scopes.

**The rows of a title.** A scope may not name a parent that it doesn't hold, and `us/statute/12` and
`us/statute/42` already stand in two other scopes of the release. So a section's row names no parent. Its
metadata keeps the title's path as `detached_parent_citation_path`, as the stored rows had it.

## The scope that they replace

`2026-07-15-hr6644-current-law-r2026-07-19-expression-date` has 39 rows, each from another section. Of the
39 sections, 38 are here. 37 of the 39 rows have an official row at the same citation path. Two don't:

| Path in the old scope | Official row |
| --- | --- |
| `us/statute/12/1823/c/4/g/iv` | `us/statute/12/1823/c/4/G/iv`, here. The old row held the whole section. |
| `us/statute/42/1437a/b/4/b` | None of its own. `us/statute/42/1437a/b/4` in `2026-07-19-rulespec-title-42-consolidated` holds its text. |

**42 U.S.C. 1437a isn't current.** That other scope holds the section from the House's release point
`119-102not101`, which leaves Public Law 119-101 out. Section 602(a) of the act changed (b)(4)(B). The
current text is stored in `2026-12-23-usc-119-162-title-42`, and a later release has to take it from there.

## What has to follow

39 rule files of rulespec-us cite the 39 old rows, one each. Their rules follow the law before the act until
they are encoded again. The act became law on July 11, 2026. Its new 42 U.S.C. 5304(b)(7) took effect only on
October 1, 2026. rulespec-us issue 4032 lists the rules that are wrong because of the act.

Before rulespec-us pins a release with these scopes, its waiver ledger needs 17 pending records, one for each
file that would otherwise stop the change: 12 files that pass today and 5 whose present waiver no longer fits.
A waiver can only become active if it was pending on the main branch before.

## Rebuild

```
python -m scripts.repro.us_statute_119_162_housing_act_sections --title 12 --title 42
```

The script checks the two stored scopes against their locks and stops if a section, a row or a parent is
missing. With `--out FOLDER` it writes elsewhere. `tests/test_us_statute_119_162_housing_act_sections.py`
compares every row with the stored one and builds both scopes again to the same bytes.
