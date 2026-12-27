# Corpus storage outside git

Git records which corpus bytes a commit contains. A shared, content-addressed
store holds the bytes. This document describes that split: the lock files git
keeps, the local cache and R2 store that hold the bytes, the `corpus` commands
that move bytes between them, and the checks that keep signed ingest manifests
and named releases verifiable.

## Why

At `origin/main` `dbb69efb` (2026-09-29) git tracked 60,153 files and
15.04 GB. `data/corpus` accounted for 55,276 files and 14.92 GB of that: PDFs
7.18 GB, JSONL 2.31 GB, JSON 2.24 GB, HTML 1.51 GB, XML 0.76 GB. Every
checkout, worktree and agent job paid for the whole corpus; one machine held
about 85 checked-out copies, roughly 650 GB. A job that only changes code needs
none of it.

## Layout

```text
.axiom/corpus-locks/<jurisdiction>/<document_class>/<version>.json   git: one lock file per scope
data/corpus/{sources,inventory,provisions,coverage}/...             worktree: fetched, git-ignored
~/.axiom/corpus-cache/objects/sha256/<xx>/<sha256>                 local cache, shared by checkouts
r2://axiom-corpus/objects/sha256/<xx>/<sha256>                     remote store
```

The four protected prefixes are the ones the ingest guard already protects.
Everything else under `data/corpus` (`anchors/`, `manifests/`, `migrations/`,
`snapshots/`, 0.7 MB) stays tracked in git.

Code keeps reading `data/corpus/...`. `.gitignore` already ignores `data/`
(every corpus file entered git through `git add -f`), so fetched files never
show up as changes.

### Lock files

One lock file per scope lists every protected file of that scope:

```json
{
  "schema_version": "axiom-corpus/corpus-lock/v1",
  "jurisdiction": "us-ca",
  "document_class": "statute",
  "version": "2026-09-01-rtc",
  "files": [
    {"path": "data/corpus/coverage/us-ca/statute/2026-09-01-rtc.json", "sha256": "…", "size": 812, "git_blob": "…"},
    {"path": "data/corpus/sources/us-ca/statute/2026-09-01-rtc/leginfo/17041.html", "sha256": "…", "size": 20314}
  ]
}
```

- `path` is the repository path that signed ingest manifests and release
  objects already use.
- `sha256` and `size` pin the bytes. `git_blob` appears on entries that moved
  out of git; it names the blob that held the same bytes, so git history can
  still serve them.
- A path belongs to the scope its segments name: `sources/<j>/<dc>/<v>/…`,
  `inventory/<j>/<dc>/<v>.json`, `provisions/<j>/<dc>/<v>.jsonl`,
  `coverage/<j>/<dc>/<v>.json`. At `dbb69efb` all 55,269 protected files map
  to exactly one of 1,903 scopes.
- The encoding is canonical: fixed key order, entries sorted by path, one
  entry per line, ASCII, final newline. Readers reject any other bytes, so two
  writers of one lock produce identical files.
- Hidden files under `.axiom/corpus-locks` (`.DS_Store`, editor swap files)
  are never locks and are ignored in every tree; any other file there that is
  not a lock is an error, and so are staged locks with unresolved merge
  conflicts. A worktree whose lock directory is spelled any other way on disk
  (`.AXIOM/Corpus-Locks`) is refused.
- Locked names must be portable (invariant 9): two paths that differ only in
  case or Unicode form, or a path that is also a directory of another, make
  the lock set invalid.

### Local cache

`$AXIOM_CORPUS_CACHE`, default `~/.axiom/corpus-cache`, holds each distinct
file once, read-only. A writer streams bytes into a temporary file inside the
cache, checks sha256 and size, and publishes the object with `link(2)`, which
succeeds only if the object is absent. On a filesystem without hardlinks it
renames with no-replace semantics instead (`renamex_np(RENAME_EXCL)` on macOS,
`renameat2(RENAME_NOREPLACE)` on Linux). Where neither exists (exFAT, some
network filesystems), it takes an exclusive publish lock in the staging
directory (named by a hash of the object's path), checks the object is still
absent, and renames. A lock older than 30 s, or one this process has waited
on for 30 s (a lock dated in the future by a skewed clock included), belongs
to a dead process and is broken. Two processes breaking the same stale lock at
once could both rename, and the second then replaces the first with identical
verified bytes; that is the one exception to write-once below. Every path gives a complete file its
final name in one step, so no reader ever sees partial bytes under an object's
name, and objects are write-once: no writer replaces an object another
process is cloning.

A reader hashes each cached object before cloning it into a checkout and deletes
one whose bytes do not match its name; the next fetch replaces it with verified
bytes. An object whose size differs from a lock entry's is deleted only if
its bytes are wrong: a good object stays even when one lock entry is wrong. A writer that
loses the race to publish checks the object that won, and replaces it if it is
corrupt. Files already in place are also verified against their lock SHA-256
before being served to loaders.

### Remote store

R2 bucket `axiom-corpus`, key `objects/sha256/<xx>/<sha256>`: the key
`content_addressed_r2_key` already produces and release publication already
writes. Fetch also reads a local git blob named by `git_blob` and, as a last
resort, the legacy path-keyed objects that `sync-r2` wrote. The cache accepts
bytes from any source only after they hash to the lock's sha256.

## Commands

All live under `axiom-corpus-ingest corpus`:

| Command | Effect |
| --- | --- |
| `corpus fetch [SCOPE…] [--all] [--release SELECTOR] [--path PATH] [--paths-from FILE] [--verify] [--force]` | Place locked files in `data/corpus` |
| `corpus status [SCOPE…] [--verify]` | Count present, missing, modified and unlocked files (hidden files included) |
| `corpus lock SCOPE… [--push] [--drop-missing]` | Hash scopes' files into their locks and cache the bytes; refuses hidden files such as `.DS_Store` |
| `corpus push [SCOPE…\|--all\|--changed-since REF] [--dry-run]` | Upload locked objects R2 lacks |
| `corpus verify [--ref REF] [--remote] [--changed-since REF] [--attest]` | Check lock files; with `--remote`, check R2 holds every object; with `--attest`, audit every entry (see Guard) |
| `corpus migrate [--ref REF] [--seed-cache]` | Move tracked protected files into lock files |

A `SCOPE` is `<jurisdiction>[/<document_class>[/<version>]]`.

### Fetch

For each selected lock entry, fetch:

1. skips a destination that already holds the locked size (with `--verify`,
   the locked sha256);
2. takes the object from the cache, or fills the cache from a local git blob,
   R2, or a legacy path key, in that order;
3. places the file as a copy-on-write clone of the cache object:
   `clonefile(2)` on APFS, `FICLONE` on Linux filesystems that support it, a
   plain copy otherwise.

`--no-cache` streams verified bytes straight into place. CI uses it: runners
have no copy-on-write clones, so a cache would double disk use.

`--no-git` excludes the local Git object source. Combine it with `--no-cache`
to stream verified R2 bytes into place. When a file needs materialization,
the fetch fails if R2 cannot supply bytes matching its lock, even if Git holds
a copy. Other fetches keep the source order described above.

Bytes on their way into a checkout wait in `data/corpus/.corpus-fetch-tmp/`,
on the same filesystem but outside every scope, so an interrupted fetch never
leaves a file that `corpus lock` or signing would pick up (`corpus lock`
refuses any leftover `.corpus-fetch-` file it finds in a scope). Publish locks
live there too. The one file a fetch may leave inside a scope is the hidden
copy it makes beside a target when the staging directory is on another
filesystem (`EXDEV`), if the process is killed between making that copy and
publishing it. The next fetch
deletes temporaries that came into existence more than a day ago, judged by
ctime: a clone keeps the cache object's old mtime.

Placed files are never symlinks and never share an inode with the cache:
release code rejects symlinked artifact paths, and a shared inode would let an
in-place edit corrupt the shared object. (A file placed with `link(2)` briefly
has a second name, its temporary one, which is removed at once.) A missing file is only ever created, never
replaced: if an extractor writes it while the bytes are on their way, that
file stays and fetch reports it as modified. Fetch never overwrites a file
whose bytes differ from the lock unless `--force`.

A scope's `sources/` directory is fetched all or nothing. Code enumerates a
scope's sources by listing that directory (release content, signing, the
repair scripts), so half a directory would read as a smaller scope. Selecting
or resolving any source file brings the whole directory, even when that file
is already present, so a directory left partial by a killed process is
completed by the next fetch that touches it. A process checks each scope's
directory once.

When one of a directory's files fails, fetch removes the files it placed there
during the same call (`rolled_back`). It removes only a file that is still as
placed (same inode, size and modification time) and still holds the locked
bytes; the content check catches a same-size rewrite within one coarse
timestamp tick. A file that an extractor or another fetch has rewritten
stays, and fetch reports it as modified. A retry asks for the rolled-back files
along with the failed one. `FetchReport.ok` reads false while `rolled_back`
holds a file, and `corpus fetch` exits nonzero for those reported rollback
leftovers. Its text summary counts all of them and lists at most 20 rolled-back
paths. An interrupt is handled without asynchronous
exceptions: on the main thread Ctrl-C only stores a flag (no lock, so a burst
of signals cannot deadlock the handler), each worker logs its own outcome and
the file it placed, and on an interrupt (or a progress callback that raises)
fetch cancels queued work, lets in-flight files finish, and rolls back every
`sources/` directory it left incomplete before raising `KeyboardInterrupt`. A
second Ctrl-C during that cleanup (`uv run` forwards every Ctrl-C twice)
changes nothing, and a Ctrl-C that lands after the last file is still raised
once cleanup is done. A rewrite in the instant between
that check and the removal is the one case not covered. A caller whose fetch succeeded checks afterward that its files
are still there, because another process's rollback may have removed some. It
fetches missing files again once, and then fails.

### Transient R2 errors

R2 has answered corpus reads with `ServiceUnavailable: Reduce your rate of
simultaneous reads on the same object` (`GetObject`), `429 Too Many Requests`
(`HeadObject`), and `500` errors, and connections drop. Reads through
`R2ObjectStore` (`GetObject` for fetch and resolve, `HeadObject` for
`verify --remote` and `push`) retry these under a `RetryPolicy`:

- transient means HTTP `429`, `500`, `502`, `503` or `504`; the error codes
  `SlowDown`, `ServiceUnavailable`, `Throttling`, `ThrottlingException`,
  `TooManyRequests`, `TooManyRequestsException`, `RequestLimitExceeded`,
  `RequestThrottled`, `RequestTimeout`, `RequestTimeoutException`,
  `InternalError`, `InternalServerError`, `BadGateway` and `GatewayTimeout`;
  timeouts; and dropped or reset connections. Any other answer (`501`, for
  instance) is not transient. A missing object
  (`404`, or a `NoSuchKey` whatever its status), a refused request (`400`,
  `403`, `416`), a TLS failure, and bytes that do not hash to the lock are
  never retried: they fail at once, as before;
- up to 8 HTTP requests for each key a read tries, the first included: a
  `GetObject` read tries the content key, then (if R2 has no object there) the
  legacy path key, each with its own budget, and each lock entry is read on
  its own, so entries that share bytes each spend one. These are the only
  retries inside a read: `R2ObjectStore.from_environment` gives reads a client
  with botocore's own retries off (`make_r2_client(..., sdk_retries=False)`).
  Above the store, `corpus fetch` and the resolver call `materialize_resilient`,
  which re-asks entries that still failed, and the files their rollback removed,
  up to three more times (1, 4 and 10 s later, at a quarter of the concurrency),
  so an entry that keeps failing is read in at most 4 passes before the fetch
  fails. Both callers stop after the first pass when a failure reads
  `[Errno 28]`, since a second pass would download the scope and fill the disk
  again. After
  failure `n` the read waits a random time between half and all of
  `min(30 s, 2^(n-1) s)`, or the `Retry-After` R2 sent (at most 30 s) plus up
  to a second, so parallel readers spread out instead of retrying in step;
- a connection that breaks mid-body is resumed with a ranged `GetObject` from
  the first byte not yet read, under the same 8-request budget. The reader
  still hashes every byte it receives, so a wrong resumed tail is refused like
  any other wrong bytes; a response that does not start at the requested byte
  fails the read;
- at most one `GetObject` of a given key, from the request to the end of its
  body, runs at a time through one store, and each command uses one store for
  all its workers. `HeadObject` probes are not gated: `verify --remote` and
  `push` probe each distinct object once. Successor scopes repeat many of
  their predecessors' files (on 2026-10-23, 68,126 lock entries named 55,447
  distinct objects), so one fetch meets the same key several times;
- `corpus fetch`, `corpus verify --remote` and `corpus push` read entries in
  a random order. In sorted order every CI job, and every pull request's run,
  would ask for the same object at the same moment.

A read that exhausts its budget fails with `R2UnavailableError`, whose message
names the last R2 error and the number of attempts; the fetch then fails as
before. `push` uploads and their readbacks (`R2ObjectStore.put`) use a second
client that keeps botocore's standard retries and are not covered by this
policy. The `CI` workflow also cancels a pull request's superseded run when a
new push arrives.

### Resolver

Code that reads `data/corpus` paths gets the same guarantee without a
separate command (`axiom_corpus.corpus.resolver`):

- `load_provisions` and `load_source_inventory` fetch a locked file that is
  absent. Before, `load_provisions` returned an empty tuple for a missing
  file, which would have read an unfetched scope as empty. With fetching off
  (`AXIOM_CORPUS_NO_FETCH=1`) a locked, absent file raises instead.
- The CLI fetches the inputs a command names before it runs: paths under the
  protected prefixes and release selectors, plus the
  `--jurisdiction/--document-class/--version` scope for read-only commands
  such as `coverage`. Signing, guarding and `sync-r2` see the worktree exactly
  as it is.
- Commands and scripts that list whole artifact directories (`analytics`,
  `artifact-report`, `snapshot-provision-counts`,
  `scripts/validate_citation_paths.py`) refuse a partly fetched tree and name
  the fetch command. `validate_citation_paths.py` checks the tree against the
  locks of every checkout it reaches: the directory it is given, as spelled
  and after each symlink on the way is followed in turn, and every symlinked
  directory below it, since its scan follows links (it never enters a hidden
  directory, so none of those counts). So a provisions directory in another
  checkout, named there, linked to it directly or through a third checkout,
  or linked in below, is checked against each of their locks. A link below it
  that leads nowhere (not hidden) is refused first, since neither the scan nor
  the lock check can follow it. The hint names a `corpus fetch --path` command
  per checkout and path prefix, with the path relative to that checkout and
  `--repo` when it is not the working directory.
  `analytics` requires only the versions its `--version`
  glob and `<version>-*` parts match, limited to its `--jurisdiction` and
  `--document-class` filters, in every lock that applies to its class
  directories (`locked_entries_under`). `scripts/audit_us_release_publishability.py
  --repair-derived` fetches a scope's locked artifacts before deciding what
  to regenerate, so it never writes a stand-in for an unfetched one. The
  manifest builders' collision checks and
  `scripts/recover_ingest_batch.py` fetch the provisions they list, and the
  scripts that compose, consolidate, re-version or repair scopes fetch their
  input scopes before listing them (a script that rewrites its own scope
  fetches it first, never after its writes).
- `build_release_content` and `scripts/publish_corpus.py` fetch the selected
  scopes before hashing.
- Eighteen one-off reproductions that read retained corpus files (17 in
  `scripts/repro/` plus `scripts/repro_us_cfr_416_deeming_slice.py`) call
  `ensure_corpus_inputs()` first in `main()`, which fetches the locked files
  the script reads: its retained sources and any other scope it compares
  against. `scripts/repro/us_hts_rev15_chapter50_edition.py`, added later,
  does the same. An input-root override outside the checkout skips fetching
  the overridden source files, but the CalFresh and full-schedule scripts
  still fetch the repository comparison inputs they read from the checkout.
- The other tracked scripts that read protected files directly fetch the
  locked files they read before reading them, and before writing into a
  scope they also read
  ([axiom-corpus#993](https://github.com/TheAxiomFoundation/axiom-corpus/pull/993)
  audited `scripts/` at 2026-11-13 and again at 2026-12-07).
  - Where the files a script reads are known once its arguments are parsed,
    a fetch call in `main()` (often an `ensure_corpus_inputs()` helper)
    fetches them.
  - Where they depend on the data (a work order, a queue, the tasks a snapshot
    selects, the scope a batch merges into), the fetch sits next to the read.
    `recover_ingest_batch.py` also fetches every provisions file and source
    before its first write, because its final reconciliation reads them all,
    so a fetch that fails stops the run before it rewrites any scope or
    tracked ingest manifest.
  - A script that calls `release_quality.validate_release` directly fetches
    the release's scopes first, because validation reads with `exists()` and
    would report an unfetched scope as missing.
  - Scripts that only write corpus files, or read through the fetching loaders
    above, are unchanged. So are scripts that read only tracked manifests,
    caches outside `data/corpus`, R2 by key or the network.
  - An input flag is fetched when the script reads the file it names and
    some locked file would pass the flag's own checks (a pinned digest, a
    file name, a format). Checks that need no bytes, such as whether the
    chosen key takes the flag at all, run before the fetch, so a value they
    refuse fetches nothing. A flag that no locked file could pass, such as a
    cache directory, a work order or a release object outside `data/corpus`,
    fetches nothing. A flag's value is fetched as one file
    (`fetch_locked_file`), so a directory value fetches nothing below it; a
    file in a scope's sources brings that scope's whole sources directory.
  - A new script that reads protected files follows the same pattern.
- Three kinds of script are exceptions:
  - `check_ccdf_plan_held.py` fetches nothing. It answers from the locks and
    ingest manifests, scans only the provisions already fetched, and lists
    each locked `policy` scope it did not scan, whatever its version name
    says. With `--exit-code` it exits 1 when the plan text is held, and
    otherwise 3, not 0, while any such scope is left.
  - `resolve_recovery_sibling_citations.py`, and
    `repro/resolve_us_co_8_ccr_1403_1.py`, which shares its check, run in
    axiom-encode's environment, which cannot import the resolver. They stop
    and print a `corpus fetch --paths-from` command for the provisions they
    lack.
  - Reproductions and successor builders regenerate a successor at its own
    locked paths. They fetch their inputs, not the successor they write,
    and their check that a successor already exists looks only at the files
    present. So a locked successor that is not fetched is rebuilt.
    `hollow_root_successors.py build --resume` counts it as absent, and one
    with some of its four artifacts not fetched as partial, which it removes
    and rebuilds (below `--min-free-gb`, removes and defers). One with all
    four present and its sources directory partly fetched counts as
    complete: the run tops those sources up from the lock and keeps the
    successor once they match the retained bytes. A later
    `corpus fetch --verify` or `corpus status --verify` reports any rebuilt
    file whose bytes differ from the lock as modified; without `--verify`,
    only a file whose size differs is reported (see Fetch above).
    `hollow_root_successors.py build` fetches before any worker starts,
    through `--base` as given rather than resolved. Below `--min-free-gb`
    when the run starts, it fetches only for a successor `--resume` keeps,
    and every other worker whose successor it can classify defers its scope
    unread, even if removing a partial successor frees enough disk. It
    fetches nothing for a successor `--resume` cannot classify (coverage that
    parses as JSON but not as an object, or cannot be read), whose worker
    reports that as the scope's error. When `--base` and `--source-base` name
    one directory spelled two ways, the composite builder's original scope is
    fetched under both spellings, since each carries its own checkout's locks.
    A fetch of a flag's file would place that file, or for a source file its
    scope's whole sources directory, so the eCFR part 273 text and paragraph
    successor builders
    (`ecfr_273_section_text_successors.py`, `ecfr_paragraph_successors.py`)
    refuse a flag value that names an output of the successor they write (its
    provisions, inventory, coverage or a file in its sources): as `--base`
    spells it, through a link or another mount of its directory (compared by
    identity), or in another case where the filesystem stores the two
    spellings in one place. They ask where the value lies, not which lock
    names it: the same successor's file in another checkout is no output of
    the run, and a fetch places it there, unless that checkout's corpus is
    this one's through a link. They make that check and the
    others on their arguments (an existing successor, a flag the key does not
    take or requires, a bad policy value) before fetching the predecessor or
    the flag's file; their checks of the
    predecessor's lock come after.
    `ecfr_section_text_successors.py`, which takes no input flag, likewise
    refuses an existing successor before it fetches the predecessor.
- `ensure_corpus_paths`, `ensure_corpus_scopes`, `resolve_corpus_path` and
  `require_materialized` are the building blocks. Each checks each path in
  the checkout that names it (below), whatever the working directory, and
  under every other lock that applies to it (invariant 11). A `repo` they
  are given is where a bare `data/corpus/...` path lies, and is asked first;
  a path it does not name, such as one through a link to another checkout,
  goes to the checkout that does instead of being skipped.
  `ensure_corpus_scopes` takes each scope's sources directory and its three
  single files in that checkout as such paths, and so does the CLI's input
  fetch. A checkout without locks of its own still reads the locks its links
  lead to. The CLI works in the checkout where `--base` stands: through a
  link, the checkout of the first protected place it stands at, otherwise
  the checkout that names it. So a worktree whose `data/corpus` links to
  another checkout's (or to its top level) keeps its own lock. When a
  helper makes a scope's sources directory whole, it plans that directory,
  spelled through the selection, as a selection of its own, so a link inside
  it sends its files to the checkout it leads to and every lock that applies
  there counts. A `repo` never names the corpus paths (`data/...`) of a
  checkout nested in its corpus tree, in any spelling of it: the nested
  checkout does, as invariant 10 says. Every applicable enclosing protected-path
  lock remains a witness, even without a symlink. If an enclosing lock names an
  absent file that the nested checkout's lock lacks, exact and broad selections
  both refuse it and name the remedy; the outer checkout's bytes are never
  fetched into the nested checkout. The nested checkout's other files
  (its `src/`, a licence) stay the outer checkout's, whose sources they are.
  Two conventions stay as they were. `fetch_locked_file`
  (behind the `io` readers) takes a relative path from the working
  directory, as the reader opens it. `resolve_corpus_path` without `repo`
  returns a present file outside any protected corpus tree or lock root,
  spelled through no link and not a source, as given, with no lock consulted.

A checkout is a git top level that holds `src/axiom_corpus` or the lock
directory, so a sparse checkout of the data and locks alone is guarded too.

With no lock files every one of these does nothing, so the same code runs
before and after the switch. Once one of them consults the locks, lock files
that fail to parse make it raise: an invalid lock must not read as "no
locks". Reading a present file under a protected corpus path in a locked
checkout verifies its bytes against every applicable lock SHA-256 before
returning; paths outside any protected corpus tree or lock root still return
immediately with no git call. `corpus`
commands, the test session and CI read every lock first. Paths resolve
through every spelling of a checkout (a symlink to it, `/tmp` for
`/private/tmp`, a case variant on APFS, the `/System/Volumes/Data` firmlink),
and a command's `--base` may be relative or absolute and given from any
directory. A bare `data/corpus/...` path is repository-relative and taken as
written, unless it has a `..` component: then it resolves through the checkout
like an absolute path, symlinks included.
A symlink at or above a protected path of a checkout stands where locked
files belong. Here `data`, `data/corpus` and the artifact-class directories
(`data/corpus/provisions` and the like) count as protected paths, since a
path naming one selects the locked files below it. That is for naming
paths: the CLI still takes only paths under the four protected prefixes as
inputs, so `--base data/corpus` names no input by itself. A path that reaches
the protected path it spells, through any links, names that path; it may
spell it in another spelling its filesystem stores in the same place
(`data/corpus/PROVISIONS` on APFS, below).
So a worktree whose `data/corpus/provisions` links to another checkout's
`data/corpus/provisions` reads that checkout's files, that checkout's lock
decides what is fetched there, and fetch writes into it. The worktree's lock
still applies (invariant 11): a file only it names is never fetched there,
so while it is absent the helpers refuse it, naming both checkouts and the
link, rather than read it as empty. A path above the link, such as the
worktree's `data/corpus`, also reads the other checkout's lock for the part
below the link, so every path over the same files gives the same answer.
Worktrees that share another checkout's corpus directories can hold lock
entries that the shared checkout's lock lacks. Any other path through such a
link names the last protected path it stands at on its way, following links
inside a link's target as the operating system does, and that path's lock
applies. That covers a symlinked
file there, which always names its own path whatever it points to, and a
directory link there that leads to another corpus path, outside every
checkout, to nothing (a removed checkout it once shared), or to an
unprotected directory. A symlinked file at no protected path, such as a
`latest.jsonl` pointer, is followed like any other link, so it reads, and is
refused, as the path it names. When a lock names the path, the `io` readers
(`load_provisions`, `load_source_inventory`), `resolve_corpus_path`,
`require_materialized`, `ensure_corpus_paths` and fetch refuse a symlinked
file, a dangling one included, and any absent file beneath a directory link,
and name the link. They no longer read an unfetched scope as empty or take a
cache object or another corpus file for a locked file, and fetch never writes
through either kind of link. A regular file beneath a directory link counts
as in place, as it does anywhere else in the checkout. The operating system resolves a `..`
below a link from the link's target, so such a path names its own place only
where it reaches the same entry. Any other live symlink, such as one outside
a checkout or outside the protected paths, is read as before without
consulting the locks. A dangling one is fetched like the file it names, from
the checkout its target lies in.

Within a checkout, a lock names each file by one spelling, but a
case-insensitive filesystem stores other spellings of a path in the same
place: on APFS `DATA/corpus/provisions/x.jsonl` is
`data/corpus/provisions/x.jsonl`. `LockSet.locked_spelling` maps such a
spelling onto the locked path or locked directory, whether or not the file
has been fetched, and the resolver looks locks up through it. Each part and
view of a selection takes its name from it, so the sharing and nested
layouts of invariant 11 keep every lock that applies under any spelling (a
source read spelled `.../NZ/...` still checks its whole scope directory, and
a sharing link spelled `PROVISIONS`, live or dangling, still sends its files
to the checkout it leads to), and so do `CorpusResolver.resolve` and `entries_for_paths`,
`LockSet.missing_under`, `corpus fetch --path` and `corpus status` (a file
stored under another spelling of a locked path is not counted as unlocked).
The CLI takes a path under the protected prefixes in any spelling as an
input, and a `--base` that is another spelling of `data/corpus` as the
corpus base. The partial-test audit hook still matches spellings exactly.
A candidate is a
locked name with the same `fold_path` or the same Unicode canonical caseless
form, and `stored_together` decides, one component at a time from the
checkout. Where an entry exists under the locked name, the other spelling
must reach the same place: the same directory, through any link to it; for
a dangling link, the same place it leads to; otherwise the same file itself
(a symlinked file is never its target, and two hard links are two names, as
they are when the directory cannot be listed to tell). Where neither exists
yet, they share a place when the filesystem the names would land on finds
one of its own names in the other ASCII case, and the names are canonical
caseless matches, which is how case-insensitive APFS compares names in every
case the tests try. That filesystem is asked in the deepest existing
directory, through any links (a link to another volume is asked there), or
the nearest directory above it on the same filesystem. Nothing is written to
find out. A name with other hard links, or a directory that changes while a
name is being asked about (an entry added, removed or renamed, even when
renamed back), leaves the question to the next name; where no name on that
filesystem can tell (an empty mount point), the two count as one place,
which only makes the checks stricter. On a case-sensitive filesystem the
other spelling is another path that no lock names, and it reads as before,
unless a link under that name leads to the same directory. Two limits apply
only before the file exists. Case-sensitive APFS still stores canonically
equivalent names (a decomposed `é`, the Kelvin sign for `K`) in one place;
until the locked file is there, such a spelling is taken for another path. A
filesystem that compares names differently from APFS (HFS+ ignores some
format characters, per `fold_path`) may be misjudged; if a spelling is
fetched as a locked file and still does not reach it, `resolve_corpus_path`
refuses it rather than return a path that does not exist, and
`fetch_locked_file` returns False.

## Ingest

1. An extractor writes the scope under `data/corpus` (git ignores it).
2. `sign-ingest-manifest --lock --push` signs the manifest from a clean
   tracked tree, as before, then writes the scope's lock, clones the files
   into the cache, and uploads objects R2 lacks.
3. One commit carries the signed manifest and the lock file.

`corpus lock` refuses to drop a locked file that is absent from the worktree,
because an unfetched file and a deleted one look the same on disk. Signing
with `--deleted-file` drops exactly the named files; `corpus lock
--drop-missing` confirms every absence. Either way the signed manifest must
mark each dropped file `deleted`. Signing never fetches, so a file deleted on
purpose stays deleted.

## Guard

`guard-ingested` keeps its checks for tracked files and adds lock rules. For
base `B` and head `H`, lock files and base blobs are compared at the merge
base of `B` and `H`, the same commit the changed-path diff uses; in worktree
mode, lock files not yet staged are checked too:

- **Well-formed locks.** Every lock at `H` parses, is canonical, sits at the
  path its scope names, and lists only protected paths of that scope, each
  once. A lock that fails to parse fails the guard.
- **One representation.** Once `H` has lock files, no protected path may be
  tracked in git at `H` in any spelling a case- and normalization-insensitive
  filesystem merges: `DATA/corpus/…`, `data/corpus/Provisions/…` and
  `data/corpuſ/…` (long s) all land on the locked path on APFS, and HFS+
  also ignores format characters such as a zero-width non-joiner. The guard
  drops format characters, applies full Unicode case mapping, case folding
  and NFKC to every tracked path (git pathspecs match case-sensitively), and
  also counts a tracked file or symlink standing in for a protected directory
  (`data/corpus/provisions`). That covers every merged spelling we know of; a
  filesystem with another folding rule could add more. It names
  each such path the diff adds or changes, and reports any already tracked
  at `H` in one message.
- **One lock directory.** A tracked file under another spelling of
  `.axiom/corpus-locks` (`.AXIOM/corpus-locks/…`) fails the guard and the
  audit: git and the guard see a different path, but a case-insensitive
  worktree reads it as the lock directory. The worktree loader refuses a lock
  directory spelled any other way on disk. Anything under the lock directory
  that is not a regular file (a submodule, a symlink), and a `.axiom` that is
  not a plain directory, is a lock error at every ref, in the index and in
  the worktree: a submodule's locks would otherwise appear only after
  `git submodule update`, unread by any guard. Hidden names (`.DS_Store`,
  Emacs `.#` lock links) are skipped before that check.
- **Moved files.** A protected path tracked at `B` and untracked at `H`
  passes when a lock at `H` carries the base blob's sha256 and size (and, when
  the entry names one, its blob id); otherwise a signed manifest must mark it
  `deleted`.
- **New or changed entries.** Every other lock entry whose sha256 or size
  differs from `B` needs a valid signed ingest manifest (signature, clean-root
  provenance, ancestor commit) whose `applied_files` has the same path and
  sha256. The guard runs the existing content checks on those bytes, read from
  the worktree, cache, git or R2, and fails when it cannot read them.
- **Blob ids.** Whenever an entry's content or `git_blob` changes, the
  `git_blob` must name a local blob holding exactly the locked bytes.
- **Removed entries.** A path dropped from every lock needs a signed manifest
  marking it `deleted`.

CI installs the guard from the pull request's base commit, so the guard that
checks the switch is the one this change adds. The guard only sees changes, so
`corpus verify --attest` checks every lock entry at a commit. Each entry
needs one of these:

- a valid signed manifest attesting its path and sha256;
- a `git_blob` holding its bytes, which some commit on the audited commit's
  first-parent history held at that path.

The repository merges pull requests only with merge commits, so the
first-parent chain is the sequence of states `main` itself held. Bytes that a
pull request committed and removed again before merging never qualify. The
audit trusts `main`'s history as it stands: branch protection forbids force
pushes, but it does not bind admins (`enforce_admins` is off), so an admin's
direct push or rebase merge would enter that history unchecked.

Without `--ref`, `--attest` audits `HEAD` and fails if the worktree's lock
files differ from it. CI runs the audit whenever lock files exist. On pull
requests it uses the verifier installed from the base commit, as the guard
does, so a pull request cannot change the verifier's code; the one exception
is the pull request that adds the audit, whose base has none. The workflow
file itself runs as the pull request has it, so a pull request that edits
`.github/workflows/ci.yml` could skip either step: review of workflow changes
(and the admins who can merge past checks) remain the trust root. Push
and scheduled runs audit a branch commit with that commit's own code. The
guard's lock rules run when a change touches lock files or protected paths;
the audit covers every entry on every run. At `dbb69efb` signed ingest
manifests attest 55,239 of the 55,269 protected files by exact path and
sha256, and none contradicts a tracked file; the other 30 predate the manifest
regime and enter the locks as moved files.

## Releases

`build_release_content` still hashes every selected artifact from
`data/corpus` and records its content-addressed R2 key.
`_require_tracked_release_inputs` accepts an artifact that git tracks or that
a lock committed at `HEAD` pins with the same sha256 and size, and requires a
locked scope's artifacts to equal its lock entries exactly. A release object's
git commit therefore still identifies exact bytes, and a partly fetched scope
cannot be signed.

## Tests and CI

The tests read real corpus data, often every scope of a release selector
(about 11 GB of the 15 GB), so the suite runs on a fully fetched checkout.
Once lock files exist, `tests/conftest.py` stops the session if any locked
file is absent or any lock file is invalid. `AXIOM_CORPUS_PARTIAL_TESTS=1`
runs on a partial tree instead (the PostgreSQL job, which reads no corpus
files, uses it), and an audit hook then fails the session if a test opens a
locked file that is absent. The hook sees only `open` in the test process: a
test that checks `exists()`, lists a directory, or reads in a subprocess is
not caught, which is why real runs use the full tree.

CI jobs fetch before they read, and skip the fetch when no lock files exist:

- `test`: `corpus verify --remote --changed-since <base>` (every entry on
  pushes and the daily run), then `corpus fetch --all --no-git --no-cache`.
  A blobless checkout retains full commit and tree history. An explicit
  prefetch supplies endpoint metadata, historical release-policy metadata,
  changed protected files, and the Git blobs the guard and audit require.
  Prefetch may omit a migrated blob only when the canonical verifier validates
  a signed manifest attesting its path and SHA256; changed lock scopes retain
  all their Git blobs. Missing required Git objects fail before the original
  guard and whole-lock audit run. Payloads then stream from R2 with the usual
  SHA256 and size checks.
- `citation-path-grammar`: `corpus fetch --path data/corpus/provisions`.
- `validate-release`: fetches every selector's scopes, then validates with
  `AXIOM_CORPUS_NO_FETCH=1`, under which a missing locked file fails loudly.
- `test` also runs `corpus verify --attest --ref <commit>` over every lock
  entry, right after the guard and with the same base-installed verifier.
- The guard reads new lock entries' bytes for its content checks.

These steps read R2 with `R2_CORPUS_READ_ACCESS_KEY_ID` and
`R2_CORPUS_READ_SECRET_ACCESS_KEY`, a read-only token separate from the
read-write `R2_*` keys publication uses, because the steps run pull-request
code. Fork-head pull requests receive no secrets and fail, as they already
fail the ingest-key checks.

## Migration

Two pull requests:

1. **Tooling** (this change): lock format, cache, fetch, resolver, guard and
   release support, CI steps, documentation. With no lock files every new
   path is inert, so behavior on `main` does not change.
2. **Switch**: `corpus migrate` writes all lock files and removes the
   protected files from the index in one commit. No history rewrite: old
   commits keep their files, so every existing corpus pin keeps working.

Preconditions for the switch:

- R2 holds every locked object (`corpus push --all`, then
  `corpus verify --remote` passes);
- the read-only CI token exists;
- the one-off `scripts/repro/*` reproductions fetch their input scopes
  ([axiom-corpus#770](https://github.com/TheAxiomFoundation/axiom-corpus/pull/770));
- axiom-encode fetches after checking out a corpus ref (below).

The other scripts under `scripts/` were not a precondition. The switch merged
on 2026-09-30 ([axiom-corpus#774](https://github.com/TheAxiomFoundation/axiom-corpus/pull/774)),
and the 43 scripts that still read protected files without fetching them,
or without refusing a partly fetched tree, changed afterwards
([axiom-corpus#993](https://github.com/TheAxiomFoundation/axiom-corpus/pull/993)).
Of them, CI runs only `validate_citation_paths.py` as a step, after fetching
every provisions file, and neither `src/` nor any script a workflow runs
imports them. CI's test suite imports some of them, but it runs after
`corpus fetch --all`, so a missing fetch never showed there.

Open branches that add corpus files merge `main` after the switch and run
`corpus migrate`, which moves their added files into locks.

After the switch a worktree of `main` costs about 130 MB plus what it fetches,
and fetched files share blocks with the one cache.

### Dry run at `dbb69efb`

On a scratch branch:

- `corpus migrate` hashed 55,269 files (14.92 GB) into 1,903 lock files
  (20 MB) in 64 s.
- `guard-ingested` passed the migration commit in 33 s: every moved file
  matched its base blob, with no manifest needed.
- Four tampered variants each failed with the right message: a changed sha256,
  a dropped entry, an unattested new entry, and a file left tracked beside the
  locks.
- Fetched files matched their git blobs byte for byte and were APFS clones.
- With every locked file fetched, the full test suite passed: 4,850 passed and
  105 skipped. The 20 `tests/test_provision_anchors.py` CFR skips also skip on
  `main`, because their provisions file was renamed in July.

### R2 completeness before the switch

A read-only check at `dbb69efb` hashed all 55,276 `data/corpus` files from git
objects, and downloaded and hashed every R2 object it relied on:

| R2 holds the file byte for byte | Files | Bytes |
| --- | ---: | ---: |
| only under `objects/sha256/` | 52,051 | 11.64 GB |
| under `objects/sha256/` and its path key | 1,856 | 0.44 GB |
| only under its path key | 347 | 0.13 GB |
| nowhere | 1,022 | 2.71 GB |

The 1,022 missing files come from 232 scopes (184 ingested in August or
September 2026; 22 named by a tracked selector) plus the 7 non-protected files
that stay in git. Fetch reads `objects/sha256/` first because path keys are
mutable, so a complete remote also needs the 347 path-only files: 1,335
objects, 2.62 GB. On the migrated tree, `corpus verify --remote` reported
exactly those 1,362 files.

## Consumers outside this repository

- `axiom-encode` reads `data/corpus/provisions/...` from an `axiom-corpus`
  checkout at each encoding repo's pinned `axiom-corpus-ref`. Existing pins
  predate the switch and keep their files. Before any encoding repo re-pins
  past the switch, axiom-encode must place a pinned release's files in a
  lock-file checkout
  ([axiom-encode#1742](https://github.com/TheAxiomFoundation/axiom-encode/pull/1742)).
  The contract for any tool that writes into a checkout: a protected path
  holds either the bytes its lock pins or fresh extractor output, nothing
  else. A tool that needs other bytes (an older release) uses a worktree at
  that release's commit; writing them over a lock-file checkout would make
  `corpus status` and the resolver treat them as current and let a later
  `sign-ingest-manifest --lock` sign them. Temporary files go under
  `data/corpus/.corpus-fetch-tmp/`, never inside a scope.
  An encoder that runs offline needs the release object and the rows files in
  its copy before it starts. `scripts/sync_pinned_release.py` compares named
  copies with the release that a RuleSpec checkout pins and lists what each
  lacks. It writes only with `--write`, from the content cache and the trees
  named with `--from`. `--download` allows the release object's download, not
  that of rows files. A copy whose locks don't pin every scope of the release
  needs a worktree at the release's commit. `releases/` shows there as untracked.
- `axiom.org` counts `data/corpus/provisions/` paths in GitHub trees for a
  status page; since
  [axiom.org#278](https://github.com/TheAxiomFoundation/axiom.org/pull/278) it
  counts lock-file paths as well.

## Invariants

1. **Lock round trip.** `parse(serialize(lock)) == lock`, and
   `serialize(parse(bytes)) == bytes` for every canonical lock.
2. **Scope partition.** Every lock entry lies in its lock's scope; no path
   appears in two locks.
3. **Conservation at the switch.** The lock paths equal the protected paths
   tracked at the base, and each entry's sha256, size and `git_blob` equal
   that blob's.
4. **Fetch fidelity.** After a fetch, every placed file hashes to its lock
   sha256, and a missing file is created but never replaced by another
   fetch (save the stale-publish-lock race under Local cache, which replaces
   it with identical bytes). Complete files get their final names in one step (link, no-replace
   rename, or a rename under a publish lock), so no failed or interrupted
   fetch leaves partial bytes under a final name. On filesystems that need the
   publish lock, an extractor that writes the same file without that lock can
   be replaced in the instant between the absence check and the rename. A
   scope's `sources/` directory ends up whole, or the files this call placed
   are rolled back; a file someone else rewrote is kept.
5. **Cache integrity.** Every cache object is written once (save the
   stale-publish-lock race described under Local cache), and a process
   uses it only after checking its size and its hash. A corrupt object is
   deleted and replaced with verified bytes; a good one survives a wrong lock
   entry.
6. **Idempotence.** A second fetch changes nothing.
7. **No links.** Placed files are regular files, never symlinks, and never
   share an inode with the cache.
8. **Guard soundness.** A lock entry change passes only if a signed manifest
   attests it or it equals the base blob at the same path; the full audit
   accepts a `git_blob` only from `main`'s first-parent history.
9. **Portable names.** No two locked paths, and no locked path and a
   directory above another, name one place on a case- and
   normalization-insensitive filesystem, so a lock materializes the same tree
   on APFS, NTFS and Linux. At `dbb69efb` the 55,276 `data/corpus` paths have
   no such collision.
10. **Path naming.** For absolute and working-directory-relative paths,
    `CorpusResolver.relative` gives one answer for every spelling of a
    checkout, and at most one checkout names a path at a protected path (a
    checkout nested inside another's corpus tree aside: both name its files
    there, and the helpers use the nested one, as git does). Protected paths
    here include `data`, `data/corpus` and the artifact-class directories. A
    symlinked file at a protected path names itself. Any other path that
    reaches the protected path it spells, exactly or in another spelling its
    filesystem stores in the same place, names that path, through any
    links. Otherwise a path through a symlink at a protected path names
    the last protected path it stands at, links inside link targets
    included, unless that path has the name of the protected path it
    reaches. Any other path names the entry it reaches. A bare
    `data/corpus/...` path names itself as written; one with a `..`
    component resolves through the checkout like an absolute path. A symlink
    at a locked path never counts as fetched, and fetch never writes through
    one. Another spelling of a locked path names that locked file exactly
    when the filesystem stores the two in one place, fetched or not, save on
    case-sensitive APFS (under Resolver).
11. **Every lock that applies.** The helpers split each path they are given
    (`fetch_locked_file`, `require_materialized`, `ensure_corpus_paths`,
    `ensure_corpus_scopes`, `resolve_corpus_path`, CLI inputs) into parts: the
    path itself, and below a directory every directory link or dangling link
    at a protected place, the links below a linked directory's target
    included, and the `data` directory of every checkout nested in its tree,
    whose corpus that checkout names. A directory below two links is walked under each spelling. A
    link back to a directory already walked on the same spelled path, with
    the same names protected below it, is a cycle and is not followed (every
    link below it was found the first time); a locked file whose own name
    runs through such a link, or through a chain longer than the 40 links
    the operating system resolves, is placed by its own path and fetched by
    the checkout that path leads to, when that checkout's lock lists it. A selection
    with more than 4096 linked places is refused rather than checked in
    part. Each part's files belong to the checkout that names the paths
    below it (invariant 10): the one that names the part itself, save for a
    dangling link at a directory-only place (`data`, `data/corpus`, a class,
    jurisdiction or document-class directory, a sources version directory)
    to the same path in another checkout, whose directory that checkout has
    not made yet. That checkout's lock decides what is fetched there, and
    fetch writes only into it. The lock of every other protected place a part
    stands at or reaches also applies: the checkout holding a link on the
    way, and the place a link leads to. A file such a lock names must be in
    place once the parts' checkouts have placed theirs. With fetching off,
    the helpers refuse a path exactly when a lock that applies names a file
    that is not in place. With fetching on, they refuse before fetching
    anything when such a file is one no part's checkout's lock names.
    Otherwise they fetch each part's absent files into its checkout, then
    check every lock again.

`tests/test_corpus_storage.py` checks as Hypothesis properties the round trip
(1), the partition (2), byte fidelity (4), objects that hash to their names
and are read-only (5), idempotence (6), no links (7), portable names (9,
with a differential test against a brute-force reference) and path naming
(10, against a reference model of the layouts and the filesystem's identity
of the entry each spelling reaches, and for locked spellings, decided with
the file absent or partly in place, against the filesystem's identity once
it is placed) and every lock that applies (11, against
a reference model of the sharing layout: random locks in both checkouts,
files in place, link depth and selection, bare or absolute, with or without
`repo`; the property for 10 also checks, for its layouts, that with fetching
off the helpers refuse a path exactly when it is absent and the lock of a
place it stands at or reaches names it);
3 on real git trees. `tests/test_corpus_lock_guard.py`
checks 8, including tampered locks. The concurrency and failure clauses of 4
and 5 are pinned by regression tests instead: `tests/test_corpus_storage_review.py`
and `tests/test_corpus_lock_guard_review.py` hold one test per reproduced
review finding, each named after it, including create-only placement, whole
`sources/` directories and write-once publication under concurrency. They cover concurrent writes during
fetch and rollback, concurrent and cross-device publication, interrupted and
failing streams, corrupt and truncated cache objects, partial source
directories, planted and laundered locks, merged spellings of protected paths
and of the lock directory, stale bases, unstaged, malformed and conflicted
locks, and signing after a deletion. Each of the fixes we reverted one at a
time (22 in round 3, 19 in round 4, 10 in round 5, 9 in round 6, 7 in round 7) fails at least one of them. One known gap has no test: the partial-test audit hook's
blind spots, described under Tests and CI.

## Alternatives considered

- **Git LFS.** GitHub's LFS storage and bandwidth quotas would bill every CI
  checkout, and LFS writes a full copy into each worktree, so it would not fix
  the disk problem.
- **DVC or git-annex.** Both implement cache-plus-remote with pointer files.
  DVC keys objects by MD5, while signed ingest manifests and release objects
  key by sha256 and R2 already stores release artifacts under sha256 keys;
  either tool would add a second object layout and pointer format for the
  guard to reconcile.
- **Sparse checkout or partial clone alone.** Both keep code-only jobs small
  without new tooling, but every job that needs corpus bytes still writes its
  own full copy, ingest pull requests keep adding blobs to the pack, and
  nothing shares bytes across worktrees.
- **Symlinks or hardlinks into the cache.** Release and validation code
  reject symlinked artifact paths; hardlinks let an in-place write corrupt the
  shared object.
