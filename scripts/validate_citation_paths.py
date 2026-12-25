#!/usr/bin/env python3
"""Validate every corpus citation_path against schema/citation-path.v1.json.

This is the enforcement half of the citation-path grammar (Phase-A item A6 of
`axiom-rebuild-plan-2026-07-02.md`). It reads the machine-readable grammar,
scans every record in ``data/corpus/provisions/**/*.jsonl``, and checks:

1. Every ``citation_path`` matches the grammar pattern.
2. Segment 0 equals the record's ``jurisdiction`` field (when both present).
3. Segment 1 equals the record's ``document_class`` field (and is in the enum).
4. Unique irregular citation-path counts do not exceed their ratcheted baselines
   (``known_irregulars_ratchet``): a *regression* (someone added more
   ``block-N`` / ``page-N`` / truncated / space / en-dash / uppercase /
   collection-root segments than existed at r0) fails. Counts dropping is fine.
5. The identity-drift set (paths whose stored ``id`` derives from neither the
   path-only nor the versioned uuid5 identity) does not grow beyond its
   baseline list in ``identity_drift_ratchet``.
6. Edition and version slugs below a document use sibling paths (§4.0).

Exit code 0 = clean; 1 = one or more checks failed; 2 = refused before the
scan (locked provision files not fetched, or a visible link below the tree
that leads nowhere). No network, no Supabase; pure local file scan. Additive
tooling — binds to nothing.

Usage::

    python scripts/validate_citation_paths.py
    python scripts/validate_citation_paths.py --provisions data/corpus/provisions --json
    python scripts/validate_citation_paths.py --update-baselines   # rewrite ratchets to live counts

``--update-baselines`` is the deliberate, reviewed way to move a ratchet: it
rewrites the baselines/identity-drift list in the schema to the current live
values and prints a diff summary. Run it only when the change is intended.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shlex
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

REPO_ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = REPO_ROOT / "schema" / "citation-path.v1.json"
DEFAULT_PROVISIONS = REPO_ROOT / "data" / "corpus" / "provisions"

# Irregular-family membership predicates, keyed to known_irregulars_ratchet.
IRREGULAR_PREDICATES: dict[str, Callable[[str], bool]] = {
    "block_n": lambda p: bool(re.search(r"/block-\d+", p)),
    "page_n": lambda p: bool(re.search(r"/page-\d+", p)),
    "space_segments": lambda p: " " in p,
    "endash_segments": lambda p: "–" in p,
    "uppercase_segments": lambda p: any(c.isupper() for c in p),
    "truncated_segments": lambda p: any(bool(re.search(r"[ \-–]$", s)) for s in p.split("/")),
    "collection_roots": lambda p: len(p.split("/")) == 2,
}


def path_only_id(citation_path: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"axiom:{citation_path}"))


def versioned_id(version: str | None, citation_path: str) -> str | None:
    if version is None:
        return None
    normalized = str(version).strip()
    if not normalized:
        return None
    identity = json.dumps(["axiom", normalized, citation_path], separators=(",", ":"))
    return str(uuid5(NAMESPACE_URL, identity))


# The only record fields any check reads. Rows carry full provision bodies, so
# holding whole rows made memory scale with the corpus text: the 577,545 rows
# in 2.28 GB of JSONL (2026-09-23) peaked at 6.1 GB RSS, against 0.16 GB when
# the scan streams these fields.
CHECKED_FIELDS = ("citation_path", "jurisdiction", "document_class", "id", "version")


def iter_records(provisions_dir: Path) -> Iterator[dict[str, Any]]:
    """Yield the checked fields of every record that has a citation_path.

    Records stream in file and line order, one at a time, so a scan holds one
    parsed row plus the per-path results rather than the whole corpus. An
    unparseable line yields ``{"_error": "<file>:<line> invalid JSON"}``.
    """
    pattern = str(provisions_dir / "**" / "*.jsonl")
    for filename in sorted(glob.glob(pattern, recursive=True)):
        with open(filename, encoding="utf-8") as handle:
            for lineno, line in enumerate(handle, 1):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    yield {"_error": f"{filename}:{lineno} invalid JSON"}
                    continue
                if "citation_path" not in obj:
                    continue
                yield {field: obj[field] for field in CHECKED_FIELDS if field in obj}


def validate(provisions_dir: Path, schema: dict[str, Any]) -> dict[str, Any]:
    """Run all checks in one streaming pass, returning a structured result dict."""
    pattern = re.compile(schema["$defs"]["citation_path"]["pattern"])
    doc_classes = set(schema["$defs"]["document_class"]["enum"])

    variants = schema["child_variants"]
    exceptions = set(variants["exceptions"])
    legacy = {
        (version, path)
        for group in variants["legacy_statutes"]
        for version in group["versions"]
        for path in group["paths"]
    }
    child_variants: set[str] = set()

    record_count = 0
    unique_paths: set[str] = set()
    json_errors: list[str] = []
    pattern_failures: list[str] = []
    jurisdiction_mismatches: list[str] = []
    docclass_mismatches: list[str] = []
    unknown_docclass: list[str] = []
    # Identity drift: stored id derives from neither path-only nor versioned id.
    drift_live_set: set[str] = set()

    for rec in iter_records(provisions_dir):
        if "_error" in rec:
            json_errors.append(rec["_error"])
            continue
        p = rec["citation_path"]
        record_count += 1
        unique_paths.add(p)
        segs = p.split("/")
        if not pattern.match(p):
            pattern_failures.append(p)
        # The first hierarchy segment can itself name a collection (e.g.
        # us/statute/edition-1994). Check every child, even without a root row.
        for i in range(3, len(segs)):
            if segs[i].startswith(("edition-", "version-")):
                root = "/".join(segs[: i + 1])
                if root in exceptions or (rec.get("version"), root) in legacy:
                    continue
                sibling = "/".join(segs[:i]) + "--" + "/".join(segs[i:])
                child_variants.add(f"{p} -> {sibling}")
                break
        # jurisdiction / document_class consistency (only when field present)
        jur = rec.get("jurisdiction")
        if jur is not None and segs and segs[0] != jur:
            jurisdiction_mismatches.append(f"{p}  (field jurisdiction={jur!r})")
        dc = rec.get("document_class")
        if len(segs) > 1:
            if dc is not None and segs[1] != dc:
                docclass_mismatches.append(f"{p}  (field document_class={dc!r})")
            if segs[1] not in doc_classes:
                unknown_docclass.append(p)
        stored = rec.get("id")
        if (
            stored
            and path_only_id(p) != stored
            and versioned_id(rec.get("version"), p) != stored
        ):
            drift_live_set.add(p)

    # Immutable scope versions can repeat the same citation identity. Ratchet
    # citation-path shapes, not the number of versioned rows carrying them.
    baselines = schema["known_irregulars_ratchet"]["baselines"]
    live_counts = {
        name: sum(1 for path in unique_paths if predicate(path))
        for name, predicate in IRREGULAR_PREDICATES.items()
    }
    ratchet_regressions = {
        name: (live_counts[name], baselines[name])
        for name in baselines
        if live_counts.get(name, 0) > baselines[name]
    }

    drift_baseline = set(schema["identity_drift_ratchet"]["baseline_paths"])
    drift_new = sorted(drift_live_set - drift_baseline)  # regressions: NOT in baseline
    drift_resolved = sorted(drift_baseline - drift_live_set)  # baseline entries now clean

    ok = (
        not json_errors
        and not pattern_failures
        and not child_variants
        and not jurisdiction_mismatches
        and not docclass_mismatches
        and not unknown_docclass
        and not ratchet_regressions
        and not drift_new
    )

    return {
        "ok": ok,
        "provisions_dir": str(provisions_dir),
        "record_count": record_count,
        "unique_path_count": len(unique_paths),
        "json_errors": json_errors,
        "pattern_failures": sorted(set(pattern_failures)),
        "child_variants": sorted(child_variants),
        "jurisdiction_mismatches": sorted(set(jurisdiction_mismatches)),
        "docclass_mismatches": sorted(set(docclass_mismatches)),
        "unknown_docclass": sorted(set(unknown_docclass)),
        "irregular_live_counts": live_counts,
        "irregular_baselines": baselines,
        "ratchet_regressions": ratchet_regressions,
        "identity_drift_live": sorted(drift_live_set),
        "identity_drift_new": drift_new,
        "identity_drift_resolved": drift_resolved,
    }


def update_baselines(schema_path: Path, result: dict[str, Any]) -> None:
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    schema["known_irregulars_ratchet"]["baselines"] = {
        k: result["irregular_live_counts"][k]
        for k in schema["known_irregulars_ratchet"]["baselines"]
    }
    schema["identity_drift_ratchet"]["baseline_paths"] = result["identity_drift_live"]
    schema_path.write_text(
        json.dumps(schema, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


def print_report(result: dict[str, Any]) -> None:
    print(f"citation-path grammar validation  ({result['provisions_dir']})")
    print(f"  records scanned : {result['record_count']}")
    print(f"  unique paths    : {result['unique_path_count']}")
    print()
    print("  irregular families (live / baseline):")
    for name, live in result["irregular_live_counts"].items():
        base = result["irregular_baselines"].get(name, "-")
        flag = "  <-- REGRESSION" if name in result["ratchet_regressions"] else ""
        print(f"    {name:20s} {live:6d} / {base}{flag}")
    print()

    def section(label: str, items: list[Any], limit: int = 20) -> None:
        if not items:
            return
        print(f"  {label}: {len(items)}")
        for item in items[:limit]:
            print(f"    - {item}")
        if len(items) > limit:
            print(f"    ... and {len(items) - limit} more")

    section("INVALID JSON lines", result["json_errors"])
    section("PATTERN failures", result["pattern_failures"])
    section("Edition/version children (path -> sibling)", result["child_variants"])
    section("jurisdiction field mismatches", result["jurisdiction_mismatches"])
    section("document_class field mismatches", result["docclass_mismatches"])
    section("unknown document_class", result["unknown_docclass"])
    section("NEW identity drift (grows the ratchet)", result["identity_drift_new"])

    if result["identity_drift_resolved"]:
        print(f"  identity drift resolved since baseline: {len(result['identity_drift_resolved'])}")
        print("    (consider running --update-baselines to shrink the tracked set)")
    print()
    print("  RESULT:", "OK" if result["ok"] else "FAILED")


def _spellings(path: Path) -> list[Path]:
    """``path`` as spelled, then again after each symlink on the way is followed.

    Links are followed one at a time, so a chain through an intermediate
    checkout yields that checkout's spelling as well; the last spelling is the
    resolved path.
    """
    current = Path(os.path.abspath(path))
    spellings = [current]
    for _ in range(64):  # more hops than any real chain; a loop stops here
        for depth in range(1, len(current.parts) + 1):
            head = Path(*current.parts[:depth])
            if head.is_symlink():
                target = Path(os.path.abspath(head.parent / os.readlink(head)))
                current = target.joinpath(*current.parts[depth:])
                if current not in spellings:
                    spellings.append(current)
                break
        else:
            break
    resolved = Path(os.path.realpath(path))
    if resolved not in spellings:
        spellings.append(resolved)
    return spellings


def _checkouts_holding(path: Path) -> list[tuple[Path, str]]:
    """Each checkout that holds ``path``, with ``path``'s prefix in it.

    A checkout is the nearest parent with ``.axiom/corpus-locks``. Every
    spelling of the path counts (``_spellings``), so a directory linked into
    another checkout, directly or through a third one, is checked against
    each of their locks.
    """
    found: list[tuple[Path, str]] = []
    for candidate in _spellings(path):
        for root in candidate.parents:
            if (root / ".axiom" / "corpus-locks").is_dir():
                prefix = candidate.relative_to(root).as_posix().rstrip("/") + "/"
                key = (Path(os.path.realpath(root)), prefix)
                if key not in found:
                    found.append(key)
                break
    return found


def _linked_dirs(top: Path) -> list[Path]:
    """Each symlinked directory below ``top`` that the scan's recursive glob enters."""
    linked: list[Path] = []
    seen: set[str] = set()
    for dirpath, dirnames, _files in os.walk(top, followlinks=True):
        # The glob never enters a hidden directory, so no lock applies through one.
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        real = os.path.realpath(dirpath)
        if real in seen:
            dirnames[:] = []  # a second way into the same directory, or a loop
            continue
        seen.add(real)
        linked.extend(
            Path(dirpath) / name for name in dirnames if os.path.islink(os.path.join(dirpath, name))
        )
    return linked


def dangling_links(top: Path) -> list[Path]:
    """Each visible link below ``top`` that leads nowhere, in the scan's own walk.

    The glob reads nothing through such a link, and the lock check cannot
    follow it into the checkout it names, so whatever belongs there would go
    unscanned unseen. A hidden one is skipped, as the glob skips it.
    """
    found: list[Path] = []
    seen: set[str] = set()
    for dirpath, dirnames, filenames in os.walk(top, followlinks=True):
        dirnames[:] = [name for name in dirnames if not name.startswith(".")]
        real = os.path.realpath(dirpath)
        if real in seen:
            dirnames[:] = []
            continue
        seen.add(real)
        for name in filenames:
            path = os.path.join(dirpath, name)
            if not name.startswith(".") and os.path.islink(path) and not os.path.exists(path):
                found.append(Path(path))
    return found


def _shown(path: str | Path) -> str:
    """``path`` with any bytes that are not UTF-8 written as ``\\xNN`` escapes."""
    return os.fsencode(path).decode("utf-8", "backslashreplace")


def _locked_paths(root: Path, cache: dict[Path, list[str]]) -> list[str]:
    """Every path the lock files of checkout ``root`` name, read once per run."""
    if root not in cache:
        paths: list[str] = []
        for lock_file in sorted((root / ".axiom" / "corpus-locks").glob("*/*/*.json")):
            parts = lock_file.relative_to(root / ".axiom").parts[1:]
            if any(part.startswith(".") for part in parts):
                continue  # hidden files (AppleDouble ._x.json, editor swaps) are never locks
            for entry in json.loads(lock_file.read_text(encoding="ascii")).get("files", []):
                paths.append(entry.get("path", ""))
        cache[root] = paths
    return cache[root]


def _unfetched_by_checkout(provisions_dir: Path) -> list[tuple[Path, str, list[str]]]:
    """Each checkout holding part of the scanned tree that lacks some of its locked files.

    Gives the checkout's root, the prefix there and the missing locked paths,
    relative to that root. The scan follows links, so besides ``provisions_dir``
    every symlinked directory below it is looked up too: a link into another
    checkout brings that checkout's files, so its locks apply.
    """
    found: dict[tuple[Path, str], list[str]] = {}
    reported: set[tuple[Path, str]] = set()
    cache: dict[Path, list[str]] = {}
    for view in [provisions_dir, *_linked_dirs(provisions_dir)]:
        for root, prefix in _checkouts_holding(view):
            for path in _locked_paths(root, cache):
                if not path.startswith(prefix) or (root, path) in reported:
                    continue
                if (view / path[len(prefix) :]).is_file():
                    continue
                reported.add((root, path))
                found.setdefault((root, prefix), []).append(path)
    return [(root, prefix, paths) for (root, prefix), paths in found.items()]


def unfetched_locked_provisions(provisions_dir: Path) -> list[str]:
    """Locked provision files (``.axiom/corpus-locks``) missing from ``provisions_dir``.

    Corpus bytes live outside git (docs/corpus-storage.md). This stays
    stdlib-only because CI runs the script without installing the package.
    The locks of every checkout that holds the scanned tree apply, this
    script's own or another one, including one a link below the tree leads
    into; a tree outside every checkout has none. A visible link below the
    tree that leads nowhere brings in no checkout, so ``main`` refuses it
    first (``dangling_links``). A path in another checkout is reported with that
    checkout's root.
    """
    shown: list[str] = []
    for root, _prefix, paths in _unfetched_by_checkout(provisions_dir):
        for path in paths:
            label = path if root == REPO_ROOT else str(root / path)
            if label not in shown:
                shown.append(label)
    return shown


def fetch_commands(provisions_dir: Path) -> list[str]:
    """The ``corpus fetch`` command that places each checkout's missing files.

    ``corpus fetch --path`` takes a path relative to the checkout it works
    on, so each command names the prefix there and, unless that checkout is
    the working directory, passes it as ``--repo``.
    """
    here = Path.cwd().resolve()
    commands: list[str] = []
    for root, prefix, _paths in _unfetched_by_checkout(provisions_dir):
        repo = "" if root == here else f" --repo {shlex.quote(str(root))}"
        target = shlex.quote(prefix.rstrip("/"))
        commands.append(f"`axiom-corpus-ingest corpus fetch{repo} --path {target}`")
    return commands


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--provisions",
        type=Path,
        default=DEFAULT_PROVISIONS,
        help="Root directory of provision JSONL files.",
    )
    ap.add_argument(
        "--schema", type=Path, default=SCHEMA_PATH, help="Path to citation-path.v1.json."
    )
    ap.add_argument(
        "--json", action="store_true", help="Emit the result dict as JSON instead of a report."
    )
    ap.add_argument(
        "--update-baselines",
        action="store_true",
        help="Rewrite ratchet baselines and identity-drift list to current live values.",
    )
    args = ap.parse_args(argv)

    dangling = dangling_links(args.provisions)
    if dangling:
        try:
            target = os.readlink(dangling[0])
        except OSError as error:  # removed since the walk, or unreadable
            target = f"? ({error.strerror})"
        print(
            f"{len(dangling)} link(s) under {_shown(args.provisions)} lead nowhere (first: "
            f"{_shown(dangling[0])} -> {_shown(target)}); the scan cannot read what belongs "
            f"there. Restore what they lead to (in a checkout, `axiom-corpus-ingest corpus "
            f"fetch` there places its locked files) or remove them first."
        )
        return 2

    missing = unfetched_locked_provisions(args.provisions)
    if missing:
        print(
            f"{len(missing)} locked provision file(s) under {args.provisions} are not "
            f"fetched (first: {missing[0]}); the scan would cover only part of the corpus. "
            f"Run {' and '.join(fetch_commands(args.provisions))} first."
        )
        return 2

    schema = json.loads(args.schema.read_text(encoding="utf-8"))
    result = validate(args.provisions, schema)

    if args.update_baselines:
        update_baselines(args.schema, result)
        # Re-validate against the freshly written baselines so the exit code is clean.
        schema = json.loads(args.schema.read_text(encoding="utf-8"))
        result = validate(args.provisions, schema)
        print("Baselines updated to live counts.")

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print_report(result)

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
