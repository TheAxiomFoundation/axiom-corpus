#!/usr/bin/env python3
"""List, and on request place, what corpus copies lack of the release a RuleSpec checkout pins.

    python scripts/sync_pinned_release.py --consumer-root ../rulespec-us --corpus ../run/corpus

An encoder that runs offline reads the signed release object and the rows files from its corpus
copy. After a pin moves, the copy lacks the new ones, and nothing puts them there.

By default this only reads and reports. ``--write`` copies what is missing from the content cache
and from the trees named with ``--from``. ``--download`` also gets the release object from the
public bucket when no tree holds it. Rows files are never downloaded here: the report names those
that no tree holds, for ``axiom-corpus-ingest corpus fetch --path``.

The release object has to have the pinned content hash and a valid signature, and the bytes that
were verified are the bytes that are placed. A rows file is placed only where the copy's own lock
pins the release's bytes, and a file that is there is never replaced.

Exit status 0: every copy holds the whole release (of the named jurisdictions). 1: a copy lacks
something, holds other bytes or could not be read, or its locks do not pin a scope of the release.
A copy whose locks do not
pin a scope needs other locks, not files: use a worktree at the release's commit. 2: there is
nothing to compare with, because the pin or the release object could not be read. A tree with an
unusable object and no tree with a good one ends that way too, also with ``--download``: look at
the file that the message names first.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tomllib
import urllib.request
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from http.client import HTTPException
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
from axiom_corpus.release.manifest import verify_release_object

PIN = Path(".axiom/toolchain.toml")
LOCKS = ".axiom/corpus-locks"
PUBLIC_KEY_ENV = "AXIOM_CORPUS_RELEASE_PUBLIC_KEY"
MIRROR = "https://pub-a8952f8657fc49fda358146ac001366c.r2.dev"
MAX_OBJECT_BYTES = 64 * 1024 * 1024
CHUNK = 1024 * 1024
_NAME = re.compile(r"[a-z0-9][a-z0-9._-]{0,255}")
_SHA256 = re.compile(r"[0-9a-f]{64}")


class SyncError(Exception):
    """A pin or a release object that cannot be used."""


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
    except (OSError, ValueError, KeyError, TypeError) as exc:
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
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data: bytes = response.read(MAX_OBJECT_BYTES + 1)
    except (OSError, HTTPException, ValueError) as exc:  # ValueError: a malformed redirect
        raise SyncError(f"the release object could not be downloaded: {exc!r}") from exc
    return data


def verified_payload(data: bytes, pin: Pin, public_key: str) -> dict[str, Any]:
    """The object in ``data``, if it is the pinned one and its signature is valid."""
    if len(data) > MAX_OBJECT_BYTES:
        raise SyncError(f"larger than {MAX_OBJECT_BYTES} bytes")
    try:
        payload = json.loads(data.decode("utf-8"))  # an encoder reads no other encoding
        if not isinstance(payload, dict):
            raise SyncError("not a JSON object")
        verify_release_object(payload, public_key=public_key)
    except (ValueError, RuntimeError, TypeError) as exc:
        # ReleaseManifestError and RecursionError are RuntimeErrors.
        raise SyncError(str(exc) or type(exc).__name__) from exc
    if (payload["release"], payload["content_sha256"]) != (pin.release, pin.content_sha256):
        raise SyncError("another release than the pinned one")
    return payload


def object_path(tree: Path, pin: Pin) -> Path:
    """The pinned path below ``tree``, where no part of it is a symlink."""
    path = tree
    for part in pin.path.parts:
        path = path / part
        if path.is_symlink():
            raise SyncError(f"{path} is a symlink")
    return path


def read_object(tree: Path, pin: Pin) -> bytes | None:
    """The bytes at the pinned path of ``tree``, ``None`` where nothing is there.

    An encoder reads a regular file there and follows no symlink, so nothing else will do.
    """
    path = object_path(tree, pin)
    if not path.exists():
        return None
    if not path.is_file():
        raise SyncError("not a regular file")
    try:
        with path.open("rb") as file:
            return file.read(MAX_OBJECT_BYTES + 1)
    except OSError as exc:
        raise SyncError(str(exc)) from exc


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
            self._found[entry.content] = next((p for p in candidates if _holds(p, entry)), None)
        return self._found[entry.content]

    def open(self, entry: LockEntry) -> Iterator[bytes] | None:
        path = self.find(entry)
        return None if path is None else _chunks(path)


def _holds(path: Path, entry: LockEntry) -> bool:
    try:
        return path.is_file() and hash_path(path) == entry.content
    except OSError:  # a file that can't be read is no source
        return False


def _chunks(path: Path) -> Iterator[bytes]:
    with path.open("rb") as file:
        while chunk := file.read(CHUNK):
            yield chunk


@dataclass
class CopyState:
    """What one corpus copy holds of the pinned release."""

    corpus: Path
    object_state: str
    present: list[str] = field(default_factory=list)
    local: list[LockEntry] = field(default_factory=list)
    nowhere: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    unpinned: list[str] = field(default_factory=list)
    placed: list[str] = field(default_factory=list)
    failed: dict[str, str] = field(default_factory=dict)

    @property
    def complete(self) -> bool:
        return self.object_state in {"present", "placed"} and not (
            self.local or self.nowhere or self.modified or self.unpinned or self.failed
        )


def compare(
    corpus: Path, object_state: str, entries: Sequence[LockEntry], files: LocalFiles
) -> CopyState:
    state = CopyState(corpus, object_state)
    try:
        locks = load_locks(corpus)
    except OSError as exc:
        state.failed[LOCKS] = str(exc)
        return state
    if locks.errors or not locks:
        why = locks.errors[0] if locks.errors else "no scope locks; is this a corpus copy?"
        state.failed[LOCKS] = why
        return state
    for entry in entries:
        locked = locks.by_path.get(entry.path)
        if locked is None or locked.content != entry.content:
            # The copy is older or newer than the release, and the release's bytes may not
            # stand beside a lock that names others.
            state.unpinned.append(entry.path)
            continue
        try:
            found = destination_state(destination_for(corpus, entry), entry)
        except (ContentStoreError, OSError) as exc:
            state.failed[entry.path] = str(exc)
            continue
        if found == "present":
            state.present.append(entry.path)
        elif found == "modified":
            state.modified.append(entry.path)
        elif files.find(entry):
            state.local.append(entry)
        else:
            state.nowhere.append(entry.path)
    return state


def place(state: CopyState, pin: Pin, data: bytes, files: LocalFiles) -> None:
    """Place what is missing. ``data`` is the verified release object."""
    if LOCKS in state.failed:
        return
    if state.object_state == "missing":
        try:
            place_object(state.corpus, pin, data)
            state.object_state = "placed"
        except (SyncError, OSError) as exc:
            state.failed[pin.path.as_posix()] = str(exc)
    report = materialize(state.corpus, state.local, None, [files], workers=1)
    state.placed = sorted(report.materialized)
    state.present += report.present  # another run placed them meanwhile
    state.modified += report.modified
    state.failed.update(report.failed)
    state.local = []


def place_object(corpus: Path, pin: Pin, data: bytes) -> None:
    target = object_path(corpus, pin)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
    try:
        with tmp.open("xb") as file:
            file.write(data)
        if not publish_no_replace(tmp, target) and target.read_bytes() != data:
            raise OSError(f"{target} appeared with other bytes")
    finally:
        tmp.unlink(missing_ok=True)


def describe(state: CopyState) -> Iterator[str]:
    yield f"{state.corpus}: {'complete' if state.complete else 'NOT COMPLETE'}"
    yield f"  release object: {state.object_state}"
    yield f"  rows files present: {len(state.present)}"
    for title, paths in (
        ("placed", state.placed),
        ("missing, held on this computer", [entry.path for entry in state.local]),
        ("missing, held by no named tree", state.nowhere),
        ("other bytes than the lock, left as they are", state.modified),
        (
            "not pinned by this copy's locks, which are of another day than the release",
            state.unpinned,
        ),
        ("not read or not placed", [f"{path}: {why}" for path, why in state.failed.items()]),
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
    parser.add_argument("--download", action="store_true", help="allow the object's download")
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
        states = sync(args, pin, download)
    except (SyncError, OSError) as exc:
        print(f"sync_pinned_release: {exc}", file=sys.stderr)
        return 2
    print(f"{pin.release} {pin.content_sha256}")
    print("\n".join(line for state in states for line in describe(state)))
    if not args.write and any(state.local for state in states):
        print("Nothing was written. --write places the files that this computer holds.")
    return 0 if all(state.complete for state in states) else 1


def sync(args: argparse.Namespace, pin: Pin, download: Callable[[Pin], bytes]) -> list[CopyState]:
    copies = list(dict.fromkeys(corpus.absolute() for corpus in args.corpus))
    trees = list(dict.fromkeys((*copies, *(tree.absolute() for tree in args.trees))))
    objects: dict[Path, str] = {}
    data, payload = b"", None
    for tree in trees:
        try:
            held = read_object(tree, pin)
            found = None if held is None else verified_payload(held, pin, args.public_key)
        except SyncError as exc:
            objects[tree] = f"unusable, left as it is ({exc})"
            continue
        objects[tree] = "missing" if found is None else "present"
        if payload is None and held is not None:
            data, payload = held, found
    if payload is None:
        for tree, why in objects.items():
            if why != "missing":
                raise SyncError(f"{tree / pin.path}: {why}")
        if not args.download:
            raise SyncError(
                f"no named tree holds {pin.path}; --write --download gets it from {MIRROR}"
            )
        data = download(pin)
        payload = verified_payload(data, pin, args.public_key)
    entries = rows_entries(payload, args.jurisdiction)
    files = LocalFiles(trees, ContentCache())
    states = [compare(corpus, objects[corpus], entries, files) for corpus in copies]
    if args.write:
        for state in states:
            place(state, pin, data, files)
    return states


if __name__ == "__main__":
    raise SystemExit(main())
