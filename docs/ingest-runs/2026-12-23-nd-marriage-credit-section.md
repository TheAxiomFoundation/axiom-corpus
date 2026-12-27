# N.D.C.C. § 57-38-01.28 gets its own text

Date: 2026-12-23 (America/New_York). Branch `claude/nd-marriage-credit-section`, cut from `main` at `5cba0c92b`.

## Fault

`us-nd/statute/2026-07-13-recovery` read the PDF of all of chapter 57-38 under the path of one section. The section row
`us-nd/statute/57/57-38-01.28` had no body, and the 69 pages of the chapter stood under it.
`us-nd/statute/2026-07-16-pit-central-us-nd-title-57-38` has the chapter by section, but leaves this one section out.
Both scopes are in the current release, so the section had no text of its own.

The rulespec-us module `us-nd/statutes/57/57-38-01/28.yaml` cites the section row and quotes it.

## Successor

`python -m scripts.repro.nd_marriage_credit_section_successor` writes
`us-nd/statute/2026-07-13-recovery-r2026-12-23-section-text`. It reads the section from the retained PDF with the North
Dakota adapter. Nothing was downloaded; the PDF is byte-identical to the one of the other scope.

- One of 70 rows changes: the body (the whole section, subsections 1 to 4), the heading, the citation and the kind.
- The 69 page rows stay as they are. They hold the codified text of § 57-38-30.3; the other scope holds that section with
  the 2026 rate schedules in its place. Two dated coverage matrices also point at them.

All four passages that the module quotes stand in the new body.

## Known limits, not changed here

- `…/57-38-01.28/page-N` is a page of the chapter, not of this section. Use the section rows for all other sections.
- In the other scope 22 sections have a title of two lines, and the second line stands at the start of the body
  (§ 57-38-01.14 starts with "transfer."). The words are there; only the place is wrong.
