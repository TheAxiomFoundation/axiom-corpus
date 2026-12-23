# North Dakota SNAP manual: notes, exceptions and drop-down titles

Date: 2026-12-23 (America/New_York). Branch `claude/nd-snap-bare-text`, cut from `claude/html-bare-text` (the
`html_bare_text` option).

In `us-nd/manual/2026-07-21-nd-snap-manual`, 60 of the 65 HTML pages lack printed text, about 3,150 words together.

## Cause

The manual's pages print notes and exceptions in a plain `div`, and the titles of the drop-down sections in a link. The
reader took text from paragraph, list, table and heading tags only.

## Scope

`us-nd/manual/2026-07-21-nd-snap-manual-r2026-12-23-bare-text`: 67 documents, 167 rows, coverage complete.

`python -m scripts.repro.nd_snap_bare_text_successor` builds it from the retained files of its predecessor. Nothing was
downloaded. Paths, ids, headings and all fields other than body, version and source path are the same.

- 60 `block` bodies change. 584 paragraphs come back, 38 of them a note or an exception. No stored paragraph is lost or
  moved.
- The bodies of each page together hold every letter that the page prints outside its headings, in the same order.
- Examples: money withheld from later paychecks to repay an advance is excluded income (704); property essential to
  self-employment stays excluded for one year after farming ends (603); parental control for a person who lives with a
  spouse (202).

No rule in rulespec-us cites a row of this manual.

## What stays open

- **A newer edition exists.** The rows are Release 26.5. The publisher put Release 26.7 online on 2026-09-02, and policy
  text changed in nine topics ([note](2026-09-11-snap-superseding-scopes-batch-2.md)). Its scope was extracted then but
  never signed, and its files are not held. `manifests/us-nd-snap-manual.yaml` describes that edition; it now sets
  `html_bare_text`, so a new run keeps the notes.
- The page's pop-up definitions stand inside the sentences, as before.
- A chapter title that stands directly above the page title is in no row on 26 pages. The reader leaves out a heading
  that another heading follows.

## The two topics of the later scope

`us-nd/manual/2026-09-10-snap-state-manual-completion-r2026-12-23-bare-text`: 5 documents, built with `--key completion`.
Its predecessor is in no release.

These pages use the publisher's new template. They print some rules and conditions as a heading directly above another
heading, and the reader gave such a heading no row. `html_keep_bare_headings` puts it before the body of the next block.
8 bodies change: the 10-day notice when SNAP benefits decrease (Acting on SNAP Changes), and seven conditions such as "On
the Last Calendar Day of the Application Month" (Application and Review Processing). Headings and bodies together now hold
every letter of each page.
