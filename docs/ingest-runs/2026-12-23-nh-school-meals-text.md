# New Hampshire RSA 189:11-a: the text of the section (2026-12-23)

The released scope `us-nh/statute/2026-12-18-hhapi-allstates` held only two notes of RSA 189:11-a (school meals): the
effective date of paragraph II-a and the history. The page of the General Court prints the section between line breaks,
outside every text tag, so the reader dropped all of it.

`html_bare_text` (#1146) reads such text. The manifest entry now sets it, with `html_content_selector: body`.
`python -m scripts.repro.nh_school_meals_text_successor` builds the successor
`us-nh/statute/2026-12-18-hhapi-allstates-r2026-12-23-bare-text` from the retained page. Nothing was downloaded.

- One of four rows changes, `us-nh/statute/gc/189-11-a/block-1`: from 297 to 6,690 characters. It holds every letter
  of the page below the headings.
- The other rows, all paths and all ids of the predecessor stay.
- No module in rulespec-us cites the section.

Paragraph II-a, on color additives, is printed in the section but takes effect on July 1, 2028. The line "[Paragraph II-a
effective July 1, 2028.]" stands above one run of text that holds II-a and also III to VIII. The date is for II-a only;
III to VIII are in force.
