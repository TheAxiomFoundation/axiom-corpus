# Axiom Corpus Agent Rules

This repository owns source-first legal corpus ingestion. Prefer the corpus
pipeline under `src/axiom_corpus/corpus/` for new work.

This file holds the repository's agent instructions for every tool. `CLAUDE.md`
imports it, so every agent reads the same rules; add or change a rule here, once.

## Repository role

`axiom-corpus` owns official source-document ingestion. It downloads, snapshots,
normalizes, and publishes source text into corpus artifacts and Supabase. It does
not own executable policy encodings.

Encodings live in jurisdiction rules repositories such as `rulespec-us` and
`rulespec-us-co` as RuleSpec `.yaml` files. Encoder and validation behavior lives in
`axiom-encode`.

## Repo boundaries

- Source text and provenance: this repo.
- RuleSpec encodings: rules repositories.
- Encoder/validator logic: `axiom-encode`.
- App/browser UI: `axiom.org`.

When a provision repeats a value from another source, represent that in the
rules repo with RuleSpec metadata and source verification. The corpus repo should
only make the source text available.

## Workflow scope

- Use this repository's corpus adapters, manifests, CLI commands, release tooling, and Axiom project instructions as the operating procedure for corpus work.
- Do not use PolicyEngine workflow skills or PolicyEngine implementation skills for Axiom corpus, RuleSpec, encoding, or oracle-parity tasks. PolicyEngine may appear as downstream comparison context, but it does not define the ingestion workflow.
- If a reusable workflow is missing, add or propose an Axiom-specific skill or project instruction instead of borrowing a PolicyEngine skill.

## Current architecture

```
official source document
  -> manifest/catalog entry
  -> axiom-corpus-ingest extractor
  -> data/corpus/{sources,inventory,provisions,coverage}
  -> R2 bucket: axiom-corpus
  -> Supabase schema: corpus
  -> corpus.provisions
```

The source document itself may be stored in R2 for provenance. Generated
normalized provision rows are loaded into Supabase. Do not store executable
encodings in this repo.

## Corpus artifacts and sources

- Do not add durable AKN/Akoma Ntoso outputs to this repository, R2, or the
  Supabase schema.
- Durable corpus artifacts are official source snapshots, source inventory,
  normalized provision JSONL, coverage reports, analytics snapshots, and
  release manifests.
- Treat Supabase `corpus.provisions` as the serving database projection, not as
  the canonical source of truth.
- Use primary official government sources. Do not ingest secondary summaries
  such as State Options Reports, Justia, FindLaw, or LegiScan unless explicitly
  directed for a separate non-canonical experiment.

## Corpus bytes outside git

- When `.axiom/corpus-locks/` exists, protected corpus files
  (`data/corpus/{sources,inventory,provisions,coverage}`) are never tracked in
  git. Git keeps one lock file per scope (path, sha256, size of every file),
  and the bytes live in a shared cache (`~/.axiom/corpus-cache`) backed by R2
  `objects/sha256/`. `data/corpus` holds only what has been fetched. See
  `docs/corpus-storage.md`.
- Fetch what a task reads: `axiom-corpus-ingest corpus fetch <scope>` (or
  `--path`, `--release`, `--all`). Code-only tasks fetch nothing. The test
  suite reads real corpus data and needs `corpus fetch --all` (APFS clones:
  almost no extra disk); without it, pytest stops before it collects a test.
  For focused tests that read no corpus files, set
  `AXIOM_CORPUS_PARTIAL_TESTS=1` instead, and run them without `-n`: the
  session then fails if a test opens a locked file the checkout lacks. Under
  `-n` that check can't fail the run. It also misses `exists()` calls,
  directory listings and subprocess reads, so run the full suite on a fully
  fetched tree. CLI commands and `load_provisions`/`load_source_inventory`
  fetch the locked inputs they name.

```bash
uv run axiom-corpus-ingest corpus fetch us-ca/statute       # scopes, --path, --release, --all
uv run axiom-corpus-ingest corpus status                    # present / missing / unlocked
uv run axiom-corpus-ingest sign-ingest-manifest ... --lock --push  # sign, lock the scope, upload its new objects
```

- After an ingest, `sign-ingest-manifest ... --lock --push` writes the scope's
  lock and uploads its new objects; commit the lock with the signed manifest.
  Never `git add -f` corpus files.
- `--command` is public once signed, so it names no path on your machine:
  repository files by their repository-relative path (the signer rewrites
  absolute paths inside the checkout), scratch, cache and tool directories by
  a placeholder such as `TMPDIR=<scratchpad>` or `<ocr-cache>`, and a
  parenthetical naming the run note under `docs/ingest-runs/`. The signer
  refuses any other path under `/Users`, `/home`, `/root`, `/private`, `/tmp`,
  `/var/folders`, `/var/tmp`, `/Volumes`, `/mnt` or `/media` (in any case,
  after `-o`, `@` or a `$VAR`/`$1`, and however spelled, quoted or escaped:
  `//Users`, `/var/../tmp`, `/U\sers`, also inside a command substitution),
  any `~/`, `$HOME/` or `$TMPDIR/` path,
  and any `file:` URL, inside the checkout or not. A path inside a source URL
  argument (its query or fragment) is the URL's and is kept; whitespace, an
  unquoted `>`, `;` or `&`, or a command substitution ends that exemption. It
  only rewrites a checkout path where the shell word still names the same file
  (never where the shell would expand the name; a whole word keeps a slash, as
  in `./tool`, so it is never looked up as a command), and refuses the rest. It also
  refuses a manifest with such a path in any field, and
  `tests/test_ingest_manifest_local_paths.py` fails CI on any that reaches the
  tree. `.axiom/ingest-manifest-local-paths.yaml` grandfathers the fourteen
  signed before the guard (axiom-corpus#896); it only shrinks.
- Run notes (`docs/ingest-runs/`), closure work (`docs/coverage/`),
  reasoning logs and source manifests (`manifests/`) are public too, so they
  follow the same rule. Name repository files by their repository-relative
  path, or `<axiom-corpus checkout>/data/corpus` when the note's commands run
  in another worktree. Name directories on your machine by a placeholder such
  as `<axiom-corpus worktrees>/<name>` (another checkout of this repository),
  `<rulespec-us>` (a sibling repository), `<axiom-cache>` (`~/.axiom`),
  `<scratchpad>` (a temporary directory) or `<uv-cache>`. A manifest's `local_path` names the
  retained copy where the corpus locks it (`../data/corpus/sources/...`) and
  `download_dir` is `../data/corpus/downloads/...`, both relative to the
  manifest. `tests/test_record_local_paths.py` fails on a record that holds a
  local path, in prose, markup and escaped JSON or YAML as well as commands.
  `.axiom/record-local-paths.yaml` grandfathers only records that an ingest
  manifest attests in `reasoning_logs` (axiom-corpus#896); it only shrinks.
- An ingest you were asked to do includes `corpus push` of its own new objects
  (Max, 2026-09-30). They are content-addressed and write-once under R2
  `objects/sha256/`: an upload never overwrites an object and publishes
  nothing. CI fails an ingest pull request until R2 holds every object its new
  lock entries name. Any other R2 write, any release publication or mirroring,
  and activation still need the user's explicit ask, except the `publish.yml`
  and `mirror-release.yml` runs that the next rule allows.
- An agent may publish and mirror a release without asking, and never activate
  it, when all of these hold (Max, 2026-11-30):
  - an Axiom session cut the release's selector from its own merged pull
    requests;
  - that selector merged on this repository's gates;
  - everything the release carries is public-law content with no licensing
    question; and
  - no one else owns the release. A release another person owns is theirs to
    publish and mirror.

  The permission covers two dispatches only: `publish.yml`, including the
  Supabase staging and release registration it runs, then, only after that run
  succeeds, `mirror-release.yml`. Activation (`activate-release.yml`,
  `scripts/activate_release.py`, `publish_corpus.py --activate`) still needs
  the user's explicit ask and the `release-activation` reviewer.
- A branch opened before the switch (#774) that tracks corpus files: merge
  `main`, run `axiom-corpus-ingest corpus migrate`, commit, then
  `corpus push --changed-since origin/main`.

## Infrastructure

- R2 bucket: `axiom-corpus`
- R2 credentials: `~/.config/axiom-foundation/r2-credentials.json`
- Supabase source text: `corpus.provisions`
- Local converter cache root: `~/.axiom/`
- Local encoding scratch root, when needed: `~/.axiom/workspace`

## Commands

```bash
uv sync --extra dev

# Focused corpus tests (need `corpus fetch --all`)
uv run --extra dev pytest -q -m "not integration and not slow"

# Focused tests that read no corpus files, on a checkout without
# `corpus fetch --all` (leave out `-n`)
AXIOM_CORPUS_PARTIAL_TESTS=1 uv run --extra dev pytest -q tests/<test_file>.py

# Extract official manifest-driven documents
uv run axiom-corpus-ingest extract-official-documents \
  --base data/corpus \
  --version <version> \
  --manifest manifests/<manifest>.yaml

# Extract California CalFresh regulations (CDSS MPP §63 DOCX)
uv run axiom-corpus-ingest extract-california-mpp-calfresh \
  --base data/corpus \
  --version <version> \
  --manifest manifests/us-ca-cdss-mpp-calfresh.yaml \
  --download-dir <local-cache-dir>

# Stage normalized provisions in Supabase. This never changes visibility;
# missing parents fail as corpus defects.
uv run axiom-corpus-ingest load-supabase \
  --provisions data/corpus/provisions/<scope>/<version>.jsonl

# Validate an explicit immutable named selector without external writes.
uv run --extra dev python scripts/publish_corpus.py \
  --release manifests/releases/<name>.json \
  --dry-run

# Check that every navigation_nodes scope has matching current_provisions
uv run axiom-corpus-ingest verify-release-coverage

# Content findings of a new scope (page navigation, chrome-prefixed bodies,
# hollow document roots, version pickers); validation fails on unrecorded ones.
# CI checks every locked scope against manifests/release-content-baseline.json.
uv run axiom-corpus-ingest content-check <jurisdiction>/<document_class>/<version>
```

## Release selectors

A selector may not select a scope listed in `manifests/withdrawn-scopes.yaml`
unless its entry grandfathers that selector; see `docs/release-gate-policy.md`.

A new selector names the selector it succeeds first in its description, cuts
from the newest selector of its line, and keeps a version of every
`(jurisdiction, document_class)` pair that selector carries, unless
`manifests/selector-lineage-baseline.yaml` records the drop, the fork, or the
selector as the first cut of a line; see
`docs/release-gate-policy.md#selector-lineage`. Its entries are append-only and
dated: a decision about a recorded fork made on a later day is a new entry for
its predecessor, never an edit of an entry from an earlier day.

## Named-release visibility model

`load-supabase` only stages immutable version rows. A tracked named selector is
only a cut plan. `scripts/publish_corpus.py` content-addresses and reads back R2
artifacts, checks exact staged provision and navigation counts, deep-validates, then creates an
Ed25519-signed release object. Publication does NOT move serving.

Activation is a separate, deliberate step (`scripts/activate_release.py`, or
`publish_corpus.py --activate`): `corpus.activate_corpus_release` rechecks counts
and repoints serving. Serving follows a per-`(jurisdiction, document_class)`
active map (`corpus.active_scope_pointer`), so activating a release repoints only
the pairs it carries and never un-serves another jurisdiction; overlaps resolve
last-activation-wins per pair and every takeover is recorded in
`corpus.scope_activation_history` (see axiom-corpus#408). `corpus.current_provisions`
and navigation follow that map's exact version membership. Preview a takeover
with `activate_release.py --dry-run`.

The release name `current`, per-scope `publish`/`unpublish`, publish-on-load,
scope auto-registration, and missing-parent synthesis do not exist. See
`docs/named-release-publication.md`.

## State statute work

- Pick one jurisdiction at a time from
  `manifests/state-statute-agent-queue.yaml`.
- Add or repair one source-first adapter, then wire it through
  `extract-state-statutes` or a dedicated CLI command.
- A successful state statute task writes all four scoped artifacts:
  `sources/`, `inventory/`, `provisions/`, and `coverage/`.
- Coverage must be complete before a state is proposed for release promotion.
- Do not publish to R2, load Supabase, merge to `main`, or delete old production
  rows unless the user explicitly asks for publication. The only exceptions
  are an ingest's own `corpus push` of content-addressed objects, which is not
  publication, and the `publish.yml` and `mirror-release.yml` runs that the
  publish rule above allows, including the Supabase staging inside them.

## Required checks

Run focused tests for the adapter and CLI you changed. Before handing off, run:

```bash
uv run --extra dev ruff check .
uv run --extra dev mypy src/axiom_corpus/corpus --ignore-missing-imports
uv run --extra dev python -m pytest -q
uv run --extra dev towncrier check
```

For a production-ready state statute scope, also run:

```bash
uv run --extra dev axiom-corpus-ingest coverage \
  --base data/corpus \
  --source-inventory data/corpus/inventory/<jurisdiction>/statute/<version>.json \
  --provisions data/corpus/provisions/<jurisdiction>/statute/<version>.jsonl \
  --jurisdiction <jurisdiction> \
  --document-class statute \
  --version <version> \
  --write
```

## Branches, not forks

Push branches to `TheAxiomFoundation/axiom-corpus` itself, never to a fork: a
fork-head pull request run does not receive this repository's Actions variable
`AXIOM_CORPUS_INGEST_PUBLIC_KEY`, so the authentication-gate tests in
`tests/test_state_snap_manual_queue.py` fail by design. See CONTRIBUTING.md.

## GitNexus index

One shared index serves every session. `.gitnexusrc` names it and sets
`skipAgentsMd`, so `gitnexus analyze` run from the CLI writes no generated block
into this file or `CLAUDE.md`. An analyze that doesn't read `.gitnexusrc`, such
as one started from the `gitnexus serve` web server, can still add one. Whatever
wrote it, never commit a generated GitNexus block (`gitnexus:start` to
`gitnexus:end`) to either file.

- **Home.** The index lives on a locked worktree of `origin/main` that `gitnexus-index` keeps; `gitnexus-index doctor` prints its path. The graph shows `origin/main` as of the last refresh, not your branch.
- **Refresh.** Run `gitnexus-index refresh axiom-corpus`. `gitnexus-index doctor` checks the setup. Don't run `gitnexus analyze` or a floating runner in a working checkout: `.gitnexusrc` names this index, so analyze there can index the whole checkout and then refuse to register a second path. If the CLI says your cwd is a sibling clone and tells you to re-run `gitnexus analyze`, ignore that.
- **Impact and context.** Pass `repo: "axiom-corpus"` to the MCP tools. The CLI form is `gitnexus impact "symbolName" --direction upstream --repo axiom-corpus`.
- **Before you edit.** You must run `impact` (direction upstream) on a symbol before you edit it; never edit a function, class, or method without that analysis. For an edit outside any symbol, such as an import, set `target` to the file's path. Read the result by **Symbol identity** and **Unresolved symbols**, and report its callers, processes, and risk. A text search does not replace it.
- **Before you commit.** You must pass the branch check before every commit: **Your branch's changes**, **Symbol identity**, **Source review** and **Unresolved symbols** below. A regression review uses the same check.
- **Read-only questions.** Graph analysis comes first even when you won't edit: to trace callers, dependencies, imports, or execution flow, you must use `query` for concepts and flows, `context` for a named symbol, or `impact` for blast radius. Fall back to a text search only when the graph returns nothing or `UNKNOWN`, or for literals.
- **Reading risk.** Warn on HIGH or CRITICAL `risk` before you edit, never ignore it, and never use `riskSharedAxes` to waive it. Treat `risk: UNKNOWN` as unresolved, not as low: an empty caller set can also mean callers the index cannot resolve (plain-object property access, dynamic dispatch, cross-language calls). Confirm with a text search before you change or delete such a symbol.
- **Renames.** Never rename a symbol with find-and-replace: use `rename`, which follows the call graph. Call it only with `dry_run: true`, because an applied rename writes to the shared index worktree, not your checkout. The preview reads the shared graph and the index worktree's current files, and neither shows your branch, so review each edit it lists, make the right ones in your session checkout, and search there for the old name with the three commands in **Source review**.
- **Your branch's changes.** Take your changed files from git, not from GitNexus. At the repository root, with `base=$(git merge-base origin/main HEAD)`, use four lists:
  - `git diff --name-only $base` is the net change from the merge base to your working tree.
  - `git diff --cached --name-only $base` is the net change from the merge base to your staged snapshot.
  - `git diff --cached --name-only HEAD` is what you have staged since `HEAD`, including a staged revert that the two net lists drop.
  - `git ls-files --others --exclude-standard` is your new, untracked files.

  Stage exactly what you will commit and check that staged snapshot, because `git commit -a`, path arguments and patch mode record content the second and third lists don't show. Read the three diffs (the same commands without `--name-only`) and the new files to find each symbol you changed. A moved or renamed file can show no hunks, so read its old copy (`git show HEAD:<old path>` or `git show $base:<old path>`) and count the file and every declaration in it as changed. Then run `impact` by name on each symbol, with `file_path` (the CLI's `--file`) set to the symbol's file as git prints it, such as `src/axiom_corpus/archive.py` (an absolute or `./` path finds nothing, even for a symbol the index holds). Pass `includeTests: true` (the CLI's `--include-tests`) too, because by default `impact` leaves out callers in test files (for a function or class in `src/` it finds none there either way; see **Source review**). For a symbol or file you deleted, renamed or moved, give `impact` its old name and path, which are the ones the index holds. For a change outside any symbol, such as an import, set `target` to the file's path and leave out `file_path`. The graph can't show the callers your branch adds, so take those from the same diffs and files. In this repo this check replaces `detect_changes`. Don't rely on `detect_changes` here: it compares your diff's line ranges with each symbol's lines at the index commit, so where lines have moved between that commit and your branch it can name the wrong symbols, or none at risk "low".
- **Symbol identity.** A result can describe a different symbol: `file_path` matches any indexed path that contains it, and two symbols in one file can share a name. The index holds only what `origin/main` declared at the index commit, the `lastCommit` that `list_repos` shows for axiom-corpus. Before you rely on a result, read the file at that commit (`git show <lastCommit>:<path>`) and confirm that it declares your symbol, that the result's `target.filePath` is exactly that path, and that `target.id` names that declaration (for a method, the one in your class; for a file, `File:` and the path). If the id could name more than one declaration, you can't confirm it. Once confirmed, you can pass the id as `target_uid` (the CLI's `--uid`). When a result is ambiguous, pass the `uid` of the candidate that meets the same test. A symbol your branch adds isn't in the index, so any result for it is about another symbol. A symbol added on `origin/main` since the index commit isn't there either, and a refresh helps with that one only.
- **Source review.** The check passes only when you have done this for every symbol and file you changed, whatever `impact` says about it. A resolved result can leave out callers and show no sign of it. GitNexus 1.6.12 resolves an `axiom_corpus` import only from a file under `src/`, so in this index no file in `tests/` or `scripts/` has a call edge to a function or class there, `includeTests` or not; a refresh doesn't change that. At index commit `21f62fd4`, `impact` on `iter_ecfr_title_provisions` reported LOW, `epistemic: "exact"` and two callers. It left out `_extract_one_title`, which passes the function to `partial`, and the three scripts and ten test files that import it and call it. At the repository root, search three times: `git grep --cached -I -n -w -F <name>` for the staged snapshot, `git grep -I -n -w -F <name>` for the tracked files in your working tree, and `git grep --untracked -I -n -w -F <name>` for your new files. For a file, search for its base name without the extension and, when importers can use another name for it (an `index`, `lib` or `__init__` file), for that module or package name too. For a moved or renamed file or symbol, search for both names, old and new: an unchanged importer can name the new one already, such as a guarded `from . import optional_adapter` that starts to succeed when a file moves to `optional_adapter.py`. Read each hit, including one that passes, assigns or registers the name as a value, and follow any alias or re-export, before you commit.
- **Unresolved symbols.** Report a result as unresolved when you can't confirm its identity, when the output is cut short, or when it has an `error` (not found included), `partial: true`, `pagination.truncated: true`, `epistemic: "lower-bound"` or risk `UNKNOWN`. Treat the callers it lists as incomplete: a zero means unseen, not unaffected, and a LOW risk doesn't clear it.
  - **Retry once where that can help.** Correct `file_path`, pass the right candidate's `uid`, refresh for a symbol added on `origin/main`, or call again after `partial: true` or a failed call. For `pagination.truncated`, call again with `offset: 0` and a `limit` no smaller than the largest `byDepthCounts` value; every page after the first also reports `truncated`. `limit` stops at 10000, so a larger `byDepthCounts` value stays unresolved.
  - **For a lower bound,** read the result's `boundaries` and `causes`, and look in the source review for the callers they say may be missing.
- **Resources.** `gitnexus://repo/axiom-corpus/context` gives a codebase overview and the index's freshness; `gitnexus://repo/axiom-corpus/clusters` lists functional areas, `gitnexus://repo/axiom-corpus/processes` lists execution flows, and `gitnexus://repo/axiom-corpus/process/{name}` traces one flow step by step.
