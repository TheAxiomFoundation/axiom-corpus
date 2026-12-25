# Missouri sentences outside every paragraph tag

Date: 2026-12-23 (America/New_York). Branch `claude/html-bare-text`, cut from `main` 9f42147c0.

## Cause

The Missouri Revisor's page opens a second paragraph inside a spacer paragraph and prints some sentences after it. The
parser ends both paragraphs there and leaves these sentences directly in the section's `div`. The heading walk of the official-document reader reads text tags only (`p`,
`li`, `table`, headings, `blockquote`, `pre`), so it dropped them without a message.

`html_bare_text: true` in a manifest's `extraction` puts each such run of text in a paragraph of its own, in its place.
It is an error in a reading mode that would ignore it. It is opt-in, because the same rule on a page without a content selector also reads menus. The Missouri statute adapter
(`missouri-revised-statutes`) does not have this defect: a check of all held Missouri scopes found the loss only in
rows of the official-document reader.

## Scopes

| scope | rows | bodies with sentences back |
| --- | ---: | --- |
| `us-mo/statute/2026-12-20-ui-tier1-gaps-statute-mo-r2026-12-23-bare-text` | 12 | 288.036 (2), 288.040 (2), 288.040 version 2019-08-28 (2) |
| `us-mo/statute/2026-10-06-w6-health-statute-mo-r2026-12-23-bare-text` | 2 | 208.640 (4) |

- 288.036: the taxable wage base may not go below the wages that the federal unemployment tax covers, but may still move
  in steps of $500.
- 288.040: when an ineligibility starts and ends, for a missed claim report and for a missed reemployment service.
- 208.640: the premium that parents of eligible uninsured children must pay; no co-payment for well-child care; the
  federal cost-sharing limit; a child over the annual coverage limit does not count as insured.

`python -m scripts.repro.mo_bare_text_successors --key ui|chip` builds each scope from the retained pages of its
predecessor. Nothing was downloaded. Paths and ids are the same. Fields other than body, version and source path are
the same too, except that the UI rows get the `source_note` of their document in the manifest.
All bodies are pinned by hash. Each one has the same letters, in the same order, as the page's `div.norm`.

The UI scope read whole pages. All six bodies now come from `div.norm` only, so the site menu, the footer and the table
of versions are out. Other lines outside `div.norm` go with them. The `source_note` keeps what two of them say: the
effective date of each text, and that there are multiple enactments of 288.036 and 288.060. The lines with the title and
chapter name are out too.

The official page of 288.040 prints that section under the heading of another one (473.047). The row keeps the page's
text, and its `source_note` says so.

## Not changed

Four rows of three scopes have the same defect: 208.010, 208.040, 135.030 and 135.030 as effective 2008-08-28. These
scopes are not in the newest US release.

No release selector uses the new scopes yet.
