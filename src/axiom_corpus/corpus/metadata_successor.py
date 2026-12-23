"""Write a successor scope that differs from a locked scope only in row metadata.

Some corrections touch no source byte and no body: a metadata key was misnamed,
or a fact about each row was never recorded. A locked scope is immutable, so the
correction is a new version of the same scope. :func:`write_metadata_successor`
builds it from the locked scope's own files:

- the source files are copied byte for byte to the same relative paths, so
  ``validate-release`` finds no ``successor_source_path_moved`` row; the caller
  can add a new source file, never replace one;
- each inventory item and provision row is the locked one with the metadata that
  ``revise`` returns, and nothing else is added: the reviewed units of a pinned
  release compare row metadata, so a lineage key there would refuse every unit;
- the coverage report names the predecessor in ``successor_of_version``;
- every field that names the version is mapped to the new one: ``version``,
  ``source_path``, a version-bearing ``id`` or ``parent_id``, the top-level
  ``version`` of the inventory and the coverage report, and each metadata value
  that is the path of one of the scope's own source files.

Rows are handled as the JSON objects on disk, not as models, so a field a model
does not know is carried over too. Every output is built and checked in memory
before the first write.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import (
    CorpusLock,
    LockFormatError,
    lock_path_for_scope,
    parse_lock,
)
from axiom_corpus.corpus.supabase import deterministic_provision_id

Metadata = dict[str, Any]
ReviseMetadata = Callable[[str, Metadata], Metadata]
"""Takes a citation path and a copy of its metadata, returns the new metadata.

It is called for the provision row and for the inventory item of a citation
path, whose metadata can differ. Both must get the same result for every key it
changes.
"""

_LINEAGE_PREFIX = "successor_of_"
# History of where the bytes came from: these paths name the scope they named then.
_PROVENANCE_KEYS = frozenset({"migration_provenance"})
_ABSENT = object()


class MetadataSuccessorError(ValueError):
    """The successor cannot be built from the scope as it stands."""


@dataclass(frozen=True)
class MetadataSuccessorReport:
    version: str
    row_count: int
    revised_row_count: int
    source_file_count: int
    unpaired_count: int
    """Inventory items without a row plus rows without an item: not compared with each other."""


def _load_lock(
    repo: Path, jurisdiction: str, document_class: str, version: str
) -> CorpusLock | None:
    path = repo / lock_path_for_scope((jurisdiction, document_class, version))
    return parse_lock(path.read_bytes(), source=str(path)) if path.is_file() else None


def _load_locked_bytes(lock: CorpusLock, base: Path) -> dict[str, bytes]:
    """The scope's files by path relative to ``base``, each equal to its lock entry."""
    files: dict[str, bytes] = {}
    for entry in lock.files:
        relative = Path(entry.path).relative_to("data/corpus").as_posix()
        path = base / relative
        if not path.is_file():
            raise MetadataSuccessorError(f"{entry.path} is absent")
        content = path.read_bytes()
        if hashlib.sha256(content).hexdigest() != entry.sha256:
            raise MetadataSuccessorError(f"{entry.path} differs from its lock")
        files[relative] = content
    return files


def _map_own_source_paths(
    value: Any, *, old_prefix: str, new_prefix: str, files: Collection[str]
) -> Any:
    """``value`` with each path of the scope's own source files moved to the new version."""
    if isinstance(value, dict):
        return {
            key: item
            if key in _PROVENANCE_KEYS
            else _map_own_source_paths(
                item, old_prefix=old_prefix, new_prefix=new_prefix, files=files
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [
            _map_own_source_paths(item, old_prefix=old_prefix, new_prefix=new_prefix, files=files)
            for item in value
        ]
    if isinstance(value, str) and value.startswith(old_prefix):
        if value not in files:
            raise MetadataSuccessorError(f"metadata names {value}, which is not in the lock")
        return new_prefix + value.removeprefix(old_prefix)
    return value


def _changed_keys(old: Metadata, new: Metadata) -> set[str]:
    return {
        key for key in old.keys() | new.keys() if old.get(key, _ABSENT) != new.get(key, _ABSENT)
    }


def _dump(value: Any, *, indent: int | None = None) -> str:
    try:
        return json.dumps(value, indent=indent, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise MetadataSuccessorError(f"a revised value is not JSON: {exc}") from exc


def _refuse_other_content(
    outputs: dict[str, bytes], *, base: Path, source_dir: str, lock: CorpusLock | None
) -> None:
    """Allow a target version that is unused, or that already holds exactly ``outputs``."""
    present = {relative for relative in outputs if (base / relative).exists()}
    root = base / source_dir
    if root.exists():
        present |= {p.relative_to(base).as_posix() for p in root.rglob("*") if p.is_file()}
    for relative in sorted(present):
        if relative not in outputs or (base / relative).read_bytes() != outputs[relative]:
            raise MetadataSuccessorError(f"{relative} already exists with other content")
    if lock is not None:
        locked = {entry.path: entry.sha256 for entry in lock.files}
        built = {
            f"data/corpus/{relative}": hashlib.sha256(content).hexdigest()
            for relative, content in outputs.items()
        }
        if locked != built:
            raise MetadataSuccessorError(f"{lock.version} is locked with other content")


def write_metadata_successor(
    *,
    repo: Path,
    source_base: Path,
    base: Path,
    jurisdiction: str,
    document_class: str,
    source_version: str,
    version: str,
    revise: ReviseMetadata,
    lineage_in_rows: bool = False,
    added_sources: Mapping[str, bytes] | None = None,
) -> MetadataSuccessorReport:
    """Write ``version`` under ``base`` from the locked ``source_version``.

    ``repo`` holds the lock files and ``source_base`` the locked scope's bytes.
    Nothing is written unless every check passes. A second run that builds the
    same bytes is allowed; a version that holds or locks anything else is refused.

    ``lineage_in_rows`` is for scopes that were locked with ``successor_of_version``
    and ``successor_of_source_path`` in each row and not in the coverage report.

    ``added_sources`` are new source files by path below the version's source
    directory: the evidence that the new metadata rests on. No row cites them.
    """
    if version == source_version:
        raise MetadataSuccessorError("the successor needs its own version")
    scope = f"{jurisdiction}/{document_class}"
    try:
        target_lock = _load_lock(repo, jurisdiction, document_class, version)
    except LockFormatError as exc:
        raise MetadataSuccessorError(str(exc)) from exc
    source_lock = _load_lock(repo, jurisdiction, document_class, source_version)
    if source_lock is None:
        raise MetadataSuccessorError(f"{scope}/{source_version} has no lock")
    files = _load_locked_bytes(source_lock, source_base)
    old_prefix = f"sources/{scope}/{source_version}/"
    new_prefix = f"sources/{scope}/{version}/"
    for path in (
        f"inventory/{scope}/{source_version}.json",
        f"provisions/{scope}/{source_version}.jsonl",
        f"coverage/{scope}/{source_version}.json",
    ):
        if path not in files:
            raise MetadataSuccessorError(f"{path} is not in the lock")
    inventory = json.loads(files[f"inventory/{scope}/{source_version}.json"])
    provisions = [
        json.loads(line)
        for line in files[f"provisions/{scope}/{source_version}.jsonl"].decode().split("\n")
        if line.strip()
    ]
    coverage = json.loads(files[f"coverage/{scope}/{source_version}.json"])
    for name, document in (("inventory", inventory), ("coverage", coverage)):
        if document.get("version", source_version) != source_version:
            raise MetadataSuccessorError(f"{scope}/{source_version}: {name} has another version")

    def successor_row(row: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """The successor row, and the revised value of each key ``revise`` changed."""
        citation_path = str(row["citation_path"])
        source_path = row.get("source_path")
        if not isinstance(source_path, str) or not source_path.startswith(old_prefix):
            raise MetadataSuccessorError(f"{citation_path}: source_path outside {old_prefix}")
        if source_path not in files:
            raise MetadataSuccessorError(f"{citation_path}: {source_path} is not in the lock")
        old_metadata = dict(row.get("metadata") or {})
        lineage: Metadata = {}
        if lineage_in_rows:
            # The predecessor's own lineage is not this row's: drop every key of it.
            old_metadata = {
                key: value
                for key, value in old_metadata.items()
                if not key.startswith(_LINEAGE_PREFIX)
            }
            lineage = {
                "successor_of_version": source_version,
                "successor_of_source_path": source_path,
            }
        metadata = revise(citation_path, copy.deepcopy(old_metadata))
        changes = {key: metadata.get(key, _ABSENT) for key in _changed_keys(old_metadata, metadata)}
        new = copy.deepcopy(row)
        new["source_path"] = new_prefix + source_path.removeprefix(old_prefix)
        new["metadata"] = {
            **_map_own_source_paths(
                metadata, old_prefix=old_prefix, new_prefix=new_prefix, files=files
            ),
            **lineage,
        }
        if "version" in row:
            if row["version"] != source_version:
                raise MetadataSuccessorError(f"{citation_path}: row has another version")
            new["version"] = version
        for id_key, path_key in (("id", "citation_path"), ("parent_id", "parent_citation_path")):
            cited = row.get(path_key)
            if (
                cited
                and row.get(id_key)
                and row[id_key] == deterministic_provision_id(str(cited), source_version)
            ):
                new[id_key] = deterministic_provision_id(str(cited), version)
        return new, changes

    rows = [successor_row(row) for row in provisions]
    items = [successor_row(item) for item in inventory["items"]]
    by_path = {row["citation_path"]: (row, changes) for row, changes in rows}
    for item, item_changes in items:
        if item["citation_path"] not in by_path:
            continue
        row, row_changes = by_path[item["citation_path"]]
        for key in item_changes.keys() | row_changes.keys():
            values = [side["metadata"].get(key, _ABSENT) for side in (item, row)]
            if values[0] != values[1]:
                raise MetadataSuccessorError(
                    f"{item['citation_path']}: revised {key} differs between inventory and row"
                )

    store = CorpusArtifactStore(base)

    def relative(path: Path) -> str:
        return path.relative_to(base).as_posix()

    new_inventory = {**inventory, "items": [item for item, _changes in items]}
    if "version" in inventory:
        new_inventory["version"] = version
    outputs = {
        new_prefix + path.removeprefix(old_prefix): content
        for path, content in files.items()
        if path.startswith(old_prefix)
    }
    source_file_count = len(outputs)
    for name, content in (added_sources or {}).items():
        if Path(name).is_absolute() or ".." in Path(name).parts or new_prefix + name in outputs:
            raise MetadataSuccessorError(f"{name} is not the path of a new source file")
        outputs[new_prefix + name] = content
    outputs[relative(store.inventory_path(jurisdiction, document_class, version))] = (
        _dump(new_inventory, indent=2) + "\n"
    ).encode()
    outputs[relative(store.provisions_path(jurisdiction, document_class, version))] = "".join(
        _dump(row) + "\n" for row, _changes in rows
    ).encode()
    new_coverage = {**coverage, "version": version}
    if not lineage_in_rows:
        new_coverage["successor_of_version"] = source_version
    outputs[relative(store.coverage_path(jurisdiction, document_class, version))] = (
        _dump(new_coverage, indent=2) + "\n"
    ).encode()
    _refuse_other_content(outputs, base=base, source_dir=new_prefix, lock=target_lock)
    for path, content in outputs.items():
        store.write_bytes(base / path, content)
    return MetadataSuccessorReport(
        version=version,
        row_count=len(rows),
        revised_row_count=sum(bool(changes) for _row, changes in rows),
        source_file_count=source_file_count,
        unpaired_count=len(by_path.keys() ^ {item["citation_path"] for item, _changes in items}),
    )
