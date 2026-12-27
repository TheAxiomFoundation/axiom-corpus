# New Zealand legislation with publisher spans

This run adds the publisher's label, heading, citation and reference positions to
every stored row with a body in six New Zealand legislation scopes.
`docs/nz-publisher-spans.md` says what the positions are and when a row is refused
them. It made no publisher request: every row is read again from the XML that its
scope already retains.

Each new scope's version is the old one followed by `-r2026-12-22-publisher-spans`.

| Predecessor scope | Rows | Rows with a body | Positions | Refused rows |
| --- | ---: | ---: | ---: | ---: |
| `nz/statute/2026-06-16-rulespec-nz-pco` | 9,519 | 9,273 | 127,927 | 56 |
| `nz/regulation/2026-06-16-rulespec-nz-pco` | 652 | 568 | 7,802 | 2 |
| `nz/statute/2026-07-19-rulespec-nz-pco` | 463 | 442 | 5,092 | 5 |
| `nz/regulation/2026-07-19-rulespec-nz-pco` | 44 | 39 | 448 | 0 |
| `nz/statute/2026-07-25-rulespec-nz-pco` | 51 | 49 | 494 | 1 |
| `nz/statute/2026-10-23-rulespec-nz-pco` | 26 | 21 | 680 | 1 |
| All | 10,755 | 10,392 | 142,443 | 65 |

A row with a body holds either `metadata.publisher_spans`, which can be an empty
list, or `metadata.publisher_spans_refused` with the reason. A row without a body
holds neither.

## What stays the same

`scripts/repro/nz_publisher_spans_successors.py` compares every file of a
predecessor with its lock, then runs today's extractor over the retained XML. It
stops unless the extractor gives the same rows in the same order, with every field
equal but the span key. A stored row may hold more metadata than the extractor
writes only where `nz_amendment_markers` added it, as it did for Act 2026/54.

A new row is the predecessor's own row with three changes: the span key, `version`,
and the folder in `source_path`. Its citation path, id, parent id, body, heading,
order, dates and source address are the predecessor's. The inventories change in
`source_path`, and in `version` where they have it. The retained XML is copied byte
for byte.

## Refused rows

The reasons are defined in `docs/nz-publisher-spans.md`. A refused row reads as it
did before; it only has no positions.

| Row | Reason |
| --- | --- |
| `nz/regulation/regulation/public/2018/0202/regulation/135` | `reference_is_not_a_citation` |
| `nz/regulation/regulation/public/2023/0295/regulation/4` | `reference_is_not_a_citation` |
| `nz/statute/act/public/1985/0141/section/21b` | `reference_is_not_a_citation` |
| `nz/statute/act/public/1991/0142/section/272` | `reference_is_not_a_citation` |
| `nz/statute/act/public/1994/0166/section/138e` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2001/0049/schedule/3` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2001/0084/section/43` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2007/0097/schedule/1/part/e` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/schedule/51` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/schedule/52/part/a` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/schedule/52/part/b` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/schedule/52/part/c` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/cw-3c` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2007/0097/section/ee-48` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ee-57` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ee-60` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/em-5` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2007/0097/section/ex-21` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ex-21c` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ex-21f` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ex-61` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/fe-6` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2007/0097/section/lt-1` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2007/0097/section/rd-25` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/rd-65` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/ya-1` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2007/0097/section/yz-3` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2009/0051/schedule/1/part/chapter-i/subpart/article-1` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2009/0051/schedule/3` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2011/0062/section/208` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2014/0056/schedule/1/part/4/clause/21` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0004/schedule/9` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/1/part/1/clause/72` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/1/part/1/clause/73` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/1/part/1/clause/74` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/1/part/1/clause/75` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/10` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/11` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/12/part/a` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/12/part/b` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/12/part/c` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2018/0032/schedule/4/part/6/subpart/1` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2024/0019/section/9` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2025/0026/section/15` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2025/0026/section/23` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2025/0026/section/4` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2025/0027/section/10` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2026/0008/section/13` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/130` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2026/0008/section/131` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/15` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/181` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2026/0008/section/230` | `label_is_not_an_enumerator` |
| `nz/statute/act/public/2026/0008/section/232` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/24` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/29` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/48` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/57` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/60` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/62` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/63` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/72` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/74` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0008/section/83` | `reference_is_not_a_citation` |
| `nz/statute/act/public/2026/0054/section/12` | `reference_is_not_a_citation` |

## Release

`scripts/repro/nz_rulespec_2026_12_22_publisher_spans.py` prints the selector
`nz-rulespec-2026-12-22-publisher-spans`. It is
`nz-rulespec-2026-10-23-amendment-markers` with the six scopes replaced; the two
guidance scopes and the district plan scope are unchanged. It is a publish-only pin
release for `rulespec-nz`: publish and mirror it, and never activate it.

## Reproduction

```bash
uv run python -m scripts.repro.nz_publisher_spans_successors
uv run python -m scripts.repro.nz_rulespec_2026_12_22_publisher_spans \
  > manifests/releases/nz-rulespec-2026-12-22-publisher-spans.json
```

The first script fetches the locked predecessors. It refuses to write over an
existing scope, so remove the six new scopes from a scratch copy before running it
again.
