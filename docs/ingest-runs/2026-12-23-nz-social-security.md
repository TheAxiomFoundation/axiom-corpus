# 2026-12-23: New Zealand's current Social Security Act and Regulations

rulespec-nz encodes benefit rules from text stored in June 2026: the Act as at April 1, 2026 and the
Regulations as at April 5. Both have been amended since. This run stores both as they stand now. In
Parts 1 to 5 and 7 to 12 of Schedule 4 of the Act, which print their numbered clauses as rows of a
table, each clause also gets a row of its own (axiom-corpus issue 1121).

## Source

Both files were downloaded from legislation.govt.nz on December 23, 2026. The publisher's API named them
as the current versions. Each scope keeps its file unchanged.

| Document | Text as at | File (sha256) |
| --- | --- | --- |
| Social Security Act 2018 | November 30, 2026 | `42fc209a29603db95c69af35cf4f3385924da3ac207be19ce473e724a5c23b1d` |
| Social Security Regulations 2018 | December 7, 2026 | `5a2d408d8e2b6cfce6b5cdf80375110603fef055d8be1801eec27c815080f43a` |

## Scopes

| Scope | Holds | Rows |
| --- | --- | ---: |
| `nz/statute/2026-12-23-rulespec-nz-pco` | The Act, with 72 table clauses | 1,254 |
| `nz/regulation/2026-12-23-rulespec-nz-pco` | The Regulations | 517 |
| `nz/statute/2026-06-16-rulespec-nz-pco-r2026-12-23-without-2018-0032` | The June scope without the Act: 1,041 rows left out | 8,478 |
| `nz/regulation/2026-06-16-rulespec-nz-pco-r2026-12-23-without-2018-0202` | The June scope without the Regulations: 486 rows left out | 166 |

A release refuses the same citation in two scopes, and a June row that the current document no longer
has must not stay in force beside it. So each June scope gets a successor without the document. Every
other row is the June row, with only its version and source path changed.

## Clauses that a table prints

Parts 1 to 5 and 7 to 12 of Schedule 4 print their numbered clauses as rows of one table. The
publisher gives such a clause no element of its own. `docs/nz-table-clauses.md` says how its row is
made. The table's row stays, and the split doesn't change it. The script compares the joined clauses
with the table and stops at any difference.

**Part 6 isn't split.** It holds the youth payment and the young parent payment, and prints 17 numbered
clauses in four tables, one for each subpart. Their text is in the rows `schedule/4/part/6/subpart/1`
to `/4`, and they have no rows of their own yet.

A clause row repeats text that its table's row holds. `axiom sb --deep` and `SupabaseQuery` leave the
clause rows out unless a caller asks for them.

## Release selector

`manifests/releases/nz-rulespec-2026-12-23-social-security.json` succeeds
`nz-rulespec-2026-12-23-history-notes`: the two June scopes are replaced by their successors, and the
two current scopes are added. It is a pin release for rulespec-nz. Publish it; don't activate it.

Moving the rulespec-nz pin to it makes a module stale where the text of its section has changed.

## Rebuild

```
python -m scripts.repro.nz_social_security_2026_12_23 --xml-dir <folder with the two XML files>
python -m scripts.repro.nz_rulespec_2026_12_23_social_security
```

The first command needs the files at the paths that the script names, refuses any other file, and stops
if a scope is already there. The second prints the selector.
