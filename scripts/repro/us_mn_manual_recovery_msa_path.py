#!/usr/bin/env python3
"""Rebuild the Minnesota manual recovery scope without the rows it filed under the MSA path.

``us-mn/manual/2026-07-13-recovery`` holds two copies of the whole Minnesota DHS
Combined Manual PDF (``dhs-327301.pdf``, the 08/2020 print; sha256
``3f70f7b5…61b5``), 1,354 rows each:

- ``us-mn/manual/recovery/release-scope-us-mn-manual-2026-05-27-mn-combined-manual``
  (document ``release-scope-…``), and
- ``us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01`` (document
  ``us-mn-combined-manual``).

The second copy is filed under the citation path that belongs to a different
document: the DHS "MSA revised sections, issued 01/2026" PDF
(``mndhs-073585.pdf``), which ``manifests/us-mn-combined-manual.yaml`` registers at
that path and which ``us-mn/manual/2026-06-27-mn-dhs-msa-revised-sections-2026-01``
holds. Every release that selects the recovery scope therefore serves the 2020
manual (MSA standard $844, personal needs allowance $104) for a path that
rulespec-us cites for the 2026 standards ($1,055, $132).

This successor drops the 1,354 rows and 1,354 inventory items under that path
and carries every other row and item unchanged except for the fields that name
the scope (``version``, the version segment of ``source_path``, and
``id``/``parent_id``, which the recovery derived from the path alone and the
successor derives from its version). The source tree is the predecessor's,
file for file. Nothing is fetched or extracted. The predecessor stays as it is.
"""

from __future__ import annotations

import argparse
import json
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import require_materialized
from axiom_corpus.corpus.supabase import deterministic_provision_id

JURISDICTION = "us-mn"
DOCUMENT_CLASS = DocumentClass.MANUAL
SOURCE_VERSION = "2026-07-13-recovery"
VERSION = f"{SOURCE_VERSION}-r2026-12-09-msa-path-fix"
DROPPED_ROOT = "us-mn/manual/dhs/combined-manual/msa-revised-sections-2026-01"
DROPPED_ROW_COUNT = 1354
DROPPED_SOURCE = "official-documents/us-mn-combined-manual"
MANUAL_SHA256 = "3f70f7b53567aaf0ff32c870ac65101bbbae777e921246b4553403939aca61b5"
SCOPE_FIELDS = ("version", "id", "parent_id", "source_path")


@dataclass(frozen=True)
class SuccessorScope:
    inventory_path: Path
    provisions_path: Path
    coverage_path: Path
    source_directory: Path
    carried_count: int
    dropped_count: int


def _sources_prefix(version: str) -> str:
    return f"sources/{JURISDICTION}/{DOCUMENT_CLASS.value}/{version}/"


def _rehome(source_path: str | None) -> str | None:
    if source_path is None:
        return None
    prefix = _sources_prefix(SOURCE_VERSION)
    if not source_path.startswith(prefix):
        raise ValueError(f"source_path is outside {SOURCE_VERSION}: {source_path}")
    return _sources_prefix(VERSION) + source_path[len(prefix) :]


def _versioned_ids(record: ProvisionRecord, version: str) -> dict[str, str | None]:
    return {
        "id": deterministic_provision_id(record.citation_path, version),
        "parent_id": (
            deterministic_provision_id(record.parent_citation_path, version)
            if record.parent_citation_path
            else None
        ),
    }


def _path_only_ids(record: ProvisionRecord) -> dict[str, str | None]:
    return {
        "id": deterministic_provision_id(record.citation_path),
        "parent_id": (
            deterministic_provision_id(record.parent_citation_path)
            if record.parent_citation_path
            else None
        ),
    }


def is_dropped(citation_path: str) -> bool:
    return citation_path == DROPPED_ROOT or citation_path.startswith(f"{DROPPED_ROOT}/")


def carry_record(record: ProvisionRecord) -> ProvisionRecord:
    """Move one predecessor row into the successor, changing only its scope fields."""
    return replace(
        record,
        version=VERSION,
        source_path=_rehome(record.source_path),
        **_versioned_ids(record, VERSION),
    )


def carry_item(item: SourceInventoryItem) -> SourceInventoryItem:
    """Move one predecessor inventory item into the successor (source_path only)."""
    return replace(item, source_path=_rehome(item.source_path))


def build_scope(*, base: Path, source_base: Path) -> SuccessorScope:
    """Build the successor scope from the predecessor's artifacts."""
    source_store = CorpusArtifactStore(source_base)
    target_store = CorpusArtifactStore(base)
    source_directory = (
        source_store.root / "sources" / JURISDICTION / DOCUMENT_CLASS.value / SOURCE_VERSION
    )
    target_directory = target_store.root / "sources" / JURISDICTION / DOCUMENT_CLASS.value / VERSION
    inventory_path = target_store.inventory_path(JURISDICTION, DOCUMENT_CLASS, VERSION)
    provisions_path = target_store.provisions_path(JURISDICTION, DOCUMENT_CLASS, VERSION)
    coverage_path = target_store.coverage_path(JURISDICTION, DOCUMENT_CLASS, VERSION)
    for path in (inventory_path, provisions_path, coverage_path, target_directory):
        if path.exists() or path.is_symlink():
            raise ValueError(f"target artifact already exists: {path}")

    source_inventory_path = source_store.inventory_path(
        JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION
    )
    source_provisions_path = source_store.provisions_path(
        JURISDICTION, DOCUMENT_CLASS, SOURCE_VERSION
    )
    require_materialized(
        [source_inventory_path, source_provisions_path, source_directory], fetch=True
    )
    items = load_source_inventory(source_inventory_path)
    records = load_provisions(source_provisions_path)
    # The July recovery wrote path-only ids (deterministic_provision_id without a
    # version); the successor derives them from its own version, as every
    # successor of a recovery scope does.
    for record in records:
        if record.version != SOURCE_VERSION or _path_only_ids(record) != {
            "id": record.id,
            "parent_id": record.parent_id,
        }:
            raise ValueError(f"{record.citation_path}: ids are not path-only ids")

    dropped_records = [record for record in records if is_dropped(record.citation_path)]
    dropped_items = [item for item in items if is_dropped(item.citation_path)]
    if not (len(dropped_records) == len(dropped_items) == DROPPED_ROW_COUNT):
        raise ValueError("the MSA path does not hold the expected 1,354 rows and items")
    dropped_source = _sources_prefix(SOURCE_VERSION) + DROPPED_SOURCE
    for record in dropped_records:
        if record.source_path != dropped_source:
            raise ValueError(f"{record.citation_path}: not read from the whole-manual copy")
    for item in dropped_items:
        if item.source_path != dropped_source or item.sha256 != MANUAL_SHA256:
            raise ValueError(f"{item.citation_path}: not the whole 2020 Combined Manual PDF")

    successor_records = [carry_record(r) for r in records if not is_dropped(r.citation_path)]
    successor_items = [carry_item(i) for i in items if not is_dropped(i.citation_path)]
    kept = [r for r in records if not is_dropped(r.citation_path)]
    for old, new in zip(kept, successor_records, strict=True):
        if replace(new, **{field: getattr(old, field) for field in SCOPE_FIELDS}) != old:
            raise ValueError(f"{old.citation_path}: carried row changed beyond its scope fields")
    if any(
        is_dropped(r.citation_path) or r.parent_citation_path and is_dropped(r.parent_citation_path)
        for r in successor_records
    ):
        raise ValueError("a carried row still sits under the MSA path")

    coverage = compare_provision_coverage(
        tuple(successor_items),
        tuple(successor_records),
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS.value,
        version=VERSION,
    )
    if not coverage.complete:
        raise ValueError("successor scope does not have complete coverage")

    try:
        target_directory.mkdir(parents=True)
        for path in sorted(source_directory.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"source directory contains a symlink: {path}")
            destination = target_directory / path.relative_to(source_directory)
            if path.is_dir():
                destination.mkdir(parents=True, exist_ok=True)
                continue
            target_store.write_bytes(destination, path.read_bytes())
        target_store.write_inventory(inventory_path, successor_items)
        target_store.write_provisions(provisions_path, successor_records)
        target_store.write_json(coverage_path, coverage.to_mapping())
    except BaseException:
        shutil.rmtree(target_directory, ignore_errors=True)
        for path in (inventory_path, provisions_path, coverage_path):
            path.unlink(missing_ok=True)
        raise
    return SuccessorScope(
        inventory_path=inventory_path,
        provisions_path=provisions_path,
        coverage_path=coverage_path,
        source_directory=target_directory,
        carried_count=len(successor_records),
        dropped_count=len(dropped_records),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--source-base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args(argv)
    scope = build_scope(base=args.base, source_base=args.source_base)
    print(
        json.dumps(
            {
                "version": VERSION,
                "carried_rows": scope.carried_count,
                "dropped_rows": scope.dropped_count,
                "inventory": str(scope.inventory_path),
                "provisions": str(scope.provisions_path),
                "coverage": str(scope.coverage_path),
                "sources": str(scope.source_directory),
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
