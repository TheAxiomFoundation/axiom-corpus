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
| Held source | HEAD each corpus source URL | Size differs from the locked bytes: `changed`. 404 or 410: `gone`. 202 (WAF challenge), 401, 403, 429, 5xx: `unreachable` |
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
  not. They count as `unverified` until a per-source content selector exists
  (phase 2).
- A size comparison is cheap and exact for a changed PDF, but equal size
  does not prove equal bytes. A `verify_hash` mode (GET and sha256 against
  the lock, phase 2) can run quarterly or on demand.

Output: a JSON report (`axiom-corpus/source-watch-report/v1`) with a summary,
one row per jurisdiction (corpus and published plan fiscal years, scopes and
the release selectors that carry them, findings, check counts) and every
check with its HTTP status, `Content-Length`, `Last-Modified`, `ETag` and,
for watched URLs, sha256. It also renders a Markdown table, worst status
first.

`.github/workflows/source-watch.yml` runs each registry on the 1st of every
month at 13:17 UTC (8:17am EST) and on demand. It downloads the previous
run's report to compare watched URLs, writes the table to the job summary,
and uploads the reports as an artifact kept 90 days. It needs no secrets.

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

## 6. Generalize after the pilot

Each program needs a registry and, where the publisher has no index page,
a probe kind:

| Program | Sources | Probe |
|---|---|---|
| SNAP | FNS COLA memo (August), income eligibility standards, state SUA tables, state manuals | FNS document listing; Federal Register API search for notices; state manual pages with content selectors |
| TANF | state payment standards, state plans (ACF, every 3 years), manuals | state pages with content selectors; ACF plan listing |
| Child care (CCDF) | CCDF plans (triennial), payment-rate schedules | ACF CCDF plan listing; state rate pages |
| State tax | tax tables, forms, instructions (annual) | the next tax year's URL template on each revenue department site |

New probe kinds, in order of need: `page_content` (GET, extract one CSS or
XPath region, hash the normalized text), `federal_register` (the API's
document search by agency and term), and `verify_hash` (GET and compare with
the locked sha256).

## Plan

1. Pilot (this pull request): LIHEAP registry, watcher, tests, monthly
   workflow, report only.
2. Ingest the 56 FY2027 LIHEAP plans as one batch, and decide the `changed`
   and `gone` findings above.
3. Turn on issue upserts for LIHEAP in policyengine-us, after approval;
   close #11659 in favor of them.
4. `--draft-manifests`, `page_content` and `verify_hash`.
5. SNAP, TANF, CCDF and state tax registries.
6. Supabase check history and the axiom.org status page.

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
