#!/usr/bin/env python3
"""Consolidate overlapping immutable scopes into one collision-free scope."""

from __future__ import annotations

import argparse
import shutil
from collections.abc import Iterable
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.io import load_provisions, load_source_inventory
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import cli_repo, require_materialized
from axiom_corpus.corpus.successors import (
    canonical_scope_key,
    guard_scope_artifacts,
    tracked_base_scopes,
)
from axiom_corpus.corpus.supabase import deterministic_provision_id

# The tracked selectors are the only record of which scopes are bases.
DEFAULT_RELEASES_DIR = Path(__file__).resolve().parents[1] / "manifests" / "releases"


def _refuse_base_scopes(
    *,
    jurisdiction: str,
    document_class: str,
    versions: tuple[str, ...],
    releases_dir: Path | None,
) -> None:
    """Refuse every named scope that a tracked selector of ``releases_dir`` marks as a base.

    A base scope is carried into every successor unchanged, so this script
    neither reads one as a source nor writes one as its target.

    Named scopes must be spelled as a selector spells them, so the comparison
    is exact. A spelling such as ``v `` or ``V``, which names the files of
    ``v`` (``successors.canonical_scope_key``), raises before the tracked
    selectors are read.
    """
    keys = [canonical_scope_key(jurisdiction, document_class, version) for version in versions]
    bases = tracked_base_scopes(DEFAULT_RELEASES_DIR if releases_dir is None else releases_dir)
    refused = sorted({"/".join(key) for key in keys if key in bases})
    if refused:
        raise ValueError(
            "base scopes are carried unchanged and cannot be consolidated: " + ", ".join(refused)
        )


def _rewritten_source_path(
    value: str | None,
    *,
    jurisdiction: str,
    document_class: str,
    source_version: str,
    target_version: str,
    incumbent: bool = False,
) -> str | None:
    """Rewrite a source path into the target scope.

    An incumbent source keeps its path relative to its scope's source root, so
    a row that moves into the target keeps the relative source path that
    attestation carry compares (``successor_source_path_moved``). Any other
    source is placed under ``<target>/<source_version>/``.
    """
    if value is None:
        return None
    source_prefix = f"sources/{jurisdiction}/{document_class}/{source_version}/"
    if not value.startswith(source_prefix):
        raise ValueError(f"source_path is outside source scope {source_version}: {value}")
    relative = value[len(source_prefix) :]
    if incumbent:
        return f"sources/{jurisdiction}/{document_class}/{target_version}/{relative}"
    return f"sources/{jurisdiction}/{document_class}/{target_version}/{source_version}/{relative}"


def _stage_source_trees(
    staged_sources: Path,
    source_directories: list[tuple[str, Path]],
    incumbents: frozenset[str],
) -> None:
    """Copy each source tree into ``staged_sources``: incumbents at the root, others nested.

    Incumbent trees merge at the target root. A file that two incumbents both
    hold must have the same bytes, because one path cannot name two
    documents. A nested source's folder must not be an entry an incumbent
    tree already holds at the root.
    """
    for source_version, source_directory in source_directories:
        if source_version not in incumbents:
            continue
        for path in sorted(source_directory.rglob("*")):
            relative = path.relative_to(source_directory)
            target = staged_sources / relative
            if path.is_symlink():
                raise ValueError(
                    f"incumbent source holds a symbolic link at {relative.as_posix()}"
                )
            if path.is_dir() != target.is_dir() and target.exists():
                raise ValueError(
                    f"incumbent sources hold a file and a folder at {relative.as_posix()}"
                )
            if path.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            if target.exists():
                if target.read_bytes() != path.read_bytes():
                    raise ValueError(
                        f"incumbent sources hold different bytes at {relative.as_posix()}"
                    )
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    for source_version, source_directory in source_directories:
        if source_version in incumbents:
            continue
        destination = staged_sources / source_version
        if destination.exists():
            raise ValueError(
                f"an incumbent source tree already holds {source_version} at the target root"
            )
        shutil.copytree(source_directory, destination)


def _portable_metadata(metadata: dict[str, Any] | None) -> dict[str, Any] | None:
    if metadata is None:
        return None
    portable = dict(metadata)
    download_url = portable.get("download_url")
    if isinstance(download_url, str) and download_url.startswith("file://"):
        portable.pop("download_url")
    return portable or None


_DUPLICATE_IGNORED_FIELDS = {
    "body",
    "expression_date",
    "id",
    "metadata",
    "parent_id",
    "source_as_of",
    "source_document_id",
    "source_format",
    "source_id",
    "source_path",
    "source_url",
    "version",
}


def _semantic_record(record: ProvisionRecord) -> dict[str, Any]:
    return {
        key: value
        for key, value in record.to_mapping().items()
        if key not in _DUPLICATE_IGNORED_FIELDS
    }


def _is_structural_duplicate(first: ProvisionRecord, other: ProvisionRecord) -> bool:
    return (
        not (first.body or "").strip()
        and not (other.body or "").strip()
        and _semantic_record(first) == _semantic_record(other)
    )


def _remove_artifact(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    elif path.exists() or path.is_symlink():
        path.unlink()


def consolidate_release_scopes(
    *,
    base: Path,
    jurisdiction: str,
    document_class: str,
    source_versions: tuple[str, ...],
    target_version: str,
    preferred_duplicate_versions: dict[str, str] | None = None,
    preferred_duplicate_version: str | None = None,
    shadowed_block_versions: dict[str, str] | None = None,
    included_citations_by_version: dict[str, frozenset[str]] | None = None,
    releases_dir: Path | None = None,
    holders_of: Iterable[Path] = (),
    incumbent_versions: Iterable[str] = (),
) -> tuple[Path, ...]:
    """Create one immutable scope from ordered sources, deduping empty containers.

    A source version absent from ``included_citations_by_version`` contributes
    its complete scope. A source version present in the mapping contributes
    only the explicitly listed citations. This supports narrow successor
    overlays without importing unrelated historical provisions.

    Each source version in ``incumbent_versions`` keeps its source tree at the
    target root, so its rows keep their relative source paths; name there the
    sources that the base release selects. Every other source is nested under
    ``<target>/<source_version>/``.

    A source or target scope that a selector under ``releases_dir`` marks as a
    base (``layer: base``) is refused before any scope artifact is fetched,
    read or written (the selectors are read first). ``None`` means the
    ``manifests/releases`` of the checkout this script belongs to. ``main()``
    passes the ``manifests/releases`` of the checkout ``resolver.cli_repo``
    finds from ``--base``, so a run on another checkout's corpus reads that
    checkout's selectors. A base is known here only once a tracked selector
    marks it, so a selector that adds a base must be committed before this
    script runs on that scope.

    It also reads the selectors committed at HEAD of the checkouts that
    physically hold its source and target artifact paths, of each checkout
    the resolver recognises that holds a link on those paths as spelled
    through ``base``, and of the checkouts holding each path in
    ``holders_of`` (``main()`` passes the working directory), and refuses a
    base of theirs the same way. Before any scope artifact is fetched it raises
    ``ValueError`` for a link at a checkout's guarded place that leads into
    no checkout and for an artifact path that does not resolve to a path
    ending in its own artifact kind, jurisdiction, document class and version
    (``successors.guard_scope_artifacts``). A checkout it does not read is
    one of the threat model's stated limits (2, 11 and 15). It writes only a
    new version, so it compares no base's path with the target it creates
    (stated limit 18).
    """
    if not source_versions:
        raise ValueError("at least one source version is required")
    if len(source_versions) != len(set(source_versions)):
        raise ValueError("source versions must be unique")
    if target_version in source_versions:
        raise ValueError("target version must differ from source versions")
    incumbents = frozenset(incumbent_versions)
    unknown_incumbents = sorted(incumbents - set(source_versions))
    if unknown_incumbents:
        raise ValueError(f"incumbent versions must be source versions: {unknown_incumbents}")
    preferences = dict(preferred_duplicate_versions or {})
    shadowing = dict(shadowed_block_versions or {})
    included = dict(included_citations_by_version or {})
    unknown_included_versions = sorted(set(included) - set(source_versions))
    if unknown_included_versions:
        raise ValueError(
            "included citation versions must be source versions: "
            f"{unknown_included_versions}"
        )
    empty_included_versions = sorted(
        source_version for source_version, citations in included.items() if not citations
    )
    if empty_included_versions:
        raise ValueError(
            "included citation sets must not be empty: " f"{empty_included_versions}"
        )
    preference_versions = set(preferences.values())
    if preferred_duplicate_version is not None:
        preference_versions.add(preferred_duplicate_version)
    unknown_preference_versions = sorted(preference_versions - set(source_versions))
    if unknown_preference_versions:
        raise ValueError(
            "preferred duplicate versions must be source versions: "
            f"{unknown_preference_versions}"
        )
    unknown_shadow_versions = sorted(
        (set(shadowing) | set(shadowing.values())) - set(source_versions)
    )
    if unknown_shadow_versions:
        raise ValueError(
            "shadowed block versions must be source versions: "
            f"{unknown_shadow_versions}"
        )
    if any(source == successor for source, successor in shadowing.items()):
        raise ValueError("shadowed block source and successor versions must differ")
    _refuse_base_scopes(
        jurisdiction=jurisdiction,
        document_class=document_class,
        versions=(*source_versions, target_version),
        releases_dir=releases_dir,
    )

    store = CorpusArtifactStore(base)
    target_inventory_path = store.inventory_path(jurisdiction, document_class, target_version)
    target_provisions_path = store.provisions_path(jurisdiction, document_class, target_version)
    target_coverage_path = store.coverage_path(jurisdiction, document_class, target_version)
    target_sources = store.root / "sources" / jurisdiction / document_class / target_version
    # Before the existing-target check and the fetch: a run through a link
    # into another checkout reads that checkout's bases first.
    guarded = [
        path
        for source_version in source_versions
        for path in (
            store.inventory_path(jurisdiction, document_class, source_version),
            store.provisions_path(jurisdiction, document_class, source_version),
            store.root / "sources" / jurisdiction / document_class / source_version,
        )
    ]
    guarded += [target_inventory_path, target_provisions_path, target_sources, target_coverage_path]
    for holder_releases in guard_scope_artifacts(
        guarded,
        releases_dir=DEFAULT_RELEASES_DIR if releases_dir is None else releases_dir,
        holders_of=holders_of,
    ):
        _refuse_base_scopes(
            jurisdiction=jurisdiction,
            document_class=document_class,
            versions=(*source_versions, target_version),
            releases_dir=holder_releases,
        )
    for path in (
        target_inventory_path,
        target_provisions_path,
        target_coverage_path,
        target_sources,
    ):
        if path.exists() or path.is_symlink():
            raise ValueError(f"target artifact already exists: {path}")

    inventory_candidates: dict[str, list[tuple[str, SourceInventoryItem]]] = {}
    provision_candidates: dict[str, list[tuple[str, ProvisionRecord]]] = {}
    source_directories: list[tuple[str, Path]] = []
    for source_version in source_versions:
        inventory_path = store.inventory_path(jurisdiction, document_class, source_version)
        provisions_path = store.provisions_path(jurisdiction, document_class, source_version)
        source_directory = store.root / "sources" / jurisdiction / document_class / source_version
        # Corpus bytes may live outside git: fetch the whole constituent scope
        # before listing its sources (docs/corpus-storage.md).
        require_materialized([inventory_path, provisions_path, source_directory], fetch=True)
        for path in (inventory_path, provisions_path):
            if not path.is_file() or path.is_symlink():
                raise ValueError(f"source artifact is not a regular file: {path}")
        if not source_directory.is_dir() or source_directory.is_symlink():
            raise ValueError(f"source directory is not regular: {source_directory}")
        if any(path.is_symlink() for path in source_directory.rglob("*")):
            raise ValueError(f"source directory contains a symlink: {source_directory}")
        source_directories.append((source_version, source_directory))

        source_inventory = load_source_inventory(inventory_path)
        source_provisions = load_provisions(provisions_path)
        selected_citations = included.get(source_version)
        if selected_citations is not None:
            inventory_citations = {item.citation_path for item in source_inventory}
            provision_citations = {record.citation_path for record in source_provisions}
            missing_inventory = sorted(selected_citations - inventory_citations)
            missing_provisions = sorted(selected_citations - provision_citations)
            if missing_inventory or missing_provisions:
                raise ValueError(
                    f"included citations are absent from {source_version}; "
                    f"missing_inventory={missing_inventory}, "
                    f"missing_provisions={missing_provisions}"
                )

        for item in source_inventory:
            if selected_citations is not None and item.citation_path not in selected_citations:
                continue
            rewritten = replace(
                item,
                metadata=_portable_metadata(item.metadata),
                source_path=_rewritten_source_path(
                    item.source_path,
                    jurisdiction=jurisdiction,
                    document_class=document_class,
                    source_version=source_version,
                    target_version=target_version,
                    incumbent=source_version in incumbents,
                ),
            )
            inventory_candidates.setdefault(item.citation_path, []).append(
                (source_version, rewritten)
            )

        for record in source_provisions:
            if selected_citations is not None and record.citation_path not in selected_citations:
                continue
            rewritten = replace(
                record,
                version=target_version,
                id=deterministic_provision_id(record.citation_path, target_version),
                parent_id=(
                    deterministic_provision_id(record.parent_citation_path, target_version)
                    if record.parent_citation_path
                    else None
                ),
                metadata=_portable_metadata(record.metadata),
                source_path=_rewritten_source_path(
                    record.source_path,
                    jurisdiction=jurisdiction,
                    document_class=document_class,
                    source_version=source_version,
                    target_version=target_version,
                    incumbent=source_version in incumbents,
                ),
            )
            provision_candidates.setdefault(record.citation_path, []).append(
                (source_version, rewritten)
            )

    citations_by_version = {
        source_version: {
            citation_path
            for citation_path, candidates in provision_candidates.items()
            if any(version == source_version for version, _record in candidates)
        }
        for source_version in source_versions
    }
    for citation_path in tuple(provision_candidates):
        retained = [
            (source_version, record)
            for source_version, record in provision_candidates[citation_path]
            if not (
                source_version in shadowing
                and record.kind == "block"
                and record.parent_citation_path
                in citations_by_version[shadowing[source_version]]
            )
        ]
        retained_versions = {source_version for source_version, _record in retained}
        if retained:
            provision_candidates[citation_path] = retained
            inventory_candidates[citation_path] = [
                (source_version, item)
                for source_version, item in inventory_candidates[citation_path]
                if source_version in retained_versions
            ]
        else:
            del provision_candidates[citation_path]
            del inventory_candidates[citation_path]

    if set(inventory_candidates) != set(provision_candidates):
        missing = sorted(set(provision_candidates) - set(inventory_candidates))
        extra = sorted(set(inventory_candidates) - set(provision_candidates))
        raise ValueError(f"inventory/provision mismatch; missing={missing}, extra={extra}")

    inventory_by_citation: dict[str, SourceInventoryItem] = {}
    provisions_by_citation: dict[str, ProvisionRecord] = {}
    used_preferences: set[str] = set()
    for citation_path, candidates in provision_candidates.items():
        explicit_preferred_version = preferences.get(citation_path)
        preferred_version = explicit_preferred_version
        if len(candidates) > 1:
            preferred_version = preferred_version or preferred_duplicate_version
            first = candidates[0][1]
            equivalent = all(
                _is_structural_duplicate(first, candidate) for _, candidate in candidates[1:]
            )
            if not equivalent and preferred_version is None:
                raise ValueError(
                    "conflicting duplicate citation_path requires an explicit preferred "
                    f"source version: {citation_path}"
                )
            if explicit_preferred_version is not None:
                used_preferences.add(citation_path)
        selected_version = preferred_version or candidates[0][0]
        selected = next(
            (record for version, record in candidates if version == selected_version),
            None,
        )
        if selected is None:
            raise ValueError(
                f"preferred source version {selected_version} does not carry {citation_path}"
            )
        inventory_item = next(
            (
                item
                for version, item in inventory_candidates[citation_path]
                if version == selected_version
            ),
            None,
        )
        if inventory_item is None:
            raise ValueError(
                f"preferred inventory source version {selected_version} does not carry {citation_path}"
            )
        provisions_by_citation[citation_path] = selected
        inventory_by_citation[citation_path] = inventory_item

    unused_preferences = sorted(set(preferences) - used_preferences)
    if unused_preferences:
        raise ValueError(f"preferred duplicate citations were not duplicated: {unused_preferences}")

    inventory = tuple(inventory_by_citation.values())
    provisions = tuple(provisions_by_citation.values())
    coverage = compare_provision_coverage(
        inventory,
        provisions,
        jurisdiction,
        document_class,
        target_version,
    )
    if not coverage.complete:
        raise ValueError("consolidated scope does not have complete coverage")

    targets = (
        target_sources,
        target_inventory_path,
        target_provisions_path,
        target_coverage_path,
    )
    with TemporaryDirectory(prefix=".consolidate-", dir=store.root) as temporary:
        staging_store = CorpusArtifactStore(Path(temporary))
        staged_sources = (
            staging_store.root / "sources" / jurisdiction / document_class / target_version
        )
        staged_sources.mkdir(parents=True)
        _stage_source_trees(staged_sources, source_directories, incumbents)
        staged_inventory = staging_store.inventory_path(
            jurisdiction, document_class, target_version
        )
        staged_provisions = staging_store.provisions_path(
            jurisdiction, document_class, target_version
        )
        staged_coverage = staging_store.coverage_path(
            jurisdiction, document_class, target_version
        )
        staging_store.write_inventory(staged_inventory, inventory)
        staging_store.write_provisions(staged_provisions, provisions)
        staging_store.write_json(staged_coverage, coverage.to_mapping())
        staged = (staged_sources, staged_inventory, staged_provisions, staged_coverage)
        committed: list[Path] = []
        try:
            for staged_path, target_path in zip(staged, targets, strict=True):
                target_path.parent.mkdir(parents=True, exist_ok=True)
                staged_path.replace(target_path)
                committed.append(target_path)
        except Exception:
            for target_path in reversed(committed):
                _remove_artifact(target_path)
            raise
    return (
        target_sources,
        target_inventory_path,
        target_provisions_path,
        target_coverage_path,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--jurisdiction", required=True)
    parser.add_argument("--document-class", required=True)
    parser.add_argument("--source-version", action="append", required=True)
    parser.add_argument("--target-version", required=True)
    parser.add_argument(
        "--prefer-duplicate-carrier",
        action="append",
        default=[],
        metavar="CITATION_PATH=SOURCE_VERSION",
    )
    parser.add_argument(
        "--prefer-all-duplicates-from",
        metavar="SOURCE_VERSION",
    )
    parser.add_argument(
        "--drop-shadowed-block",
        action="append",
        default=[],
        metavar="SOURCE_VERSION=SUCCESSOR_VERSION",
    )
    parser.add_argument(
        "--include-citation-from",
        action="append",
        default=[],
        metavar="SOURCE_VERSION=CITATION_PATH",
        help=(
            "Restrict the named source version to explicit citations; repeat "
            "for every citation retained from that version."
        ),
    )
    parser.add_argument(
        "--incumbent",
        action="append",
        default=[],
        metavar="SOURCE_VERSION",
        help=(
            "Keep this source's tree at the target root, so its rows keep their relative "
            "source paths. Name every source that the base release selects."
        ),
    )
    args = parser.parse_args()
    preferences: dict[str, str] = {}
    for raw in args.prefer_duplicate_carrier:
        citation_path, separator, source_version = raw.partition("=")
        if not separator or not citation_path or not source_version:
            parser.error("--prefer-duplicate-carrier must be CITATION_PATH=SOURCE_VERSION")
        if citation_path in preferences:
            parser.error(f"duplicate preferred carrier for {citation_path}")
        preferences[citation_path] = source_version
    shadowing: dict[str, str] = {}
    for raw in args.drop_shadowed_block:
        source_version, separator, successor_version = raw.partition("=")
        if not separator or not source_version or not successor_version:
            parser.error("--drop-shadowed-block must be SOURCE_VERSION=SUCCESSOR_VERSION")
        if source_version in shadowing:
            parser.error(f"duplicate shadowed block source version {source_version}")
        shadowing[source_version] = successor_version
    included_citations: dict[str, set[str]] = {}
    for raw in args.include_citation_from:
        source_version, separator, citation_path = raw.partition("=")
        if not separator or not source_version or not citation_path:
            parser.error("--include-citation-from must be SOURCE_VERSION=CITATION_PATH")
        citations = included_citations.setdefault(source_version, set())
        if citation_path in citations:
            parser.error(
                f"duplicate included citation for {source_version}: {citation_path}"
            )
        citations.add(citation_path)
    repo = cli_repo(args)
    if repo is None:
        parser.error(
            "neither --base nor the working directory is in an axiom-corpus checkout, so no "
            "tracked selectors say which scopes are bases"
        )
    generated = consolidate_release_scopes(
        base=args.base,
        jurisdiction=args.jurisdiction,
        document_class=args.document_class,
        source_versions=tuple(args.source_version),
        target_version=args.target_version,
        preferred_duplicate_versions=preferences,
        preferred_duplicate_version=args.prefer_all_duplicates_from,
        shadowed_block_versions=shadowing,
        included_citations_by_version={
            source_version: frozenset(citations)
            for source_version, citations in included_citations.items()
        },
        releases_dir=repo / "manifests" / "releases",
        holders_of=(Path.cwd(),),
        incumbent_versions=tuple(args.incumbent),
    )
    for path in generated:
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
