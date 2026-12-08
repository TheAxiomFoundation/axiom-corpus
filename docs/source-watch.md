# Source watch: keep program sources current

Status: design for review, with a working LIHEAP pilot (December 2026).

Bill tracking (axiom-bills, PolicyEngine's state-legislative-tracker) watches
legislatures. Nothing watches the administrative documents that carry most
benefit values: state plans, benefit tables, manuals, rate notices, COLA
memos, payment standards, tax tables. Today a person rereads state sites and
keeps a checklist (policyengine-us#11659 for LIHEAP FY2027). This document
proposes one pipeline that sees each new release, ingests it into the corpus,
and carries the change to RuleSpec encodings and PolicyEngine.

```
registry (per program)                manifests/source-watch/<program>.yaml
  -> monthly watcher                  src/axiom_corpus/corpus/source_watch.py
       report: every check, "nothing new" included
  -> ingest work order                new manifest entry -> extract -> sign --lock --push -> PR
  -> named release                    selector on the rulespec-us pin line -> publish (no activation)
  -> downstream                       rulespec-us re-pin + encoding issue; policyengine-us issue or draft PR
  -> status view                      per jurisdiction: published / corpus / RuleSpec / PolicyEngine fiscal year
```

## Why now: the LIHEAP duty

Under the new section 5.2 of the LIHEAP contract (Max, December 6, 2026),
PolicyEngine owes updates for 12 months after Completion, FY2028 values
included, within 60 days of each state change. A monthly check sees a release
at most about 30 days after it appears, which leaves about 30 days to update.
The watcher stamps each finding with the date it first appears in a report;
that date starts the 60-day clock.

## What exists today (survey, December 6, 2026)

Corpus (this repository):

- Sources enter through manifests (`manifests/*.yaml`): one entry per official
  document with `source_url`, `source_as_of`, `expression_date`,
  `citation_path` and metadata such as `program`, `fiscal_year` and
  `document_subtype`. LIHEAP has 272 documents across 56 jurisdictions
  (`manifests/us-*-liheap-*.yaml` and the federal annual figures): FY2026 state plans from the LIHEAP
  Clearinghouse, benefit-matrix attachments, manuals and 141 HTML manual
  topics (Pennsylvania, Alaska).
- An ingest writes `sources/`, `inventory/`, `provisions/` and `coverage/`
  for one scope. `sign-ingest-manifest ... --lock --push` signs it, writes
  `.axiom/corpus-locks/<jurisdiction>/<class>/<version>.json` (sha256 and
  size of every file, the official document bytes included) and uploads the
  content-addressed objects to R2. The lock in git is therefore a cheap,
  exact record of the bytes the corpus holds, with no download.
- A named selector (`manifests/releases/*.json`) cuts a release;
  `publish.yml` signs and stages it; activation repoints serving per
  `(jurisdiction, document_class)` (#408). Consumers bind a release by name
  and content sha256, not by the serving pointer.
- Source-binding defects (#883, #886: a landing page's HTML locked where the
  PDF belonged) show that the watcher must compare bytes and formats, not
  only URLs.
- `docs/SOURCE-DRIFT-2026-07.md` recorded 48 drifted rows found by accident
  during a deduplication. Nothing looks for drift on purpose.
- Queue files (`manifests/liheap-agent-queue.yaml` and others) hold the
  per-program work order, but they describe the first ingest, not refreshes.

Bills side (patterns to reuse):

- state-legislative-tracker runs a daily scheduled monitor (OpenStates and
  Congress, rotated to fit API limits), scores bills with `auto_triage.py`,
  and keeps one GitHub issue per state (`[ST] Bill Triage`, label
  `bill-triage`), found by title and edited in place. It logs "no change"
  but does not store it.
- axiom-bills has manual-only refresh workflows and a design
  (`docs/freshness-pipeline.md`, August 23) for a ledger keyed by encoding
  file with states fresh, at-risk, stale and uncovered, a facts schema apart
  from a hypotheses schema, and no cron until the detector is trusted. The
  ledger is not built.

Consumers:

- rulespec-us pins one release in `.axiom/toolchain.toml`
  (`axiom_corpus_release` and its content sha256; today
  `us-rulespec-2026-10-29-ecfr-section-text`). Its weekly
  `source-staleness.yml` recomputes `source_verification.source_sha256`
  against axiom-corpus `main` and reports only. A re-pin is a deliberate PR.
  `pe-parity` is a label on hand-written issues; no script makes them.
  rulespec-us `main` has no LIHEAP encodings yet (#1467 Mississippi, #2155
  Kansas draft and the wave issues are open).
- axiom-encode binds a release by name and sha256 (`ci_parity.py`) and has
  `check-source-staleness`; there is no re-pin command.
- policyengine-us keeps LIHEAP parameters under
  `parameters/gov/states/<st>/**/liheap/` (33 states, about 600 files). Each
  value cites `metadata.reference` entries whose title or URL names the
  fiscal year, about 500 of them on `liheapch.acf.gov/docs/<year>/`. The
  cited year alone can mislead: Georgia's `base_amount.yaml` cites an FY2026
  matrix while its newest value starts 2024-10-01.

Existing issues and pull requests: no issue or pull request in axiom-corpus,
axiom-encode, rulespec-us, axiom-bills, policyengine-us or
state-legislative-tracker covers source-release watching. The nearest are
policyengine-us#11659 (the manual FY2027 LIHEAP tracker this replaces),
axiom-corpus#766 (a one-off NYC refresh) and #334 (public laws ahead of USC
release points).

## 1. Source registry

One YAML file per program under `manifests/source-watch/`
(schema `axiom-corpus/source-watch-registry/v1`). The pilot is
`manifests/source-watch/liheap.yaml`. A registry does not repeat what the
corpus manifests already say. It names:

- `corpus_manifests`: globs of the manifests whose documents to compare. The
  watcher reads each document's URL, `fiscal_year` and subtype from them, and
  the locked sha256 and size from the scope's corpus lock.
- `cadence`: `monthly` by default. A program or a single source may use
  another cadence; the workflow runs each registry at its own cadence once
  there is more than one.
- `release_calendar`: when each `document_subtype` is expected, as a
  month-day window. After the window closes with no newer document, the
  jurisdiction is `overdue`. LIHEAP plans: August 1 to December 31 (due
  September 1 for the October 1 fiscal year). Examples for later programs:
  SNAP COLA, August (effective October 1); state SNAP standard utility
  allowances, August to October; TANF payment standards, on each state's
  schedule (often July 1); CCDF plans, triennial (FY2028-2030 due July 1,
  2027); state tax tables and forms, November to January; IRS inflation
  revenue procedure, October to November.
- `listings`: index pages that list releases, with one regular expression per
  document kind (named groups `st` and `fy`). The LIHEAP Clearinghouse state
  plan, manual and benefit-matrix pages are the pilot's listings.
- `next_year_probes`: URL templates tried for the fiscal year after the newest
  one known, so a file posted before its index link is seen.
- `watch_urls`: official pages the corpus does not hold yet, compared with
  the previous report (for example Michigan's Home Heating Credit Table A).
- `exclude_manifests`: globs left out, so that a registry for many programs
  does not repeat what a program registry already watches.
- `programs`: ordered `{program, pattern}` pairs. Each corpus manifest goes
  to the first program whose regular expression matches its file name (no
  `.yaml`), else to `other`. The report then has one summary row and one
  findings section per program.

Each registry should also name the person or team that acts on its findings.
That is open (see Questions).

## 2. Monthly watcher

`python -m axiom_corpus.corpus.source_watch --registry <file>` runs four
kinds of check and records every one of them, the ones that find nothing
included:

| Check | Request | Finding |
|---|---|---|
| Listing | GET the index page | A listed document of a later fiscal year than the corpus copy: `newer_available` |
| Next-year probe | HEAD the template URL | The file exists before the index links it: `newer_available` |
| Edition probe (`edition_probes`) | HEAD each held file's URL with every edition year in its path one higher (newest held edition only, up to next year) | A file that is not an HTML page and not a redirect elsewhere: `newer_available`, kind `next_edition` |
| Held source | HEAD each distinct corpus source URL once, compared with the newest locked version that names it | Size differs from the locked bytes: `changed`. 404 or 410, twice: `gone`. 202 (WAF challenge), 401, 403, 429, 5xx: `unreachable` |
| Gone recheck | GET each `gone` URL once more | Any answer but 404 or 410: `transient`, no finding. A 404 from a host in `unreliable_404_hosts`: `unreachable`, check by hand |
| Changed file | GET each `changed` file up to twice, sha256 compared with the lock | Locked bytes: `same_bytes`, no finding. Two different downloads that differ in size from the lock by under 0.1%: `regenerated`, no finding. Two equal downloads: confidence `verified`. Two different downloads, larger difference: confidence `unstable` |
| No served size | A HEAD answer without `Content-Length` (or a compressed one) for a file with a lock | The same `ETag` (else `Last-Modified`) as a previous report whose bytes equaled the lock: `same_validators`, no download. Otherwise a `changed` candidate that the changed-file check fetches and compares by sha256 (oklahoma.gov tax forms, December 2026). A file without a lock stays `unverified` |
| Series (`series`) | GET a public listing of a document whose next edition has a new number: an HTML page (link text matched) or a Federal Register API search ("Title (publication date)" matched) | A listed edition newer than every held listed edition, and not held: `newer_available`, kind `series_new_edition`. Held editions are looked up in every corpus manifest. No held edition on the listing: `unmatched`, no finding. No entry matches: `series_no_match`, check by hand |
| Held HTML page | GET (once last month's report shows the URL is HTML) | Visible text differs from the text of the locked HTML bytes: `changed`, kind `held_page_changed`. Locked bytes that are not HTML: `lock_type_mismatch`. No locked bytes: compared with the previous report's text hash (`first_seen` on the first run) |
| Changed page | GET each `held_page_changed` page once more | The locked text: `unchanged`, no finding. The first text again: confidence `verified`. A third text that differs from the first by under 0.1% of words: `regenerated`, no finding. Otherwise confidence `unstable` |
| Watched URL | GET | sha256 differs from the previous report: `changed` |

Then the calendar check marks `overdue` jurisdictions. Each jurisdiction
takes its worst status, in the order `newer_available`, `changed`, `gone`,
`overdue`, `unreachable`, `current`.

Rules the watcher keeps:

- Read only. It never ingests, signs, uploads, writes Supabase, opens issues
  or posts comments.
- TLS verification stays on. Publishers that omit an intermediate
  certificate get the same remedy their manifests record (`ca_certs` names
  the PEM under `data/certs/`).
- One request at a time per host, half a second apart, with an honest
  user agent. A refusal or a bot challenge is recorded as `unreachable` for a
  person to check; the watcher does not route around it.
- HTML pages are not compared by size: page chrome changes when the rules do
  not. Their `Last-Modified` date is no signal either: Drupal and similar
  sites move it each time they rebuild the page cache. The watcher compares
  the page's visible text with the visible text of the locked HTML bytes
  (from the checkout, else the content cache, and only when their size and
  sha256 equal the lock). Visible text, read with Python's HTML parser,
  drops markup, code (`<script>`, `<style>`, `<svg>`), page chrome (`<nav>`,
  `<header>`, `<footer>`, `<aside>`, and containers with the ARIA landmark
  roles `navigation`, `complementary`, `banner`, `contentinfo` and
  `search`), form controls (`<label>`, `<button>`, `<select>`: the IRS site
  search box added in late 2026) and containers marked `hidden`, decodes
  entities (twice: an older copy can show a doubly encoded `&ndash;` as
  text) and folds spacing. The side menus are the IRS "Other languages"
  entry (four pages) and the FNS SNAP menu label "Locate Retailers"; the
  general rule covers them. `page_chrome` in a registry names, per host, the
  class names or ids of chrome blocks without a landmark role; the only one
  so far is the CMS "related press releases" column
  (`region-cms-rightnav`). `TEXT_RULE` (now 6) numbers this normalization;
  a previous report's text hash under another rule is not compared.
- A page whose text differs only in spacing, hyphens and dashes is
  `format_only`, not a finding: the Texas handbooks moved spaces before
  commas and turned `A—1811` into `A-1811`. Other punctuation still counts,
  so `1.5` to `15` is a change.
- A page whose differing words are all dates (`08/17/2026`, `2026-08-17`,
  `Aug.`, `17th`, `2026`) is `dates_only`, not a finding: SSA POMS pages
  move their "Effective Dates" and "Batch run" stamps without a change of
  the text. A passage that differs only in spacing or dashes may sit beside
  them (a POMS link that gained a space: `SI 02220.031.` to
  `SI 02220.031 .`). A date change beside any other word is still a
  `changed` page.
- A page locked as PDF, ZIP or Office bytes is `lock_type_mismatch`: a
  source-binding defect to fix in the manifest, not a release.
- Without locked bytes (no lock, or `corpus fetch` did not run), a page is
  compared with last month's text hash, as before; the first run records it
  (`first_seen`).
- Edition probes shift only years that name an edition: `.../2025/it201_2025.pdf`
  becomes `.../2026/it201_2026.pdf` and `manual-2025-2026.pdf` becomes
  `manual-2026-2027.pdf`, but a publication month (`2024-08/`, `2026/03/`,
  `(2025-12)`, `01.09.2024`) is left as it is, and such a URL is not probed.
  Only files are probed (PDF, Excel, Word, CSV, ZIP by default): many sites
  answer 200 with a "not found" HTML page. A 200 with an HTML body or a
  redirect to another path is `not_posted`, and so is a file with the held
  edition's size or `Content-Disposition` name (a file API that serves a
  folder's document under any name). Only this year's and next year's
  editions are probed: an older successor is history, which the corpus may
  hold at a URL without a year. `edition_probes.exclude` lists URLs whose
  "years" are bill, bulletin or chapter numbers.
- `edition_probes.templates` covers editions that are a two-digit year,
  which the four-digit probe cannot see. Each template is a regular
  expression with a `yy` group and the next edition's URL, formatted with
  the match's groups, `yy`, `yyyy` and `posted` (`yyyy` plus `posted_lag`,
  the year the next edition is posted). The only template so far is
  Alabama's Form 40 files: tax year 2024 is
  `uploads/2025/01/24f40bk.pdf`, tax year 2025 is
  `uploads/2026/01/25f40bk.pdf`. Only the newest held edition of each file
  is probed, and only when the next one is posted this year or next year.
- An edition that the corpus already replaced is not requested. Two held
  documents are editions of one document when their `source_id`s differ only
  in a year token (`2026`, `fy2026`, `ffy2026`, `py2026`, ...). The older
  one's URL is recorded as `superseded`, so its 404 is not a finding.
- A non-HTML source without a lock or without `Content-Length` is compared
  by `Last-Modified` with last month's report, unless the server stamps the
  serving time (within 60 seconds of `Date`).
- A size difference is only a lead. Before a `changed` file is reported,
  the watcher downloads it and compares its sha256 with the lock (turn this
  off with `--no-verify-changed`). Equal size still does not prove equal
  bytes; a full hash sweep of every held file can run quarterly or on
  demand.
- A publisher can answer 404 to HEAD, or to one request, and serve the file
  to the next: every `gone` URL gets a second request by GET. Some hosts
  answer 404 to any non-browser client (`unreliable_404_hosts` in the
  registry, now `tax.ohio.gov`); their 404s are `unreachable`, not `gone`.
- When one host changes 20 or more files in one run (`HOST_BURST_MIN`), the
  Markdown report shows one row for the host (a site rebuild or a manual
  republished in one go) instead of one row per file. The JSON keeps every
  finding with `host_burst: true` and lists the hosts under `host_bursts`.
- `--cited-by <dir>` (repeatable) scans the YAML files under each directory
  for `href:` lines and names, for each finding, the files that cite its URL
  (`match: url`) or another edition of it (`match: edition`: the URL with
  its year tokens removed is equal). The workflow passes the
  policyengine-us `parameters` tree, checked out sparse and read-only. The
  Markdown report lists these findings first, under "Findings that reach a
  cited file".

Output: a JSON report (`axiom-corpus/source-watch-report/v1`) with a summary,
one row per jurisdiction (corpus and published plan fiscal years, scopes and
the release selectors that carry them, findings, check counts) and every
check with its HTTP status, `Content-Length`, `Last-Modified`, `ETag` and,
for watched URLs, sha256. It also renders a Markdown table, worst status
first.

`.github/workflows/source-watch.yml` runs each registry on the 1st of every
month at 13:17 UTC (8:17am EST) and on demand. It downloads the previous
run's report to compare watched URLs, writes the table to the job summary,
and uploads the reports as an artifact kept 90 days.

Before the run, the workflow fetches the newest locked HTML file of each
held page (`--list-locked-html`, then `corpus fetch --paths-from ... --no-git
--no-cache`). For all programs that is 12,072 files, 881 MB, read only, by
content address from R2 `objects/sha256/`. It uses the read-only token that
CI already uses (`R2_CORPUS_READ_ACCESS_KEY_ID`,
`R2_CORPUS_READ_SECRET_ACCESS_KEY`) and the existing `R2_ACCOUNT_ID`,
`R2_ENDPOINT` and `R2_BUCKET` secrets. It adds no secret, and it writes
nothing to R2 or Supabase. Whether the scheduled workflow may read that
token is a decision for the reviewers. Without it, the fetch step logs a
notice and exits 0, and the watcher compares pages with last month's report
only.

### First run (December 6, 2026, 10:35pm EST)

332 checks in about 3.5 minutes:

- 55 of 56 jurisdictions are `newer_available`: the Clearinghouse lists FY2027
  plans for all of them, and the corpus holds FY2026 plans only. Indiana's
  FY2027 plan is posted but not linked from the index yet; only the
  next-year probe found it. The federal row is `current`.
- The Clearinghouse benefit-matrix index lists 67 FY2026 files and no FY2027
  file, which agrees with #11659 ("no FY2027 benefit matrix for any of the
  17 states" on November 22).
- `changed` (size differs from the locked copy): Michigan ERM 301, Montana's
  LIHEAP policy manual, Nebraska's LIHEAP guidance document.
- `gone` (404): New Mexico's FFY2026 point and income guide, Wisconsin's
  PY2026 WHEAP manual. Both probably have FY2027 successors.
- `unreachable`: Arizona DES (Cloudflare 403), Michigan MEAP manual and
  Treasury Table A (403), New Hampshire (403), Utah (500), FloridaCommerce
  (403), and four acf.gov pages behind the AWS WAF (HTTP 202).
- 146 HTML manual topics were reachable but not compared.

### Loop test (December 7, 2026)

The pilot's question was whether a finding goes away once its source is
ingested, and whether a second run stays quiet. Four more LIHEAP runs, on
the FY2027 ingest branch (#1031):

| Run | Watcher | Jurisdictions `current` | False findings |
|---|---|---|---|
| 1, after the ingest | as first run | 48 | 3: the ASPE poverty-guidelines page (`Last-Modified` moved, text the same), and the WI PY2026 and NM FFY2026 editions `gone` although their FY2027 successors are held |
| 2 | as first run | 48 | the same WI and NM findings |
| 3 | fixed: text hash, `superseded` | 51 | 0 (59 old editions `superseded`, 145 HTML pages `first_seen`) |
| 4 | fixed | 50 | 0 (all 145 HTML pages `unchanged`) |
| 5 (December 8) | page text compared with the locked HTML | 47 | 1: the ASPE poverty-guidelines page, whose menu changed. Fix: drop `<nav>`, `<header>` and `<footer>` (`TEXT_RULE` 2) |
| 6 | as run 5, with the fix | 48 | 0 |
| 7 | as run 6, with `dates_only` and entity decoding (`TEXT_RULE` 3) | 49 | 0 |
| 8 | as run 7, with the HTML parser and `format_only` (`TEXT_RULE` 4) | 48 | 0 |
| 9 (December 8, 2 min 8 s) | side menus, `page_chrome`, sha256 for files without `Content-Length` (`TEXT_RULE` 6) | 48 | 0. The same 6 real changes, `verified`. Vermont DCF now answers 401 to 7 URLs: `unreachable`, check by hand |

The remaining rows are `unreachable` only: publishers that refuse automated
requests (AZ, MI, NH, FL), Utah's HTTP 500, and the acf.gov WAF.

Runs 5 to 7 found 6 real changes that runs 1 to 4 could not see, because
the corpus took these pages before the first report: Alaska HAP addenda B,
C and G, and Pennsylvania LIHEAP handbook sections 600, 605.1 and 650.1. All
six are `verified` (two equal GETs that differ from the lock). Two pages are
`lock_type_mismatch`: the Missouri LIHEAP manual URL serves an HTML page
where the corpus locked a PDF, and in run 7 Utah's heat policy manual URL
(`.pdf`) answered 200 with a 47 KB HTML page where it answers 500 in runs 6
and 8. The report lists such sources in their own section.

## 3. From a finding to a signed release

A finding is a work order, not an ingest. The steps reuse the existing
ingest path unchanged:

1. A `newer_available` finding names the new URL and fiscal year. The new
   manifest entry copies the held one (`source_id`, extraction settings,
   metadata) with the new URL, `fiscal_year`, `source_as_of` and a new
   `citation_path` year segment (`.../liheap-plan/fy2027`). Phase 2 adds
   `--draft-manifests`, which writes these entries for review. The FY2027
   plans for all 56 jurisdictions are one batch, the same shape as the
   FY2026 batch (#670).
2. A `changed` or `gone` finding needs a person to read the new document
   first: a changed manual may only fix a typo, and a gone URL may have a
   successor at a new address. The decision goes into the manifest notes.
3. The ingest runs as today: `extract-official-documents`, `content-check`,
   `coverage`, then `sign-ingest-manifest ... --lock --push`, in a pull
   request. A new fiscal year is a new scope version; the old scope stays.
4. A selector on the rulespec-us pin line adds the new scopes (the lineage
   rules in `docs/release-gate-policy.md` apply). Under the publish rule in
   `AGENTS.md`, an agent may run `publish.yml` and `mirror-release.yml` for
   a selector it cut; activation still needs an explicit ask.

The watcher then reads the new lock, so the next report shows the
jurisdiction as `current`. The report history shows when each release was
first seen, when it was ingested, and when it was released.

## 4. Downstream: RuleSpec and PolicyEngine

When a release carries a newer source for a program, the work it opens
depends on what consumes that source:

- rulespec-us: a re-pin PR moves `.axiom/toolchain.toml` to the new release.
  `source-staleness.yml` already finds encodings whose
  `source_verification.source_sha256` no longer matches. A new fiscal year
  is a new citation path, so it is not "stale" in that sense; it needs an
  encoding issue per state ("encode FY2027 values from <citation>"), in the
  `pe-parity` style: the primary source, the expected values, and the
  PolicyEngine parameter it mirrors. For LIHEAP, rulespec-us has no
  encodings on `main` yet, so these issues join the open wave issues
  (#1467, #1481, #1891, ...).
- policyengine-us: one issue per state per fiscal year
  (`[LIHEAP] <State> FY2027 benefit table`), with the source link and page,
  the 60-day due date, and the parameter files that cite the previous year.
  An agent may draft the parameter PR from the corpus text; a person
  reviews it. This replaces the checklist in policyengine-us#11659.
- When a person must act (a bot-blocked publisher, two plan versions that
  disagree as in Florida, a provisional source such as Hawaii's draft
  matrix), the finding goes to that issue with the label `needs-human`.

Issue posting copies the state-legislative-tracker pattern: find the issue by
title, edit its body in place, never open a duplicate, and close it when the
state reaches `current` everywhere. It stays off until the team approves
the wording and the target repositories (see Questions). Until then the
report and the job summary are the output.

## 5. Status view

One row per jurisdiction and program:

| Column | Source |
|---|---|
| Published fiscal year | the watcher report |
| Corpus fiscal year, scope, release | the corpus manifests, locks and selectors |
| RuleSpec status | rulespec-us encodings citing the scope, and the pinned release |
| PolicyEngine fiscal year | parameter `reference` titles and URLs, checked against the date of the newest value (the Georgia caveat), and `verified_years` in policyengine-us `programs.yaml` |
| Days since first seen | the report history; red after 45 of the 60 days |

Phase 1 is the job-summary table. Phase 2 puts the table in the tracking
issue body. Phase 3 stores checks in Supabase (`corpus.source_watch_checks`:
`program`, `jurisdiction`, `kind`, `url`, `result`, HTTP fields, `sha256`,
`checked_at`, `run_id`) so the history outlives the 90-day artifact and the
axiom.org app can show it. The table belongs with the corpus facts, apart
from any LLM output, as the axiom-bills design keeps facts apart from
hypotheses.

## 6. All programs

`manifests/source-watch/all-sources.yaml` watches every corpus manifest that
no program registry watches (LIHEAP is excluded), grouped by program: SNAP,
TANF, Medicaid and CHIP, child care, WIC, SSI and state supplements, income
tax and credits, federal references, state multi-program bundles, the tariff
schedule, and non-US jurisdictions. It has no listings or probes yet: it
checks held sources only, so it finds changed and gone documents, not new
editions at new URLs.

### First full run (December 7, 2026, 8:01 to 9:53am EST)

37,261 distinct URLs from about 1,700 manifests in 1 hour 52 minutes with 48
workers. The largest host (www.dhs.state.il.us, 4,771 HTML manual pages at
one request per host at a time) sets the run time. This run used the HEAD
check for HTML pages; with the text hash, the first run of the workflow
takes up to about 4 hours and later runs about 2 (one GET per page).

| Result | URLs | Notes |
|---|---|---|
| `same_size` | 7,962 | |
| HTML (text recorded from the next run) | 24,492 | |
| `changed` | 313 | 113 on dphhs.mt.gov; some differ by only 1 to 12 bytes |
| `gone` | 77 | mostly prior tax-year forms (Ohio, Illinois, Massachusetts) |
| `unreachable` | 4,300 | 2,341 on www.dhhs.nh.gov (403); 774 with no response |

### End to end: findings against policyengine-us

A map from corpus source URLs to the policyengine-us parameter files whose
`reference` cites the same URL matched 1,608 URLs and 3,188 parameter files.
It reaches tax (909 URLs) and TANF and child care (370) well, and SNAP (18),
LIHEAP (1) and WIC (0) hardly at all: those references cite year-specific
URLs that the corpus holds under another year. 48 `changed` or `gone`
findings reach a cited parameter. Nine of them, checked by hand against the
live documents and policyengine-us `main`:

| Source | Verdict |
|---|---|
| Iowa IAC 441-170 (IAC 11/25/26, ARC 0773D) | Model gap, no pull request: from January 1, 2027 the earnings of every minor who is not the applicant parent are excluded; `ia/hhs/cca/income/minor_earnings_age` (14) and `minor_student_age` (18) no longer apply |
| Minnesota DHS-6413N copay schedule | Model gap: the held form is now marked EXPIRED; DHS-6413O (effective October 12, 2026) has new brackets. policyengine-us#11436 (draft) covers it |
| Missouri MHABD Appendix J | Already updated on `main` (2026-07-01 resource limits) |
| Oklahoma 538-S and 538-H, IRS Form 5695, Indiana CCDF policy manual, Missouri Appendix E, Kentucky OMVOLV | Values equal; only the reference year or page anchors are stale |
| Indiana TANF manual ch. 3400 | One cosmetic wording change |

So the watcher finds real model gaps, but only after a person or an agent
reads each finding, and most findings are reference-only.

### Second check and the noise filter (December 7, 2026)

The remaining 38 findings that reach a cited parameter, checked the same
way:

| Result | Findings | Follow-up |
|---|---|---|
| Value gap | IRS Schedule A (Form 940) for 2026: California is the only credit-reduction state (0.015); the Virgin Islands exit | policyengine-us#11833 (draft) |
| Value change | West Virginia CCAP Appendix B, republished November 4, 2026 under the October 1, 2024 header: two school-age rates differ | policyengine-us#11834 (draft) |
| Rule change | Louisiana Bulletin 139, LR 52:1793 (October 2026): the §103 definition that the special-needs test uses is deleted | policyengine-us#11835 (issue) |
| Reference only | Georgia, West Virginia, Oklahoma, IRS, New Mexico, Illinois, Massachusetts, Ohio, Kentucky: moved files, archived prior-year forms, new editions at the same URL, moved page anchors | policyengine-us#11832 (draft), except files that open pull requests already change |
| Watcher defect | Kentucky: 404 to HEAD, 200 to GET. tax.ohio.gov: 404 to non-browser clients. Illinois HFS: a 404 that a second request does not repeat | Fixed: the gone recheck and `unreliable_404_hosts` |

The first check's model gap (Iowa IAC 441-170) is policyengine-us#11829
(draft) and #11830 (issue).

The changed-file verification, run again on the 313 `changed` findings of
the first full run (December 7, 10:50 to 10:58am EST):

| Result | Files |
|---|---|
| `same_bytes` (the locked bytes, so not a change) | 2 |
| `regenerated` (rebuilt per request, under 0.1%) | 1 |
| `verified` (two equal downloads that differ from the lock) | 310 |
| `unstable` | 0 |

So nearly every size difference is a real change of bytes, including the
1-to-12-byte ones: the noise is in where the changes cluster, not in the
size check. Three hosts account for 191 of the 310 (dphhs.mt.gov 113,
hhs.iowa.gov 40, www.vdh.virginia.gov 38), and the host grouping shows each
as one row. 31 of the 310 reach a policyengine-us parameter file (165
citations, all exact URL matches; no other-edition match in this run). A
person now reads 31 findings first, not 313.

### Edition probes (December 7, 2026)

The all-programs registry has no listings, so until now it found changed and
gone documents only. Its `edition_probes` now try the next edition of each
held file whose URL carries a year. 1,182 held files carry a recent year in
their path.

The first live run (all years up to next year) took 13 minutes: 781 probes,
134 files found. A check of the 134 found three kinds of false hit, now
filtered:

| False hit | Example | Filter |
|---|---|---|
| A file API that serves a folder's document under any name | New Mexico TRD (`execute-api` URLs): the "2024" file is the held 2023 file, with its size and `Content-Disposition` name | Same size or same name as the held edition: `not_posted` |
| A number that looks like a year | Bills (`Session/2026/.../SB0071`, `2023RS/bills`), Michigan bulletins (`BPB/2018-016`), Indiana Medicaid manual chapters (`Medicaid_PM_2000`) | `edition_probes.exclude` |
| A successor released long ago | IRS `f5695--2014`: the corpus holds the current form at a URL without a year | Only this year's and next year's editions are probed |

The second run, with the filters (December 7, 1:26 to 1:37pm EST): 295
probes in 11 minutes. 205 `not_posted`, 20 HTML pages or redirects, 1 held
file served again, 44 `unreachable` (24 refused with 403, 17 timeouts or
connection errors), and 25 new editions:

| Program | New editions found |
|---|---|
| Income tax and credits | Wisconsin 2026 Form 1, Form 1 instructions and Schedules AD, H, SB, WD and WI-2441 (posted November 23 to December 1); California 2026 tax table and rate schedules; Virginia 2026 Form 760 (posted December 7) and 2027 Form 760ES; IRS 2026 Forms 2555, 4952 and 8815; Missouri 2026 weekly withholding table; Northern Mariana Islands 2026 Form 1040; Germany 2026 social insurance figures (two ordinances) |
| Medicaid and CHIP | CMS 2027 Medicare Advantage rate announcement |
| TANF and child care | Louisiana early childhood provider updates (February 2026) |
| Other | Oklahoma 2027 employer numbers; Belgium 2026 family benefit table |

So the probe finds real new tax-year releases a few weeks after they are
posted, at no cost to the monthly run (about 300 HEAD requests).

The 25 new editions, checked against policyengine-us `main` (December 7):

| Result | Editions | Follow-up |
|---|---|---|
| Value gap | Oklahoma Important Numbers for 2027: taxable wage base $24,400, maximum weekly benefit $703, maximum benefit amount $11,248; no conditional factor, so the base-period wages share is 50% | policyengine-us#11839 (draft) |
| Rule gap | Wisconsin 2026 Schedule H line 14: 25% of rent when heat is not included; policyengine-us uses 20% for every renter | policyengine-us#11840 (issue) |
| Values equal | Wisconsin 2026 brackets, standard deduction and phase-out, exemptions, credits and homestead limits; California 2026 rate schedules; Missouri 2026 weekly withholding table; Virginia 2026 Form 760 exemptions and filing thresholds | none |
| Not modeled | IRS 2026 Form 8815 phase-out and Form 2555 exclusion amounts; Form 4952 (no indexed amounts) | none |
| Out of policyengine-us scope | CMS 2027 rate announcement, Northern Mariana Islands Form 1040, Germany and Belgium tables, Louisiana provider updates (no CCAP values) | none |

Policyengine-us already had explicit 2026 values for Wisconsin and California
before the forms were posted, so for tax years the probe mostly confirms. The
value gap was a state agency number for next year.

Citation matching missed most of these at first: 4 of the 25 reached a
cited file. A four-digit year after letters (`TaxForms2025`) is now an
edition token, and 14 of the 25 reach one.

Next steps, in order of need (the recall test below sets the order):

1. Compare each HTML page's text with its locked file. Done (section 2 and
   the recall test below).
2. Listings per program for releases whose URL carries no year. Started:
   `series` reads the CT DSS plan page and six Federal Register searches.
   Still open: the FNS document listing for the SNAP COLA, state SNAP
   standard utility allowance pages, the IRS revenue procedures and the
   Oregon transmittals (no stable listing).
3. Document identity beyond year tokens (form numbers such as DHS-6413N to
   6413O), so a citation of the old form matches the new one.
4. Page chrome. Done for menus, side menus and landmark roles; one
   per-host `page_chrome` entry (CMS). Add entries as new hosts show
   chrome without a landmark role.

### Series: documents with a new number (December 8, 2026)

Some documents get a new number with each edition, so no URL probe can find
the next one. `series` in the all-programs registry reads a public listing
that names them, where a stable one exists:

| Series | Listing | First live run (December 8) |
|---|---|---|
| `ct-tanf-state-plan` | CT DSS "TANF state plans and federal reports" page | New: CT TANF State Plan 2027 - 2029; the corpus holds 2024 - 2026 |
| `medicare-part-a-premiums` | Federal Register API, CMS | New: CY 2027 notice, FR doc. 2026-23604 |
| `medicare-inpatient-deductible` | Federal Register API, CMS | New: CY 2027 notice, FR doc. 2026-23603 |
| `medicare-part-b-rates` | Federal Register API, CMS | New: rates beginning January 1, 2027, FR doc. 2026-23601 |
| `ssa-cola-determinations` | Federal Register API, SSA | New: "Cost-of-Living Increase and Other Determinations for 2027", FR doc. 2026-21796 |
| `hhs-poverty-guidelines` | Federal Register API, HHS | Current (2026, held in a LIHEAP manifest) |
| `wic-income-eligibility` | Federal Register API, FNS | Current (2026/2027) |

The check reads 7 listings and takes about 13 seconds, most of it a second
read of every corpus manifest. A first version looked up held editions only
in the registry's own manifests and reported the 2026 poverty guidelines as
new: the LIHEAP registry watches the manifest that holds them. Held editions
now come from every manifest.

Known gaps, with no stable public listing for a non-browser client:

- **IRS revenue procedures** (`irs-drop/rp-YY-NN.pdf`). The inflation
  adjustments are a new Rev. Proc. number each year (Rev. Proc. 2026-35 for
  tax year 2027). The Internal Revenue Bulletin index lists bulletins, not
  their contents, so finding the right Rev. Proc. needs each bulletin read.
  The IRS newsroom release names it, but its title changes each year.
- **Oregon OEP transmittals** (`pt26033.pdf`). The transmittal index page
  (`odhs/transmittals/Pages/oep.aspx`) builds its list with JavaScript; the
  HTML holds no transmittal link.
- **Michigan Treasury taxpayer notices** (recall gt04): unreachable from the
  watcher (the host refuses non-browser clients).

## Recall test (December 8, 2026)

The LIHEAP and loop tests measured detection and false findings for LIHEAP
only. This test measures what the watcher misses in the other programs.

Method:

1. A separate agent, which had seen no watcher output, chose 25 held
   documents with a 2026 new edition or a changed file. It confirmed each
   one from an official announcement, a dated listing, or a revision date
   printed in the new document. The list was fixed (sha256 `13597b36...`)
   at 11:54am EST, before the run.
2. The watcher at #1030 head (commit 7171f4484) ran with the all-programs
   settings on the 25 manifests that hold these documents or another
   edition of them: 11:55am to 12:38pm EST, read only, no change to the corpus
   or the locks. There was no previous report, as in a first monthly run.

Six of the 25 are not valid tests, because the corpus already held the new
edition: the FY2027 SNAP COLA page and the 2026-27 WIC income guidelines
are held at their new URLs (the watcher marks the old WIC URL
`superseded`), and the Washington copay table, South Dakota rates, Michigan
WIC 2.05 and Indiana CCDF manual changed before the corpus took its copy.
The watcher still reports a later change of the Indiana manual.

| ID | Document | Change | Result | Cause of a miss |
|---|---|---|---|---|
| gt01 | IRS Form 5695 | same URL, file changed | found: `changed`, verified | |
| gt02 | IRS Schedule R instructions | same URL, file changed | found: `changed`, verified | |
| gt06 | Oklahoma Form 538-H | same URL, file changed | found: `changed`, verified | |
| gt07 | New Jersey NJ-1040-ES instructions | same URL, file changed | found: `changed`, verified | |
| gt25 | Utah UI claimant guide | same URL, file changed | found: `changed`, verified | |
| gt04 | Michigan income tax rate notice, 2026 | new URL | unreachable: 403 | Publisher blocks automated requests |
| gt10 | Vermont 3SquaresVT tables (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt12 | Los Angeles County CalWORKs maximum aid payments (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt13 | Santa Clara County CalWORKs standards chart (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt17 | SSA POMS SI 02220.018 (HTML) | same URL, page changed | missed: `unverified` | HTML page: text not read on this run |
| gt18 | SSA POMS SI 04040.020 (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt21 | Texas MEPD handbook A-2100 (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt23 | Utah CHIP manual 202-2 (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt24 | DOL FUTA credit reductions page (HTML) | same URL, page changed | missed: `first_seen` | HTML page: no earlier text to compare |
| gt03 | IRS Rev. Proc. 2023-34 to 2026-35 | new URL | missed: `same_size` | New number, not a year: no listing |
| gt05 | Alabama Form 40 booklet, `2025/01/24f40bk.pdf` to `2026/01/25f40bk.pdf` | new URL | missed: `same_size` | Two-digit tax year in the file name and a publication-month folder: no edition probe |
| gt09 | Oregon SNAP transmittal PT-25-034 to PT-26-033 | new URL | missed: `same_size` | New number: no listing |
| gt11 | Connecticut TANF state plan 2024-2026 to 2027-2029 | new URL | missed: `same_size` | New file name pattern: no listing |
| gt22 | Federal Register CY2026 to CY2027 Part A premiums notice | new URL | missed: `first_seen` | New document number: no Federal Register search |

Recall: 5 of 19 (26%), and 5 of the 18 reachable (28%). All five finds are
files at the same URL; the watcher found no new edition at a new URL and no
changed HTML page.

What would catch each class of miss:

| Class | Misses | Fix | Checked |
|---|---|---|---|
| HTML page with no earlier text | 8 | Compare the live page text with the text of the locked HTML file, not only with last month's report | The locked text differs from the live text on all 8 pages, with real edits (new dates, amounts and revision numbers). On 40 other held HTML pages from the same manifests, 34 had the locked text and 6 differed (some real revisions, some artifacts of picking the locked version in the test script, and one page locked as PDF bytes) |
| New number or new file name | 4 (gt03, gt09, gt11, gt22) | Listings per publisher: the IRS `irs-drop` index or the Internal Revenue Bulletin, the Oregon transmittal index, the Connecticut DSS state plan page, the Federal Register API by agency and title | Not built |
| Two-digit year | 1 (gt05) | Per-host edition templates (`{yy}f40bk.pdf` under `{yyyy}/{mm}/`) or the Alabama forms listing | Not built |
| Blocked publisher | 1 (gt04) | Manual check, as now | |

With the locked-text comparison, recall on this list would be 13 of 18
reachable (72%); with the four listings and the Alabama template, 18 of 18.
The locked-text comparison needs the locked HTML bytes, so the monthly
workflow would fetch the HTML scopes from R2 (read only) before the run.

### Second run: locked-text comparison (December 8, 2026)

The same 19 valid documents (list sha256 `13597b36...`, unchanged), the
same 25 manifests and settings, with the locked-text comparison of
section 2 (`TEXT_RULE` 4, working tree on commit f3552f5ff): 1:37 to
1:56pm EST, read only, no previous report. The locked HTML bytes came from
the local content cache, as `corpus fetch` puts them in CI.

| ID | First run | Second run |
|---|---|---|
| gt10, gt12, gt13, gt17, gt18, gt21, gt23, gt24 (HTML pages) | missed | found: `changed`, verified (text differs from the locked copy, the same on two GETs) |
| gt01, gt02, gt07, gt25 (files) | found | found |
| gt06 (Oklahoma Form 538-H) | found | missed: `unverified`. The server sent no `Content-Length` on this run, so the size was not compared |
| gt03, gt05, gt09, gt11, gt22 | missed | missed (same causes: no listing, two-digit year) |
| gt04 | unreachable | unreachable |

Recall: 12 of 19 (63%), and 12 of the 18 reachable (67%), up from 5 of 19.
All 8 HTML pages are found. Expected 13: Oklahoma's server drops
`Content-Length` on some answers (an earlier run found the change); a GET
fallback for a file without `Content-Length` would close that gap.

False findings. The run reported 123 changed pages beyond the ground
truth, 102 of them in two host groups (SSA POMS 68, Texas handbooks 34).
Most carry new revision numbers or dates beside text edits (Texas revision
26-4, POMS transmittals). Classes that are false, and what was done:

| Class | Pages | Now |
|---|---:|---|
| POMS date stamps only ("Effective Dates", "Batch run") | 142 | `dates_only`, no finding |
| IRS site search box (a `<label>` and a `hidden` result list) | 17 | dropped from the visible text |
| Spacing and dashes only (Texas `A—1811` to `A-1811`, POMS `( SI ... )`) | 7 | `format_only`, no finding |
| IRS language menu ("Other languages") removed | 4 | still reported |
| FNS menu label ("Locate Retailers" to "SNAP Retailer Locator") | 1 | still reported |

The 4 IRS pages and the FNS page were the known false findings that
remained; the third run below removes them. Some
other changed pages mix a spacing change with a text change and stay
`changed`, which is right. The 40 held HTML pages sampled before (other
than the ground truth) give 0 false findings: 34 `unchanged`, 3
`dates_only` (POMS), 1 real change (POMS SI 00601.000, TN 82), 1
`lock_type_mismatch` (an FNS page locked as a PDF) and 1 with no locked
bytes (a Vermont page whose manifest records no version).

### Third run: refinements (December 8, 2026)

Before the third run, the 123 changed pages of the second run were fetched
again and classified by hand against their locked copies:

| Class | Pages | Cause or content |
|---|---:|---|
| False finding | 13 | IRS side menu ("Other languages", 6 pages), CMS related-press-releases column (2), POMS date stamps beside a re-spaced link (4), a POMS effective date that moved back (1) |
| Real: new revision or transmittal number | 83 | Texas handbook revisions 26-4 and 26-5, POMS transmittals |
| Real: table of contents | 13 | POMS chapter tables whose sections have new transmittals |
| Real: values or text | 8 | CalWORKs MAP levels (LA County, Santa Clara), the IRS estate-tax letter fee, the Utah CHIP non-citizen policy, Publication 915 for 2026, the Texas budget chart, the Vermont tables |
| Real: wording only | 6 | the law renamed on two FNS pages, an IRS "historical content" notice, LA County spelling fixes, a Utah telephone line, the FUTA list moved from "potential" to "final" |

Fixes: side menus and ARIA landmark menus are dropped from the page text,
`page_chrome` names the CMS column, a passage that differs only in spacing
may sit beside a date stamp in `dates_only`, and doubly encoded entities
are decoded (`TEXT_RULE` 6). With them all 13 false findings are gone and
the 110 real changes remain. Also new: files without `Content-Length` are
compared by sha256, `edition_probes.templates` (Alabama two-digit years)
and `series` (listings for documents with a new number).

The watcher at #1030 head d93da114f ran on the same 25 manifests and the
same fixed list from 3:48 to 4:07pm EST (19 minutes 15 seconds):

| ID | Second run | Third run | How |
|---|---|---|---|
| gt05 Alabama Form 40 booklet | missed | found | `next_edition` from the Alabama template |
| gt06 Oklahoma Form 538-H | missed (no `Content-Length`) | found | `changed`, verified (the server sent a size this time; Forms 511-NR and 538-S came without one and were compared by sha256) |
| gt11 Connecticut TANF state plan 2027-2029 | missed | found | `series_new_edition` from the DSS plan page |
| gt22 Federal Register CY 2027 Part A premiums | missed | found | `series_new_edition` from the Federal Register API |
| gt03 IRS Rev. Proc. 2026-35 | missed | missed | no stable listing (known gap) |
| gt09 Oregon transmittal PT-26-033 | missed | missed | no stable listing (known gap) |
| gt04 Michigan rate notice | unreachable | unreachable | publisher blocks automated requests |

Recall: 16 of 19 (84%), and 16 of the 18 reachable (89%), up from 12 of 19.
gt05 needs a caveat: the corpus already holds the tax year 2025 booklet in
`us-al/form/2026-09-10-tax-state-forms-ty2025`, a manifest the recall
registry leaves out. A full run does not report it. Without gt05, recall is
15 of 18 (83%) and 15 of 17 reachable (88%).

False findings: none found. All 110 changed-page findings are in the set
classified as real above, the 12 changed files differ from the lock by
sha256 on two fetches, the 4 `gone` POMS sections answer 404 twice, and
the 11 new editions are real (the Alabama TY2025 booklet as noted above).
The series check also found the CY 2027 Medicare Part B and inpatient
deductible notices and the 2027 SSA COLA notice, which the list did not
contain; draft axiom-corpus#1037 ingests them with the two ground-truth
documents.

## Plan

1. Pilot: LIHEAP registry, watcher, tests, monthly workflow, report only
   (this pull request).
2. Ingest the FY2027 LIHEAP plans and refreshes (#1031) and cut the release
   selector (#1032). Done as drafts; the loop test above passed on them.
3. All-programs registry with per-program summaries (this pull request).
4. Make findings actionable: the gone recheck, changed-file verification
   against the lock, host grouping and citation matching (`--cited-by`)
   from section 2 (this pull request). Document identity beyond year tokens
   is still open. Edition probes for every held file whose URL carries a
   year (this pull request). The text of each HTML page compared with its
   locked copy, which the workflow reads from R2 (this pull request).
5. Turn on issue upserts, after approval; close policyengine-us#11659 in
   favor of them.
6. Listings and probes per program; Supabase check history and the axiom.org
   status page.

## Questions

- Who acts on the findings for each program, and in which repository do the
  issues go (policyengine-us for LIHEAP values, rulespec-us for encodings)?
- May the workflow post issues and comments itself, or does a person copy the
  table each month?
- Bot-blocked publishers (acf.gov's WAF, Cloudflare, Akamai): check them by
  hand, or allow the browser-impersonation route one ingest used on
  September 15, 2026 for acf.gov?
- The December 2 LIHEAP depth audit (28 states with material gaps) is not in
  GitHub. Where is it, so the status view can include it?
