"""Successor scopes keep each moved row's relative source path.

A row's ``source_path`` is ``sources/<jurisdiction>/<class>/<version>/<rest>``.
When a selector drops a scope its predecessor selected and serves one of its
citation paths from a scope it adds, a signed attestation of that row is
carried only if ``<rest>`` is the same and the source file has the same bytes
(axiom-encode ``corpus_attestation_carry``, ``successor-source-document-differs``).
A row whose bytes are the same but whose ``<rest>`` changed is a *moved* row:
nothing about the document changed, yet every attestation of it is refused.

``scripts/consolidate_release_scopes.py --incumbent`` keeps an incumbent's
paths. ``validate-release`` reports every moved row as
``successor_source_path_moved`` unless ``manifests/successor-source-paths.yaml``
records that selector's moves, pinned to its predecessor, its selector digest
and the exact number of moved rows. Recorded moves are history (``accepted``)
or a selector that must never be pinned (``known_bad``); either is a notice.
A row whose source bytes differ is a new source document, not a move.
"""

from __future__ import annotations

import functools
import hashlib
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.releases import ReleaseManifest, ReleaseScope

SOURCE_PATH_RECORD_PATH = Path("manifests") / "successor-source-paths.yaml"
SOURCE_PATH_RECORD_SCHEMA = "axiom-corpus/successor-source-paths/v1"
RECORD_STATUSES = frozenset({"accepted", "known_bad"})
_RECORD_FIELDS = {
    "selector",
    "predecessor",
    "selector_sha256",
    "moved_rows",
    "status",
    "reason",
    "run_note",
}


class SourcePathRecordError(ValueError):
    """The recorded moves file is malformed."""


@dataclass(frozen=True)
class MovedRow:
    citation_path: str
    from_scope: ReleaseScope
    to_scope: ReleaseScope
    from_rest: str
    to_rest: str


@dataclass(frozen=True)
class RecordedMoves:
    selector: str
    predecessor: str
    selector_sha256: str
    moved_rows: int
    status: str
    reason: str
    run_note: str


def _root(scope: ReleaseScope) -> str:
    return f"sources/{scope.jurisdiction}/{scope.document_class}/{scope.version}/"


def _rest(source_path: str | None, scope: ReleaseScope) -> str | None:
    root = _root(scope)
    if not source_path or not source_path.startswith(root):
        return None
    return source_path[len(root) :]


class _ScopeRows:
    """One scope's rows (citation path -> source path) and source digests, read once."""

    def __init__(self, store: CorpusArtifactStore) -> None:
        self.store = store
        self._rows: dict[ReleaseScope, Mapping[str, str | None] | None] = {}
        self._digests: dict[ReleaseScope, Mapping[str, str]] = {}

    def rows(self, scope: ReleaseScope) -> Mapping[str, str | None] | None:
        if scope not in self._rows:
            path = self.store.provisions_path(
                scope.jurisdiction, scope.document_class, scope.version
            )
            self._rows[scope] = (
                {record.citation_path: record.source_path for record in load_provisions(path)}
                if path.is_file()
                else None
            )
        return self._rows[scope]

    def digests(self, scope: ReleaseScope) -> Mapping[str, str]:
        if scope not in self._digests:
            path = self.store.inventory_path(
                scope.jurisdiction, scope.document_class, scope.version
            )
            self._digests[scope] = (
                {
                    item.source_path: item.sha256
                    for item in load_source_inventory(path)
                    if item.source_path and item.sha256
                }
                if path.is_file()
                else {}
            )
        return self._digests[scope]

    def digest(self, scope: ReleaseScope, source_path: str) -> str | None:
        recorded = self.digests(scope).get(source_path)
        if recorded is not None:
            return recorded
        file = self.store.root / source_path
        if file.is_file():
            return hashlib.sha256(file.read_bytes()).hexdigest()
        return None


def moved_rows(
    store: CorpusArtifactStore,
    release: ReleaseManifest,
    predecessor: ReleaseManifest,
) -> tuple[list[MovedRow], list[ReleaseScope]]:
    """The rows ``release`` moves against ``predecessor``, and the scopes not held locally.

    Only scopes the predecessor selects and ``release`` does not (dropped) and
    scopes ``release`` adds of the same (jurisdiction, document class) are
    compared. A row moves when an added scope holds its citation path with a
    different relative source path and a source file of the same sha256, and no
    added scope holds it at the same relative source path. Each citation path
    counts once.
    """
    kept = {scope.key for scope in release.scopes}
    previous = {scope.key for scope in predecessor.scopes}
    dropped = [scope for scope in predecessor.scopes if scope.key not in kept]
    added = [scope for scope in release.scopes if scope.key not in previous]
    reader = _ScopeRows(store)
    moves: dict[str, MovedRow] = {}
    kept_rest: set[str] = set()
    missing: dict[tuple[str, str, str], ReleaseScope] = {}
    for old in dropped:
        candidates = [
            new
            for new in added
            if (new.jurisdiction, new.document_class) == (old.jurisdiction, old.document_class)
        ]
        if not candidates:
            continue
        old_rows = reader.rows(old)
        if old_rows is None:
            missing[old.key] = old
            continue
        for new in candidates:
            new_rows = reader.rows(new)
            if new_rows is None:
                missing[new.key] = new
                continue
            for citation_path, old_source in old_rows.items():
                if citation_path not in new_rows:
                    continue
                new_source = new_rows[citation_path]
                old_rest, new_rest = _rest(old_source, old), _rest(new_source, new)
                if old_rest is not None and old_rest == new_rest:
                    kept_rest.add(citation_path)
                    continue
                if old_rest is None or new_rest is None or citation_path in moves:
                    continue
                assert old_source is not None and new_source is not None
                old_digest = reader.digest(old, old_source)
                if old_digest is None or old_digest != reader.digest(new, new_source):
                    continue
                moves[citation_path] = MovedRow(citation_path, old, new, old_rest, new_rest)
    return (
        [move for path, move in moves.items() if path not in kept_rest],
        list(missing.values()),
    )


def load_recorded_moves(path: str | Path) -> dict[str, RecordedMoves]:
    """Parse ``manifests/successor-source-paths.yaml``; one entry per selector."""
    where = str(path)
    try:
        data: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SourcePathRecordError(f"{where}: not valid YAML: {exc}") from exc
    if not isinstance(data, Mapping):
        raise SourcePathRecordError(f"{where}: expected a mapping")
    if set(data) - {"schema_version", "selectors"}:
        raise SourcePathRecordError(
            f"{where}: unknown fields {sorted(set(data) - {'schema_version', 'selectors'})}"
        )
    if data.get("schema_version") != SOURCE_PATH_RECORD_SCHEMA:
        raise SourcePathRecordError(f"{where}: schema_version must be {SOURCE_PATH_RECORD_SCHEMA}")
    entries = data.get("selectors")
    if not isinstance(entries, list):
        raise SourcePathRecordError(f"{where}: selectors must be a list")
    recorded: dict[str, RecordedMoves] = {}
    for index, entry in enumerate(entries):
        at = f"{where}: selectors[{index}]"
        if not isinstance(entry, Mapping) or set(entry) != _RECORD_FIELDS:
            raise SourcePathRecordError(f"{at}: needs exactly the fields {sorted(_RECORD_FIELDS)}")
        for name in _RECORD_FIELDS - {"moved_rows"}:
            if not isinstance(entry[name], str) or not entry[name].strip():
                raise SourcePathRecordError(f"{at}: {name} must be a non-empty string")
        moved = entry["moved_rows"]
        if isinstance(moved, bool) or not isinstance(moved, int) or moved <= 0:
            raise SourcePathRecordError(f"{at}: moved_rows must be a positive integer")
        if entry["status"] not in RECORD_STATUSES:
            raise SourcePathRecordError(f"{at}: status must be one of {sorted(RECORD_STATUSES)}")
        if entry["selector"] in recorded:
            raise SourcePathRecordError(f"{at}: {entry['selector']} is recorded twice")
        recorded[entry["selector"]] = RecordedMoves(
            selector=entry["selector"],
            predecessor=entry["predecessor"],
            selector_sha256=entry["selector_sha256"],
            moved_rows=moved,
            status=entry["status"],
            reason=entry["reason"],
            run_note=entry["run_note"],
        )
    names = [entry["selector"] for entry in entries]
    if names != sorted(names):
        raise SourcePathRecordError(f"{where}: selectors must be sorted by name")
    return recorded


@functools.cache
def _repository_lineage(
    repo_root: str,
) -> tuple[Mapping[str, ReleaseManifest], Mapping[str, str | None], Mapping[str, RecordedMoves]]:
    from axiom_corpus.corpus import selector_lineage

    root = Path(repo_root)
    selectors = selector_lineage.load_tracked_selectors(root / "manifests" / "releases")
    baseline_path = root / "manifests" / "selector-lineage-baseline.yaml"
    baseline = (
        selector_lineage.load_lineage_baseline(baseline_path, selectors=selectors)
        if baseline_path.is_file()
        else selector_lineage.LineageBaseline()
    )
    predecessors = selector_lineage.resolved_predecessors(selectors, baseline)
    record_path = root / SOURCE_PATH_RECORD_PATH
    recorded = load_recorded_moves(record_path) if record_path.is_file() else {}
    return selectors, predecessors, recorded


def repository_lineage(
    repo_root: str | Path,
) -> tuple[Callable[[ReleaseManifest], ReleaseManifest | None], Mapping[str, RecordedMoves]]:
    """The predecessor lookup and the recorded moves of the checkout at ``repo_root``."""
    from axiom_corpus.corpus import selector_lineage

    selectors, predecessors, recorded = _repository_lineage(str(Path(repo_root).resolve()))

    def predecessor_of(release: ReleaseManifest) -> ReleaseManifest | None:
        name = predecessors.get(release.name) if release.name in selectors else None
        if release.name not in selectors:
            name = selector_lineage.declared_predecessor(release, frozenset(selectors))
        return selectors.get(name) if name else None

    return predecessor_of, recorded
