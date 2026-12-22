"""Write a successor scope that differs from a locked scope only in row metadata.

Some corrections touch no source byte and no body: a metadata key was misnamed,
or a fact about each row was never recorded. A locked scope is immutable, so the
correction is a new version of the same scope. :func:`write_metadata_successor`
builds it from the locked scope's own files:

- the source files are copied byte for byte to the same relative paths, so
  ``validate-release`` finds no ``successor_source_path_moved`` row;
- each inventory item and provision row is the locked one with its version,
  source path and version-bearing id mapped, and with the metadata that
  ``revise`` returns plus ``successor_of_version`` and
  ``successor_of_source_path``;
- the coverage report is the locked one with its version mapped.

Rows are handled as the JSON objects on disk, not as models, so a field a model
does not know is carried over too.
"""

from __future__ import annotations

import copy
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import lock_path_for_scope, parse_lock
from axiom_corpus.corpus.supabase import deterministic_provision_id

Metadata = dict[str, Any]
ReviseMetadata = Callable[[str, Metadata], Metadata]
"""Takes a citation path and a copy of its metadata, returns the new metadata."""


class MetadataSuccessorError(ValueError):
    """The successor cannot be built from the scope as it stands."""


@dataclass(frozen=True)
class MetadataSuccessorReport:
    version: str
    row_count: int
    revised_row_count: int
    source_file_count: int


def _load_locked_bytes(
    *, repo: Path, base: Path, jurisdiction: str, document_class: str, version: str
) -> dict[str, bytes]:
    """The scope's files by path relative to ``base``, each equal to its lock entry."""
    label = f"{jurisdiction}/{document_class}/{version}"
    lock_path = repo / lock_path_for_scope((jurisdiction, document_class, version))
    if not lock_path.is_file():
        raise MetadataSuccessorError(f"{label} has no lock")
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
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
) -> MetadataSuccessorReport:
    """Write ``version`` under ``base`` from the locked ``source_version``.

    ``repo`` holds the lock files and ``source_base`` the locked scope's bytes.
    Nothing is written unless every check on the locked scope passes.
    """
    if version == source_version:
        raise MetadataSuccessorError("the successor needs its own version")
    scope = f"{jurisdiction}/{document_class}"
    files = _load_locked_bytes(
        repo=repo,
        base=source_base,
        jurisdiction=jurisdiction,
        document_class=document_class,
        version=source_version,
    )
    old_prefix = f"sources/{scope}/{source_version}/"
    new_prefix = f"sources/{scope}/{version}/"
    inventory = json.loads(files[f"inventory/{scope}/{source_version}.json"])
    provisions = [
        json.loads(line)
        for line in files[f"provisions/{scope}/{source_version}.jsonl"].decode().splitlines()
        if line.strip()
    ]
    coverage = json.loads(files[f"coverage/{scope}/{source_version}.json"])

    def successor_row(row: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        citation_path = str(row["citation_path"])
        source_path = row.get("source_path")
        if not isinstance(source_path, str) or not source_path.startswith(old_prefix):
            raise MetadataSuccessorError(f"{citation_path}: source_path outside {old_prefix}")
        if source_path not in files:
            raise MetadataSuccessorError(f"{citation_path}: {source_path} is not in the lock")
        old_metadata = row.get("metadata") or {}
        metadata = revise(citation_path, copy.deepcopy(old_metadata))
        new = copy.deepcopy(row)
        new["source_path"] = new_prefix + source_path.removeprefix(old_prefix)
        new["metadata"] = {
            **metadata,
            "successor_of_version": source_version,
            "successor_of_source_path": source_path,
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
        return new, metadata != old_metadata

    items = [successor_row(item)[0] for item in inventory["items"]]
    revised = [successor_row(row) for row in provisions]
    if coverage.get("version") != source_version:
        raise MetadataSuccessorError(f"{scope}/{source_version}: coverage has another version")

    store = CorpusArtifactStore(base)
    for relative, content in files.items():
        if relative.startswith(old_prefix):
            store.write_bytes(base / (new_prefix + relative.removeprefix(old_prefix)), content)
    store.write_json(
        store.inventory_path(jurisdiction, document_class, version), {**inventory, "items": items}
    )
    store.write_text(
        store.provisions_path(jurisdiction, document_class, version),
        "".join(json.dumps(row, sort_keys=True) + "\n" for row, _changed in revised),
    )
    store.write_json(
        store.coverage_path(jurisdiction, document_class, version),
        {**coverage, "version": version},
    )
    return MetadataSuccessorReport(
        version=version,
        row_count=len(revised),
        revised_row_count=sum(changed for _row, changed in revised),
        source_file_count=sum(relative.startswith(old_prefix) for relative in files),
    )
