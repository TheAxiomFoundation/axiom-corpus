# New York: the SNAP utility allowance rule of October 1, 2026, as a text of its own

Date: 2026-12-27. Scope: `us-ny/rulemaking/2026-12-27-snap-fy2027-state-register` (6 rows: 3 documents, 3 texts), the notice I.D. No. TDA-42-26-00001-EP in the New York State Register of October 21, 2026.

**It takes the place of `us-ny/rulemaking/2026-12-25-snap-fy2027-state-documents`** in the next release, because the six paths are the same in both and a release holds each path once. The earlier scope stays signed. Its note, `docs/ingest-runs/2026-12-25-snap-fy2027-us-ny.md`, describes the file, the days, the amounts and the comparison with the pages. All of that holds here too.

## What changed

Only metadata. No row has `amends` any more.

**The two rows with the rule's text**, `us-ny/rulemaking/dos/state-register/2026-10-21/tda-42-26-00001-ep` and its `/document-1`:

| Key | Earlier | Now |
| --- | --- | --- |
| `amends` | 18 NYCRR 387.12(f)(3)(v)(a)-(c) | gone |
| `text_replaces` | | 18 NYCRR 387.12(f)(3)(v)(a) to (c), with the stored path of each clause |
| `amendment_notation` | says what brackets and italics mean, and names PDF page 7 | says the same and quotes the Register |

**The other four rows**, `tda-42-26-00001-ep-notice` and `tda-42-26-00001-ep-statements`, each with its `/document-1`:

| Key | Earlier | Now |
| --- | --- | --- |
| `amends` | 18 NYCRR 387.12(f)(3)(v)(a)-(c) (us-ny/regulation/18-nycrr/387/12/f/3/v) | gone |
| `rule_named_by_this_notice` | | the same value |

Texts, source file, days and paths are the same in all six rows. The version also stands in the path of the stored file.

## Why

`amends` tells a reader that a page only gives orders for changing another text, so that the rule has to be read there. This page prints the three clauses whole, as they read from October 1, 2026. `text_replaces` says that, and names the clauses.

**The rule for `text_replaces`:** only where the page prints every changed clause whole, as it reads from its first day.

## Why the rule holds here

The rule's text was compared with the stored clauses `us-ny/regulation/18-nycrr/387/12/f/3/v/a`, `/b` and `/c`, the text adopted on February 25, 2026:

| Clause | Words on the page, with the old words in brackets and without the new ones | Words stored | Letters | New words |
| --- | --: | --: | --- | --- |
| (a) | 258 | 258 | all equal | 2026, $1,100, $1,023, $908 |
| (b) | 159 | 159 | all equal | 2026, $434, $402, $368 |
| (c) | 75 | 75 | all equal | 2026, $33 |

- The page names clauses (a) to (c) as the changed ones and prints these three from the first word to the last. No clause is left out or cut short.
- The ten new words are the only words of the three clauses in italics, and each stands right after its old word in brackets.
- Clause (d), on the yearly review of the allowances, isn't on the page. The rule doesn't change it.
- **The opening words of subparagraph (v) aren't on the page either**, and the rule doesn't change them. They say who has to use the allowances, when higher actual costs may be used instead, and how households that share a bill divide an allowance. So the page alone doesn't settle those three questions. The words are in the row `us-ny/regulation/18-nycrr/387/12/f/3`, which has the State's text as of September 15, 2021. The row `.../f/3/v` has only clauses (a) to (c).

**The notice and the statements don't get `text_replaces`,** because neither prints a clause. `tda-42-26-00001-ep-notice` has the days, the reasons and the purpose, and `tda-42-26-00001-ep-statements` has the impact statement with a chart of the amounts. They say which rule they are about in `rule_named_by_this_notice` and not in `amends`, because a reader of `amends` can attach the row to every section of the document that it names, and not only to the changed clauses.

**Whoever encodes 18 NYCRR 387.12 has to read this Register page by hand.** No key attaches it to that section.

## Brackets and italics

The Register's key, on PDF page 7 (printed page 1) of the issue: "Italics contained in text denote new material. Brackets indicate material to be deleted." The rows keep the brackets and don't show the italics.

## Mind

- **The emergency rule expires on December 29, 2026.** The metadata `emergency_rule_expires` and the caveat say so on every row, as before.
- The rows of the regulation, `us-ny/regulation/18-nycrr/387/12/f/3/v` and its clauses, keep the text adopted on February 25, 2026.

## Build

```bash
uv run --extra dev axiom-corpus-ingest extract-official-documents --base data/corpus \
  --version 2026-12-27-snap-fy2027-state-register \
  --manifest manifests/us-ny-rulemaking-snap-fy2027-state-register.yaml
```

The file and its three download records are those of the earlier scope, byte for byte: one download on 2026-12-25, SHA-256 `425f8674f895fe4f21e9bfd24e6ac294477b470bde25350e07ad1170949f9ad0`. No new request was made.
