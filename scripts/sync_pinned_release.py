#!/usr/bin/env python3
"""List, and on request place, what corpus copies lack of the release a RuleSpec checkout pins.

    python scripts/sync_pinned_release.py --consumer-root ../rulespec-us --corpus ../run/corpus

An encoder that runs offline reads the signed release object and the rows files from its corpus
copy. After a pin moves, the copy lacks the new ones, and nothing puts them there.

By default this only reads and reports. ``--write`` copies what is missing from the content cache
and from the trees named with ``--from``. ``--download`` also gets the release object from the
public bucket when no tree holds it. Rows files are never downloaded here: the report names those
that no tree holds, for ``axiom-corpus-ingest corpus fetch --path``.

The release object has to have the pinned content hash and a valid signature. A rows file is placed
only where the copy's own lock pins the release's bytes, and a file that is there is never replaced.

Exit status 0: no file that a copy's locks pin is missing. 1: one is missing, differs, or was not
placed. 2: there is nothing to compare with, because the pin or the release object could not be
read. Scopes that a copy's locks do not pin are listed and do not change the status: such a copy
needs newer locks, not files.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
import tomllib
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.content_store import (
    ContentCache,
    ContentStoreError,
    destination_for,
    destination_state,
    hash_path,
    materialize,
    publish_no_replace,
)
from axiom_corpus.corpus.corpus_locks import LockEntry, load_locks
from axiom_corpus.release.manifest import ReleaseManifestError, load_release_object

PIN = Path(".axiom/toolchain.toml")
PUBLIC_KEY_ENV = "AXIOM_CORPUS_RELEASE_PUBLIC_KEY"
MIRROR = "https://pub-a8952f8657fc49fda358146ac001366c.r2.dev"
MAX_OBJECT_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,255}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class SyncError(Exception):
    """There is nothing to compare the copies with."""


@dataclass(frozen=True)
class Pin:
    release: str
    content_sha256: str

    @property
    def path(self) -> Path:
        return Path("releases") / self.release / f"{self.content_sha256}.json"


def read_pin(consumer_root: Path) -> Pin:
    path = consumer_root / PIN
    try:
        found = tomllib.loads(path.read_text(encoding="utf-8"))["toolchain"]
        pin = Pin(
            str(found["axiom_corpus_release"]), str(found["axiom_corpus_release_content_sha256"])
        )
    except (OSError, tomllib.TOMLDecodeError, UnicodeError, KeyError, TypeError) as exc:
        raise SyncError(f"{path} names no corpus release: {exc}") from exc
    if not _NAME.fullmatch(pin.release) or not _SHA256.fullmatch(pin.content_sha256):
        raise SyncError(f"{path}: the release name or its hash is malformed")
    return pin


def download_object(pin: Pin) -> bytes:
    """The release object from the public bucket. The caller verifies it."""
    # r2.dev answers urllib's own client name with 403.
    request = urllib.request.Request(
        f"{MIRROR}/{pin.path.as_posix()}", headers={"User-Agent": "axiom-corpus"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        data: bytes = response.read(MAX_OBJECT_BYTES + 1)
    if len(data) > MAX_OBJECT_BYTES:
        raise SyncError(f"the release object is larger than {MAX_OBJECT_BYTES} bytes")
    return data


def verified_object(path: Path, pin: Pin, public_key: str) -> dict[str, Any]:
    """The object at ``path``, if it is the pinned one and its signature is valid."""
    if path.stat().st_size > MAX_OBJECT_BYTES:
        raise SyncError(f"{path} is larger than {MAX_OBJECT_BYTES} bytes")
    payload = load_release_object(path, public_key=public_key)
    if (payload["release"], payload["content_sha256"]) != (pin.release, pin.content_sha256):
        raise SyncError(f"{path} is another release than the pinned one")
    return payload


def rows_entries(payload: dict[str, Any], jurisdictions: Sequence[str]) -> list[LockEntry]:
    entries = [
        LockEntry(path=item["path"], sha256=item["sha256"], size=item["bytes"])
        for item in payload["content"]["artifacts"]
        if item["artifact_class"] == "provisions"
    ]
    # data/corpus/provisions/<jurisdiction>/<document class>/<version>.jsonl
    found = {entry.path.split("/")[3] for entry in entries}
    if unknown := sorted(set(jurisdictions) - found):
        raise SyncError(f"the release has no rows for {', '.join(unknown)}")
    return [e for e in entries if not jurisdictions or e.path.split("/")[3] in jurisdictions]


class LocalFiles:
    """Rows files of the content cache and of other trees on this computer."""

    name = "local"

    def __init__(self, trees: Sequence[Path], cache: ContentCache):
        self.trees = trees
        self.cache = cache
        self._found: dict[tuple[str, int], Path | None] = {}

    def find(self, entry: LockEntry) -> Path | None:
        if entry.content not in self._found:
            candidates = [self.cache.object_path(entry.sha256)]
            candidates += [tree / entry.path for tree in self.trees]
            self._found[entry.content] = next(
                (
                    path
                    for path in candidates
                    if path.is_file() and hash_path(path) == entry.content
                ),
                None,
            )
        return self._found[entry.content]

    def open(self, entry: LockEntry) -> Iterator[bytes] | None:
        path = self.find(entry)
        return None if path is None else _chunks(path)


def _chunks(path: Path) -> Iterator[bytes]:
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            yield chunk


@dataclass
class CopyState:
    """What one corpus copy holds of the pinned release."""

    corpus: Path
    object_state: str = "present"
    present: int = 0
    local: list[LockEntry] = field(default_factory=list)
    nowhere: list[LockEntry] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    unpinned: list[str] = field(default_factory=list)
    placed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        missing = len(self.local) - len(self.placed)
        return not (missing or self.nowhere or self.modified or self.failed) and (
            self.object_state in {"present", "placed"}
        )


def compare(corpus: Path, pin: Pin, entries: Sequence[LockEntry], files: LocalFiles) -> CopyState:
    state = CopyState(corpus)
    if not os.path.lexists(corpus / pin.path):
        state.object_state = "missing"
    locks = load_locks(corpus)
    if locks.errors:
        raise SyncError(f"{corpus}: {locks.errors[0]}")
    for entry in entries:
        locked = locks.by_path.get(entry.path)
        if locked is None or locked.content != entry.content:
            # The copy is older or newer than the release. A read of this scope fails there,
            # and the release's bytes may not stand beside a lock that names others.
            state.unpinned.append(entry.path)
            continue
        found = destination_state(destination_for(corpus, entry), entry)
        if found == "present":
            state.present += 1
        elif found == "modified":
            state.modified.append(entry.path)
        elif files.find(entry):
            state.local.append(entry)
        else:
            state.nowhere.append(entry)
    return state


def place(state: CopyState, pin: Pin, source: Path, files: LocalFiles) -> None:
    if state.object_state == "missing":
        try:
            place_object(state.corpus, pin, source)
            state.object_state = "placed"
        except OSError as exc:
            state.object_state = "missing"
            state.failed[pin.path.as_posix()] = str(exc)
    report = materialize(state.corpus, state.local, None, [files], workers=1)
    state.placed = report.materialized
    state.failed.update(report.failed)
    state.modified += report.modified


def place_object(corpus: Path, pin: Pin, source: Path) -> None:
    target = corpus / pin.path
    folder = corpus
    for part in pin.path.parts:
        folder = folder / part
        if folder.is_symlink():
            raise OSError(f"refusing to write through a symlink: {folder}")
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("xb") as file:
            for chunk in _chunks(source):
                file.write(chunk)
        if not publish_no_replace(tmp, target):
            raise OSError(f"{target} appeared while it was written")
    finally:
        tmp.unlink(missing_ok=True)


def describe(state: CopyState) -> Iterator[str]:
    yield f"{state.corpus}"
    yield f"  release object: {state.object_state}"
    yield f"  rows files present: {state.present}"
    placed = set(state.placed)
    for title, paths in (
        ("placed", sorted(placed)),
        ("missing, held on this computer", [e.path for e in state.local if e.path not in placed]),
        ("missing, held by no named tree", [e.path for e in state.nowhere]),
        ("other bytes than the lock, left as they are", state.modified),
        ("not pinned by this copy's locks, so a read of them fails", state.unpinned),
        ("not placed", [f"{path}: {why}" for path, why in sorted(state.failed.items())]),
    ):
        if paths:
            yield f"  {title}: {len(paths)}"
            yield from (f"    {path}" for path in paths)


def main(
    argv: Sequence[str] | None = None, *, download: Callable[[Pin], bytes] = download_object
) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--consumer-root", type=Path, required=True)
    parser.add_argument("--corpus", type=Path, action="append", required=True)
    parser.add_argument("--from", dest="trees", type=Path, action="append", default=[])
    parser.add_argument("--jurisdiction", action="append", default=[])
    parser.add_argument("--public-key", default=os.environ.get(PUBLIC_KEY_ENV))
    parser.add_argument("--write", action="store_true", help="place what this computer holds")
    parser.add_argument(
        "--download", action="store_true", help="allow the release object's download"
    )
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.download and not args.write:
        parser.error("--download needs --write")
    if not args.public_key:
        parser.error(f"the release's public key is needed: --public-key or {PUBLIC_KEY_ENV}")
    try:
        pin = read_pin(args.consumer_root)
        for tree in (*args.corpus, *args.trees):
            if not tree.is_dir() or tree.is_symlink():
                raise SyncError(f"{tree} is not a directory")
        return _run(args, pin, download)
    except (SyncError, ReleaseManifestError, ContentStoreError, OSError) as exc:
        print(f"sync_pinned_release: {exc}", file=sys.stderr)
        return 2


def _run(args: argparse.Namespace, pin: Pin, download: Callable[[Pin], bytes]) -> int:
    trees = (*args.corpus, *args.trees)
    with tempfile.TemporaryDirectory() as folder:
        wrong: dict[Path, str] = {}
        source, payload = None, None
        for path in (tree / pin.path for tree in trees):
            if path.is_file():
                try:
                    payload = verified_object(path, pin, args.public_key)
                    source = path if source is None else source
                except (SyncError, ReleaseManifestError) as exc:
                    wrong[path] = str(exc)
        if source is None or payload is None:
            if not args.download:
                raise SyncError(
                    f"no named tree holds a valid {pin.path}; "
                    f"--write --download gets it from {MIRROR}"
                )
            source = Path(folder) / "release.json"
            source.write_bytes(download(pin))
            payload = verified_object(source, pin, args.public_key)
        entries = rows_entries(payload, args.jurisdiction)
        files = LocalFiles(trees, ContentCache())
        states = [compare(corpus, pin, entries, files) for corpus in args.corpus]
        for state in states:
            if why := wrong.get(state.corpus / pin.path):
                state.object_state = f"not the pinned one, left as it is ({why})"
        if args.write:
            for state in states:
                place(state, pin, source, files)
    if args.json:
        print(json.dumps({"release": pin.release, "copies": [_mapping(s) for s in states]}))
    else:
        print(f"{pin.release} {pin.content_sha256}")
        print("\n".join(line for state in states for line in describe(state)))
        if not args.write and any(state.local for state in states):
            print("Nothing was written. --write places the files that this computer holds.")
    return 0 if all(state.complete for state in states) else 1


def _mapping(state: CopyState) -> dict[str, Any]:
    return {
        "corpus": str(state.corpus),
        "complete": state.complete,
        "release_object": state.object_state,
        "present": state.present,
        "held_here": [entry.path for entry in state.local],
        "held_nowhere": [entry.path for entry in state.nowhere],
        "modified": state.modified,
        "unpinned": state.unpinned,
        "placed": sorted(state.placed),
        "failed": state.failed,
    }


if __name__ == "__main__":
    raise SystemExit(main())
