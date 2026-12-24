#!/usr/bin/env python3
"""Take the sections that ``us_usc_119_162`` stores again out of the older scopes that hold them.

Run from the repository root. The script fetches the locked predecessors first:

    python -m scripts.repro.us_statute_scopes_without_119_162 --scope <version>

A release refuses the same citation in two scopes, and nobody rewrites a released scope. So each
older scope gets a successor without those sections: every row of a section goes, a path that the
current law no longer has included. Every other row stays as it is, in its order. Only the
scope's version, and the ids and source paths made from it, change. Source files are copied byte
for byte, without those that only the rows left out name.

Two older scopes hold nothing else. They get no successor; a release leaves them out whole:
``EMPTIED`` names them. The script neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_usc_119_162 import SCOPES as CURRENT

REVISION = "r2026-12-23-without-119-162"
SECTIONS = frozenset(
    f"us/statute/{title}/{section}"
    for title, (_, sections) in CURRENT.items()
    for section in sections.split()
)
# The rows that each older scope loses, by section.
SCOPES: dict[str, dict[str, int]] = {
    "2026-06-26-medicaid-title-42-r2026-07-15-self-contained-r2026-07-15-self-contained-r2026-07-17-dedup": {
        "us/statute/42/1396a": 29,
        "us/statute/42/1396d": 46,
    },
    "2026-07-13-recovery-r2026-07-15-self-contained-r2026-07-17-dedup": {
        "us/statute/26/62": 53,
    },
    "2026-07-16-hr6644-dependencies-current-law-title-12": {
        "us/statute/12/1715l": 1,
    },
    "2026-07-17-hr6644-dependency-closure-title-12-title-12-r2026-07-18-dedup": {
        "us/statute/12/1712a": 10,
        "us/statute/12/1713": 37,
    },
    "2026-07-17-hr6644-dependency-closure-title-42-title-42-r2026-07-18-dedup": {
        "us/statute/42/12705": 38,
        "us/statute/42/12745": 13,
        "us/statute/42/12747": 18,
        "us/statute/42/5306": 29,
    },
    "2026-07-19-rulespec-title-42-consolidated": {
        "us/statute/42/1437a": 34,
        "us/statute/42/1437f": 120,
        "us/statute/42/1485": 81,
        "us/statute/42/1490a": 13,
        "us/statute/42/5302": 30,
    },
    "2026-08-03-rulespec-title-26-current-union": {
        "us/statute/26/165": 100,
        "us/statute/26/63": 62,
    },
}
EMPTIED: dict[str, int] = {
    "2026-06-29-pl-119-21-medicaid-community-engagement-r2026-07-15-self-contained-r2026-11-26-line-structure": 12,
    "2026-07-15-hr6644-current-law-r2026-07-19-expression-date": 39,
}


def _require(condition: bool, message: str) -> None:
    """Keep integrity checks active when Python runs with optimization enabled."""
    if not condition:
        raise ValueError(message)


def section_of(path: str) -> str | None:
    """The section stored again that a citation path belongs to, if any."""
    section = "/".join(path.split("/")[:4])
    return section if section in SECTIONS else None


def _moved_id(stored: str, path: str, old: str, new: str) -> str:
    """The id in the new version. Some readers made ids that name no version."""
    if stored == deterministic_provision_id(path):
        return stored
    _require(stored == deterministic_provision_id(path, old), f"row has another id: {path}")
    return deterministic_provision_id(path, new)


def _move_sources(value: dict[str, Any], old: str, new: str) -> dict[str, Any]:
    """The row or item with every path below the old scope's sources in the new scope."""
    moved = dict(value)
    if value.get("source_path") is not None:
        _require(value["source_path"].startswith(old), f"another source: {value['citation_path']}")
        moved["source_path"] = new + value["source_path"].removeprefix(old)
    if isinstance(value.get("metadata"), dict):
        moved["metadata"] = {
            key: new + entry.removeprefix(old)
            if isinstance(entry, str) and entry.startswith(old)
            else entry
            for key, entry in value["metadata"].items()
        }
    return moved


def build(
    version: str,
    *,
    base: Path = Path("data/corpus"),
    lock_dir: Path = Path(".axiom/corpus-locks"),
    revision: str = REVISION,
    goes: Callable[[str], bool] = lambda path: section_of(path) is not None,
    left_out: int | None = None,
) -> dict[str, Any]:
    """Write one successor scope and return its report.

    Another cut than this script's names its own ``revision``, says with ``goes`` which paths the
    successor loses, and declares with ``left_out`` how many rows that is.
    """
    new = f"{version}-{revision}"
    store = CorpusArtifactStore(base)
    path = lock_dir / "us/statute" / f"{version}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    _require(lock.scope == ("us", "statute", version), "predecessor lock scope differs")
    locked = {Path(entry.path).relative_to("data/corpus").as_posix(): entry for entry in lock.files}
    ensure_corpus_paths([(base / relative).absolute() for relative in locked])
    for relative, entry in locked.items():
        _require(
            hashlib.sha256((base / relative).read_bytes()).hexdigest() == entry.sha256,
            f"locked file differs: {relative}",
        )
    old_prefix, new_prefix = (f"sources/us/statute/{name}/" for name in (version, new))
    outputs = [
        store.provisions_path("us", "statute", new),
        store.inventory_path("us", "statute", new),
        store.coverage_path("us", "statute", new),
    ]
    _require(
        not any(output.exists() for output in [*outputs, base / new_prefix]),
        f"successor output already exists: {new}",
    )
    text = store.provisions_path("us", "statute", version).read_text("utf-8")
    stored = [json.loads(line) for line in text.splitlines()]
    inventory = json.loads(store.inventory_path("us", "statute", version).read_text("utf-8"))

    kept = [row for row in stored if not goes(row["citation_path"])]
    items = [item for item in inventory["items"] if not goes(item["citation_path"])]
    lost: dict[str, int] = {}
    for row in stored:
        if goes(row["citation_path"]):
            section = "/".join(row["citation_path"].split("/")[:4])
            lost[section] = lost.get(section, 0) + 1
    _require(
        lost == SCOPES[version] if left_out is None else sum(lost.values()) == left_out,
        f"other rows are left out than declared: {lost}",
    )
    parents = {row.get("parent_citation_path") for row in kept} - {None}
    _require(
        not any(goes(parent) for parent in parents if parent is not None),
        "a row that stays has a parent that goes",
    )

    rows = []
    for row in kept:
        moved = _move_sources(row, old_prefix, new_prefix) | {"version": new}
        moved["id"] = _moved_id(row["id"], row["citation_path"], version, new)
        if row.get("parent_id") is not None:
            moved["parent_id"] = _moved_id(
                row["parent_id"], row["parent_citation_path"], version, new
            )
        rows.append(moved)
    moved_items = [_move_sources(item, old_prefix, new_prefix) for item in items]
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in moved_items],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "us",
        "statute",
        new,
    )
    _require(report.complete, f"successor coverage incomplete: {report.to_mapping()}")

    named = {row.get("source_path") for row in kept} | {item.get("source_path") for item in items}
    gone = {row.get("source_path") for row in stored} - named
    sources = [name for name in locked if name.startswith(old_prefix) and name not in gone]
    for relative in sources:
        target = base / new_prefix / relative.removeprefix(old_prefix)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / relative, target)
        _require(
            hashlib.sha256(target.read_bytes()).hexdigest() == locked[relative].sha256,
            f"copied source differs: {target}",
        )
    digest = store.write_text(
        outputs[0], "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    store.write_json(outputs[1], {**inventory, "items": moved_items})
    store.write_json(outputs[2], report.to_mapping())
    return {
        "scope": f"us/statute/{new}",
        "rows": len(rows),
        "left_out": sum(lost.values()),
        "sources": len(sources),
        "sources_left_out": len(gone),
        "provisions_sha256": digest,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", action="append", choices=sorted(SCOPES))
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for version in SCOPES:
        if options.scope is None or version in options.scope:
            report = build(version, base=options.base, lock_dir=options.lock_dir)
            print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
