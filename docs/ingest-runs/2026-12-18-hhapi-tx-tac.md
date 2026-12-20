---
title: Texas Administrative Code rules from the Secretary of State viewer (household API)
date: 2026-12-18
scope: us-tx/regulation/2026-12-18-hhapi-tx-tac
---

# Texas Administrative Code rules for the household API

The household-API encoding queue cites 26 Texas Administrative Code (TAC) rules
through law.cornell.edu, regulations.justia.com and the old Secretary of State
host `texreg.sos.state.tx.us`, which no longer resolves. The official TAC now
lives in the Secretary of State viewer at
`https://texas-sos.appianportalsgov.com/rules-and-meetings`. This run ingests 23
of those rules from the viewer.

## Fetch: `request.browser_render`

The viewer is an Appian JavaScript application. A plain request gets a 2.5 KB
shell, and the browser-impersonation fetch gets HTTP 406 ("Client not
supported") from the data endpoint `/rules-and-meetings/_/ui`. The rule text and
its source note load in two frames from `texas-sos.appianportalsgov-dynamic.com`.

`request.browser_render` (new in `src/axiom_corpus/corpus/documents.py`) renders
the page in headless Chrome through Playwright (the installed Google Chrome, so
no browser download), waits for the page's frames, and keeps the rendered DOM as
the source snapshot:

- Each child frame's body is inlined in place of its iframe, in a
  `<div data-axiom-rendered-frame="<frame URL>">`.
- The snapshot carries `<meta name="axiom-corpus-snapshot" content="rendered-dom; frames-inlined">`,
  and every inventory item and provision row carries `metadata.snapshot_kind: rendered-dom`.
- `source_url` and `metadata.download_url` are the official viewer address.
- The snapshot is not byte-reproducible: Appian writes random element ids
  into the DOM on each render.

Manifest settings:

```yaml
request:
  browser_render:
    wait_for_selector: iframe
    frame_wait_selector: "#summernote"
extraction:
  html_content_selector: ["[data-axiom-rendered-frame]"]
  html_use_manifest_title: true
```

A list `html_content_selector` (new) joins every match into one content root, so
the block holds the rule text and its source note and no viewer chrome.
`html_use_manifest_title` (new) makes the manifest title the block heading; the
page `<title>` is "Home - Rules & Meetings" on every rule.

## Rules ingested

One `recordId` names one version of a rule; it cannot be derived from the
citation. The addresses come from the TAC browse pages
(`?interface=VIEW_TAC&title=<T>&part=<P>&chapter=<C>&subchapter=<X>`).

| Citation path | Rule |
| --- | --- |
| `us-tx/regulation/tac/1/372.2` | Definitions |
| `us-tx/regulation/tac/1/372.102` | Caretaker |
| `us-tx/regulation/tac/1/372.104` | Required TANF Certified Group Members |
| `us-tx/regulation/tac/1/372.201` | TANF Citizenship Requirements |
| `us-tx/regulation/tac/1/372.354` | Treatment of Resources in TANF |
| `us-tx/regulation/tac/1/372.401` | Overview of Income |
| `us-tx/regulation/tac/1/372.404` | Countable and Excluded Income in TANF |
| `us-tx/regulation/tac/1/372.408` | Determining Income Eligibility |
| `us-tx/regulation/tac/1/372.409` | Allowable Deductions from Countable Income in TANF |
| `us-tx/regulation/tac/1/372.601` | SNAP Benefits for Disaster Victims |
| `us-tx/regulation/tac/1/372.801` | Overview of One-Time TANF |
| `us-tx/regulation/tac/1/372.802` | One-Time TANF Eligibility Requirements |
| `us-tx/regulation/tac/1/372.1503` | Minimum Benefit Amounts |
| `us-tx/regulation/tac/1/372.1505` | Determining Monthly Benefits |
| `us-tx/regulation/tac/1/382.109` | Financial Eligibility Requirements |
| `us-tx/regulation/tac/10/6.4` | Income Determination |
| `us-tx/regulation/tac/26/746.1601` | How many children may one caregiver supervise? |
| `us-tx/regulation/tac/40/809.19` | Assessing the Parent Share of Cost |
| `us-tx/regulation/tac/40/809.20` | Maximum Provider Reimbursement Rates |
| `us-tx/regulation/tac/40/809.41` | A Child's General Eligibility for Child Care Services |
| `us-tx/regulation/tac/40/809.44` | Calculating Family Income |
| `us-tx/regulation/tac/40/809.50` | At-Risk Child Care |
| `us-tx/regulation/tac/40/809.56` | Child Care during Initial Job Search |

Each rule gives a document root and one `block-1` row (46 rows). For every rule
the rendered page names the same rule number as the manifest, the rule title
matches the manifest title, and the block ends with the rule's source note.

Not ingested from the 26 cited entries:

- 1 TAC 372.307 and 372.605: not in the current chapter 372 tree (repealed or
  renumbered).
- The 1 TAC chapter 372 subchapter B browse page: a navigation index, not a rule.

## Checks

- Coverage: complete, 46 of 46.
- `content-check us-tx/regulation/2026-12-18-hhapi-tx-tac`: no findings.
- Signed with `sign-ingest-manifest --lock --push`; 26 objects uploaded to R2.
- Citation-path ratchet: the scope adds 23 `block_n` paths and no other
  irregular family. `block_n` 105504 → 105527 (from `main` 5745f40f6). The
  household-API chain #1074–#1081 raises the same baseline, so the later of the
  two to merge adds its count to the other's value.

No Supabase load, no release selector.
