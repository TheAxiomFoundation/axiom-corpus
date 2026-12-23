#!/usr/bin/env python3
"""Rebuild the sectioned Colorado regulation scope with the current 8 CCR 1403-1 edition.

``us-co/regulation/2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections``
carries the Colorado Child Care Assistance Program rules (8 CCR 1403-1) in
sections, but from Secretary of State ruleVersionId 11042 (effective
2023-08-14). From ruleVersionId 11133 on the rulebook is renumbered: §3.111 is
"LOW-INCOME CHILD CARE ELIGIBILITY" and Parent Fees moved to §3.124. The one
rulespec-us module that cites the rulebook encodes §3.111 H of the current
numbering, so its citation resolved to an unrelated section (or, on lines that
still select the consolidated scope, to the whole 2023 rulebook).

This successor replaces the 54 rows under ``us-co/regulation/8-ccr-1403-1``
(the bodyless root and 53 section rows of 11042) with the same adapter's
extraction of ruleVersionId 12754, the version the Secretary of State lists as
current (effective 2026-10-15; Permanent Rule, eDocket 2026-00298). The
extraction configuration is ``manifests/us-co-ccap-8-ccr-1403-1-rv12754.yaml``,
which is the 11042 manifest with only the source and edition fields changed.

The 12754 PDF is read from ``--source-pdf`` and must have the pinned SHA-256;
fetch it from the manifest's ``source_url`` or from the locked corpus object.
Every other row and inventory item of the predecessor is carried unchanged
except for the fields that name the scope (``version``, the version segment of
``source_path``, and the version-derived ``id``/``parent_id``). The source tree
is the predecessor's, file for file, plus the 12754 PDF and its provenance
record. The predecessor scope stays as it is: the 11042 edition remains
available there as history.
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore, sha256_bytes
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.documents import OfficialDocumentManifest, extract_official_documents
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import DocumentClass, ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import require_materialized
from axiom_corpus.corpus.supabase import deterministic_provision_id

JURISDICTION = "us-co"
DOCUMENT_CLASS = DocumentClass.REGULATION
SOURCE_VERSION = "2026-07-13-recovery-r2026-09-11-tanf-consolidated-r2026-09-27-ccap-sections"
VERSION = f"{SOURCE_VERSION}-r2026-12-09-ccap-rv12754"
MANIFEST = Path("manifests/us-co-ccap-8-ccr-1403-1-rv12754.yaml")
SOURCE_ID = "us-co-8-ccr-1403-1"
ROOT_CITATION_PATH = "us-co/regulation/8-ccr-1403-1"
REPLACED_ROW_COUNT = 54
RULE_VERSION_ID = "12754"
SOURCE_URL = "https://www.sos.state.co.us/CCR/GenerateRulePdf.do?ruleVersionId=12754&fileName=8%20CCR%201403-1"
SOURCE_SHA256 = "17eb0a744114d811501b45266a4b7b38f57e633b46366c2da79194c6a4c0b116"
SOURCE_SIZE = 718666
FETCHED_AT = "2026-12-09T04:39:10Z"
NEW_SOURCE = "2026-12-09-rv12754/official-documents/us-co-8-ccr-1403-1.pdf"
NEW_PROVENANCE = "2026-12-09-rv12754/provenance/us-co-8-ccr-1403-1.json"
SCOPE_FIELDS = ("version", "id", "parent_id", "source_path")


@dataclass(frozen=True)
class SuccessorScope:
    inventory_path: Path
    provisions_path: Path
    coverage_path: Path
    source_directory: Path
    carried_count: int
    replaced_count: int
    section_count: int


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


def _is_rulebook_path(path: str) -> bool:
    return path == ROOT_CITATION_PATH or path.startswith(f"{ROOT_CITATION_PATH}/")


def _replaced_block(citation_paths: list[str]) -> range:
    """Return the contiguous index range of the predecessor's 8 CCR 1403-1 rows."""
    indexes = [index for index, path in enumerate(citation_paths) if _is_rulebook_path(path)]
    if not indexes or citation_paths[indexes[0]] != ROOT_CITATION_PATH:
        raise ValueError("the predecessor has no 8 CCR 1403-1 root row")
    block = range(indexes[0], indexes[-1] + 1)
    if len(indexes) != len(block) or len(block) != REPLACED_ROW_COUNT:
        raise ValueError("8 CCR 1403-1 rows are not one contiguous block of the expected size")
    return block


def _extract_sections(
    manifest_path: Path, source_pdf: Path
) -> tuple[list[SourceInventoryItem], list[ProvisionRecord]]:
    """Run the official-documents adapter over the pinned 12754 bytes, offline."""
    manifest = yaml.safe_load(manifest_path.read_text())
    documents = manifest.get("documents") if isinstance(manifest, dict) else None
    if not isinstance(documents, list) or len(documents) != 1:
        raise ValueError(f"{manifest_path}: expected exactly one document")
    document = documents[0]
    if (
        document.get("source_id") != SOURCE_ID
        or document.get("citation_path") != ROOT_CITATION_PATH
        or document.get("source_url") != SOURCE_URL
        or str((document.get("metadata") or {}).get("rule_version_id")) != RULE_VERSION_ID
    ):
        raise ValueError(f"{manifest_path}: not the 8 CCR 1403-1 ruleVersionId 12754 document")
    with tempfile.TemporaryDirectory() as scratch:
        scratch_path = Path(scratch)
        local_manifest = scratch_path / "manifest.yaml"
        local_manifest.write_text(
            yaml.safe_dump(
                {
                    **manifest,
                    "documents": [{**document, "local_path": str(source_pdf.resolve())}],
                },
                allow_unicode=True,
                sort_keys=False,
            )
        )
        OfficialDocumentManifest.load(local_manifest).require_unique_sources()
        report = extract_official_documents(
            CorpusArtifactStore(scratch_path / "corpus"),
            manifest_path=local_manifest,
            version=VERSION,
            refuse_text_loss=False,  # its scope is signed
        )
        if not report.coverage.complete:
            raise ValueError("8 CCR 1403-1 extraction does not have complete coverage")
        items = load_source_inventory(report.inventory_path)
        records = load_provisions(report.provisions_path)

    source_path = _sources_prefix(VERSION) + NEW_SOURCE
    provenance_metadata = {
        "download_url": SOURCE_URL,
        "content_type": "application/pdf",
        "fetched_at": FETCHED_AT,
    }
    successor_metadata = {
        "successor_of_version": SOURCE_VERSION,
        "successor_of_citation_path": ROOT_CITATION_PATH,
        "superseded_rule_version_id": "11042",
    }
    rewritten_items = []
    for item in items:
        if item.sha256 != SOURCE_SHA256:
            raise ValueError(f"{item.citation_path}: extracted bytes are not the pinned PDF")
        rewritten_items.append(
            replace(
                item,
                source_path=source_path,
                metadata={**(item.metadata or {}), **provenance_metadata},
            )
        )
    rewritten_records = [
        replace(
            record,
            source_path=source_path,
            metadata={**(record.metadata or {}), **provenance_metadata, **successor_metadata},
            **_versioned_ids(record, VERSION),
        )
        for record in records
    ]
    return rewritten_items, rewritten_records


def provenance_record() -> dict[str, object]:
    return {
        "document_id": SOURCE_ID,
        "url": SOURCE_URL,
        "fetched_at": FETCHED_AT,
        "sha256": SOURCE_SHA256,
        "size": SOURCE_SIZE,
        "http": 200,
        "content_type": "application/pdf",
        "fetch_method": "pdf",
        "rule_version_id": RULE_VERSION_ID,
        "rule_effective_date": "2026-10-15",
        "rule_info_url": (
            "https://www.coloradosos.gov/CCR/DisplayRule.do?action=ruleinfo&ruleId=3397"
            "&deptID=26&agencyID=216&seriesNum=8%20CCR%201403-1"
        ),
        "confidence": "high",
    }


def build_scope(
    *,
    base: Path,
    source_base: Path,
    source_pdf: Path,
    manifest_path: Path = MANIFEST,
) -> SuccessorScope:
    """Build the successor scope from the predecessor's artifacts and the 12754 PDF."""
    pdf_bytes = source_pdf.read_bytes()
    if sha256_bytes(pdf_bytes) != SOURCE_SHA256 or len(pdf_bytes) != SOURCE_SIZE:
        raise ValueError(f"{source_pdf}: not the pinned ruleVersionId 12754 PDF")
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
    for record in records:
        if record.version != SOURCE_VERSION or _versioned_ids(record, SOURCE_VERSION) != {
            "id": record.id,
            "parent_id": record.parent_id,
        }:
            raise ValueError(f"{record.citation_path}: ids are not derived from its version")
    record_block = _replaced_block([record.citation_path for record in records])
    item_block = _replaced_block([item.citation_path for item in items])
    if record_block != item_block:
        raise ValueError("inventory and provisions place 8 CCR 1403-1 differently")

    new_items, new_records = _extract_sections(manifest_path, source_pdf)
    successor_items = [
        *(carry_item(item) for item in items[: item_block.start]),
        *new_items,
        *(carry_item(item) for item in items[item_block.stop :]),
    ]
    successor_records = [
        *(carry_record(record) for record in records[: record_block.start]),
        *new_records,
        *(carry_record(record) for record in records[record_block.stop :]),
    ]
    carried = list(
        zip(
            [*records[: record_block.start], *records[record_block.stop :]],
            [
                *successor_records[: record_block.start],
                *successor_records[record_block.start + len(new_records) :],
            ],
            strict=True,
        )
    )
    for old, new in carried:
        if replace(new, **{field: getattr(old, field) for field in SCOPE_FIELDS}) != old:
            raise ValueError(f"{old.citation_path}: carried row changed beyond its scope fields")
    paths = [record.citation_path for record in successor_records]
    if len(paths) != len(set(paths)):
        raise ValueError("successor scope has duplicate citation paths")

    coverage = compare_provision_coverage(
        tuple(successor_items),
        tuple(successor_records),
        jurisdiction=JURISDICTION,
        document_class=DOCUMENT_CLASS.value,
        version=VERSION,
    )
    if not coverage.complete:
        raise ValueError("8 CCR 1403-1 successor scope does not have complete coverage")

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
        target_store.write_bytes(target_directory / NEW_SOURCE, pdf_bytes)
        target_store.write_json(target_directory / NEW_PROVENANCE, provenance_record())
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
        carried_count=len(carried),
        replaced_count=len(record_block),
        section_count=sum(1 for record in new_records if record.kind == "section"),
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--source-base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--source-pdf", type=Path, required=True)
    args = parser.parse_args(argv)
    scope = build_scope(
        base=args.base,
        source_base=args.source_base,
        source_pdf=args.source_pdf,
        manifest_path=args.manifest,
    )
    print(
        json.dumps(
            {
                "version": VERSION,
                "carried_rows": scope.carried_count,
                "replaced_rows": scope.replaced_count,
                "sections": scope.section_count,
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
