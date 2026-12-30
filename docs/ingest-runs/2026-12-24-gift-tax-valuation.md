# 2026-12-24: how gifts in trust are valued, five sections of 26 CFR part 25

This run prepares 26 CFR 25.2512-5, 25.2702-1, 25.2702-2, 25.2702-3 and 25.7520-1 (#1198). The newest US
selector, `us-rulespec-2026-12-25-table-numbers`, holds none of them: no lock file of its 912 scopes
names a file of 26 CFR part 25.

**The scope isn't signed, locked or uploaded, and no release selects it.** A signing machine can build it
again and compare the bytes.

## The scope

`us/regulation/2026-12-24-gift-tax-valuation-title-26-part-25` has 6 rows: the part, without text, and
the five sections. The source is the eCFR's file of the part as of December 22, 2026.

| Section | Characters | Blocks | Last change in its source note |
| --- | ---: | ---: | --- |
| 25.2512-5 | 31,703 | 46 | June 7, 2023 |
| 25.2702-1 | 4,250 | 12 | December 10, 1998 |
| 25.2702-2 | 14,587 | 45 | February 25, 2005 |
| 25.2702-3 | 23,625 | 62 | February 25, 2005 |
| 25.7520-1 | 9,549 | 14 | June 7, 2023 |

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| Rows | 91,157 | `c2a6ae347e2057d9ee66417a414e35c1bd8fd588860b90809202f74249088b78` |
| Inventory | 5,366 | `2e9df45cae54a6ac204bc337b055d54fe10dfd5221b694f6eb02189e081625de` |
| Source, `title-26-part-25.xml` | 957,803 | `94e5d32a3cedde06f432f7b0406f2e948a9095bd2a0fdf05e11f756d543a1dfd` |
| Coverage | 821 | `e1262d858787480a53de86b9e5dafdeeff5284cad67814ff3ef2b670c6f109ea` |
| Picture texts, `transcriptions.json` | 4,047 | `59c7a9a6591848b1d3edfeb4cfb086c11b6ab0c1482c48a9876cce9994a7e2c4` |

The other files are the six pictures below.

## Tables and pictures

- **Columns.** In Table 1 of 25.2512-5(c), transfers before January 1, 1952 have no "After" date. The
  reader leaves out empty cells, so `01-01-52` would stand first and read as an "After" date.
  `--keep-empty-cells` puts each value in its column. That changes three lines of the scope: this one,
  and one heading line each in Tables 1 and 4, where a heading spans two columns.
- **Six figures of 25.2512-5(d)(2)(v) are pictures.** The row has their text, as
  `Picture (ER07JN23.016, verified official image): ...`. The texts are in
  `manifests/us-gift-tax-ecfr-graphic-transcriptions.json`, each tied to the SHA-256 of its picture. The
  scope keeps the pictures too. In the texts `_x` is a subscript, `^x` a superscript and `ᵘ` a small u to
  the left of a symbol. `;` separates printed lines and `|` columns.
- **N̊x is not Nx.** The eCFR's file heads two columns of Table 3 "Nx-factor" and "Mx-factor", and the row
  keeps that. The numbers are those of N̊x and M̄x in Figure 1. At age 60 and 2.8 percent its formulas give
  9,295.19 for M̄x and 9,166.85 for Mx, and Table 3 prints 9,295.187. Table 4 has a raised U before each
  symbol. The row prints it as "U Dx", "U Nx-factor" and "U Mx-factor". They are ᵘD_x, ᵘN̊_x and ᵘM̄_x of
  Figure 3, one symbol each.
- **What the rows leave out:** the source note under each section, as in every eCFR scope, and italics,
  small capitals and raised or lowered print. Without italics, `(3) Transitional rule` and
  `(4) Publications and actuarial computations` of 25.2512-5 look like parts of (d)(2)(v)(B). They are
  (d)(3) and (d)(4). `generate-anchors` files them wrongly, for the reason that
  `docs/provision-anchors.md` gives.

## Checks

- **Rows against the eCFR XML.** `tests/test_us_cfr_26_25_gift_tax_valuation.py` reads the
  XML independently of the extractor and compares blocks and cells. Expected picture words
  come from the same transcription manifest used to build the rows. Agreement checks that
  the words survived extraction. Only comparison with the images can establish fidelity.
- **Figure placement.** The test expects ER07JN23.016 through ER07JN23.021 once each, in order,
  as separate blocks in 25.2512-5, at the positions given by the XML, and none in the other
  four sections. It checks these identifiers independently of the manifest. The stored-row
  comparison skips when the scope is absent. It ran on the build with the hashes above.
- **Every section against its own page on ecfr.gov:** the same text, apart from spaces and the pictures.
- **The pictures:** three separate readings, made without sight of the first, give the same text for all
  six. The calculations in Figures 2, 4, 5 and 6 add up, and a test repeats them. The formulas of Figures 1
  and 3 give all six M̄x factors of Tables 3 and 4 to within 0.005.
- `validate-release --strict-warnings` on this scope alone found nothing, and
  `scripts/validate_citation_paths.py` found no irregular path.

## For the signing machine

```
python -m scripts.repro.us_cfr_26_25_gift_tax_valuation &&
axiom-corpus-ingest sign-ingest-manifest --jurisdiction us --document-class regulation \
  --version 2026-12-24-gift-tax-valuation-title-26-part-25 \
  --command 'python -m scripts.repro.us_cfr_26_25_gift_tax_valuation' --lock --push
```

The first command asks the eCFR for the list of sections and the part, and the Federal Register for the
pictures. It builds in a folder of its own and compares all eleven files with this build. If one differs, it
writes nothing into the corpus folder, gives the new SHA-256 of each file that differs, and says where the
refused build is. Keep the `&&`: the signer takes every file of the scope that it finds. A later selector can
then add the scope.

The eCFR has served other bytes for a past date before: four table attributes in 47 CFR part 54
([note](./2026-10-29-ecfr-section-text-successors.md)), and once the list of sections of title 45. A later
change of the eCFR reader can change the rows or the coverage file too, and no test notices that before the
scope is stored. If the rows aren't among the files that differ, the five sections still have the same text,
and a pull request can put the new hashes into the script and this note. If the rows differ, they need a new
check.

If a picture differs, the reader stops there, so other files are missing or differ too. The picture's text then
needs a new check. Its hash changes in the script and in the manifest with the picture texts, and the hash of
`transcriptions.json` changes in the script and in this note.

## Left out

- 26 U.S.C. 2512, 2702 and 7520 wait for #1178.
- The sections take their basic formulas and the mortality table from 26 CFR 20.2031-7. No lock file names
  a file of part 20, so that section is still to be stored. They also point to 26 CFR 1.664-4 and to IRS
  Publications 1457 to 1459.
- A section is one row. Paragraph rows need the eCFR's paragraph marks (`docs/ecfr-paragraph-units.md`), and
  that rule refuses a paragraph with a table, so 25.2512-5(c) and (d).
- The rows say which day's eCFR they hold, not since when the text applies. 25.2512-5(e) and 25.7520-1(f)
  say that those two sections apply on and after June 1, 2023.
