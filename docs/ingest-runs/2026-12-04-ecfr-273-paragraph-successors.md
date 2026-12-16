# 7 CFR part 273 section-text and paragraph successors: citation-path ratchet

Date: 2026-12-05. PR axiom-corpus#1028, cut from `origin/main` b2699531e.
Design and build steps: `docs/ecfr-paragraph-units.md`.

## Scopes

| Scope | Rows | New paths | New uppercase paths |
|---|---:|---:|---:|
| `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text` | 16 | 0 | 0 |
| `us/regulation/2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text` | 1,073 | 0 | 0 |
| `us/regulation/2026-05-10-snap-7-cfr-273-r2026-07-15-self-contained-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs` | 1,390 | 1,374 | 468 |
| `us/regulation/2026-07-13-recovery-r2026-07-17-dedup-r2026-10-29-ecfr-section-text-r2026-12-04-ecfr-273-text-r2026-12-02-ecfr-paragraphs` | 2,168 | 1,095 | 185 |

The two section-text successors keep their predecessors' citation sets. The two paragraph successors add 2,469
paragraph paths and share none of them.

## Citation-path ratchets

The irregular-family predicates in `scripts/validate_citation_paths.py`, run on the four locked files (each
matches its lock's SHA-256) against their locked predecessors, give `uppercase_segments` +653 and every other
family +0. Each of the 653 paths has exactly one uppercase segment, the ninth path segment: the capital
letter (`A` to `P`) that eCFR prints for a fourth-level paragraph, for example
`us/regulation/7/273/9/d/6/iii/H` for 7 CFR 273.9(d)(6)(iii)(H). The recovery scope's paragraph rows on main
use the same spelling (`us/regulation/7/246/7/d/2/iv/D/6`), as does the `us_federal_statute` family
(`a, 1, A, i`). These are not mis-spelled paths, and nothing in the grammar requires lower-case paragraph
designators.

| CI scan | Records | Unique paths | `uppercase_segments` | Other families |
|---|---:|---:|---:|---|
| main b2699531e (push run 47205614964) | 771,252 | 535,390 | 19,562 | at baseline |
| PR head 0b80828d6 (run 47446023900) | 775,899 | 537,859 | 20,215 | at baseline |

The differences are +4,647 records (the four scopes' rows), +2,469 unique paths and +653 uppercase paths, as
measured locally. `schema/citation-path.v1.json` raises only `uppercase_segments`, from 19,562 to 20,215,
with a sentence in the ratchet's description.

`test_proposal_security_ratchets_preserve_main_for_any_scope_selection` reported 20,100 for the corpus
without the five federal proposal-security scopes. Those scopes alone hold 115 uppercase paths
(`docs/ingest-runs/2026-08-30-federal-proposal-security.md`), so main without them has 19,447, and
19,447 + 653 = 20,100. The test reads the ceiling from the schema; no test changes.

The full-tree scan needs every locked scope, so PR CI runs it.
