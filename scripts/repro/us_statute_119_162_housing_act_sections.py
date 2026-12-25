#!/usr/bin/env python3
"""Cut 38 housing and banking sections out of the U.S. Code scopes of ``us_usc_119_162``.

Run from the repository root. The script fetches the locked scopes first:

    python -m scripts.repro.us_statute_119_162_housing_act_sections --title 12 --title 42

rulespec-us cites these sections, and its releases held them as text from a bill comparison. The
whole scopes hold 14 more sections of titles 12 and 42, which other scopes of the release hold too,
and a release refuses the same citation in two scopes. So each title gets a scope with these
sections alone: the section's row and every row below it, in their order. Only the scope's version,
and the ids and source paths made from it, change. The House's file is copied byte for byte.

42 U.S.C. 1437a is left out: ``2026-07-19-rulespec-title-42-consolidated`` holds it. The script
neither signs nor locks nor uploads its output.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_statute_scopes_without_119_162 import _move_sources, _moved_id, _require

STORED = "2026-12-23-usc-119-162-title-{}"
CUT = "2026-12-25-usc-119-162-title-{}-housing-act-sections"
# The sections of each title and the rows that they have.
SCOPES: dict[str, tuple[str, int]] = {
    "12": (
        "1463 1701x 1703 1708 1761b 1820 1823 1831f 1852 3332 3338 3342 3350 3702",
        1117,
    ),
    "42": (
        "1437u 1472 1474 1490r 3535 3547 5304 5305 5402 5403 5408 11313 11373 12704 12724 12742 "
        "12748 12750 12753 12755 12756 12771 12785 12838",
        1058,
    ),
}


def build(
    title: str,
    *,
    base: Path = Path("data/corpus"),
    out: Path | None = None,
    lock_dir: Path = Path(".axiom/corpus-locks"),
) -> dict[str, Any]:
    """Read one title's locked scope in ``base``, write its cut to ``out`` and return a report."""
    old, new = STORED.format(title), CUT.format(title)
    names, expected = SCOPES[title]
    sections = [f"us/statute/{title}/{section}" for section in names.split()]
    wanted = frozenset(sections)
    lock_path = lock_dir / "us/statute" / f"{old}.json"
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    _require(lock.scope == ("us", "statute", old), "stored lock scope differs")
    locked = {Path(entry.path).relative_to("data/corpus").as_posix(): entry for entry in lock.files}
    ensure_corpus_paths([(base / relative).absolute() for relative in locked])
    for relative, entry in locked.items():
        _require(
            hashlib.sha256((base / relative).read_bytes()).hexdigest() == entry.sha256,
            f"locked file differs: {relative}",
        )
    store, target = CorpusArtifactStore(base), CorpusArtifactStore(out or base)
    old_prefix, new_prefix = (f"sources/us/statute/{name}/" for name in (old, new))
    outputs = [
        target.provisions_path("us", "statute", new),
        target.inventory_path("us", "statute", new),
        target.coverage_path("us", "statute", new),
    ]
    _require(
        not any(output.exists() for output in [*outputs, target.root / new_prefix]),
        f"output already exists: {new}",
    )
    text = store.provisions_path("us", "statute", old).read_text("utf-8")
    stored = [json.loads(line) for line in text.splitlines()]
    inventory = json.loads(store.inventory_path("us", "statute", old).read_text("utf-8"))

    def cut(entry: dict[str, Any]) -> bool:
        return "/".join(entry["citation_path"].split("/")[:4]) in wanted

    kept = [row for row in stored if cut(row)]
    items = [item for item in inventory["items"] if cut(item)]
    paths = {row["citation_path"] for row in kept}
    _require(len(kept) == len(paths) == expected, f"{len(kept)} rows instead of {expected}")
    # A scope may name no parent that it doesn't hold. The stored sections already name none:
    # their metadata keeps the title's path. So the title's row, which another scope has, stays out.
    roots = [row for row in kept if row.get("parent_citation_path") is None]
    _require(
        sorted(row["citation_path"] for row in roots) == sorted(sections)
        and all(row["metadata"]["self_contained_root"] is True for row in roots),
        "a section has no row, or its row isn't a root",
    )
    _require(
        all(row["parent_citation_path"] in paths for row in kept if row not in roots),
        "a row has a parent outside the cut",
    )

    rows = []
    for row in kept:
        moved = _move_sources(row, old_prefix, new_prefix) | {"version": new}
        moved["id"] = _moved_id(row["id"], row["citation_path"], old, new)
        if row.get("parent_id") is not None:
            moved["parent_id"] = _moved_id(row["parent_id"], row["parent_citation_path"], old, new)
        rows.append(moved)
    moved_items = [_move_sources(item, old_prefix, new_prefix) for item in items]
    report = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in moved_items],
        [ProvisionRecord.from_mapping(row) for row in rows],
        "us",
        "statute",
        new,
    )
    _require(report.complete, f"coverage incomplete: {report.to_mapping()}")

    named = {row["source_path"] for row in kept} | {item["source_path"] for item in items}
    sources = [relative for relative in locked if relative.startswith(old_prefix)]
    _require(named == set(sources), f"the rows name other source files: {sorted(named)}")
    for relative in sources:
        copy = target.root / new_prefix / relative.removeprefix(old_prefix)
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base / relative, copy)
        _require(
            hashlib.sha256(copy.read_bytes()).hexdigest() == locked[relative].sha256,
            f"copied source differs: {copy}",
        )
    digest = target.write_text(
        outputs[0], "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    )
    target.write_json(outputs[1], {**inventory, "items": moved_items})
    target.write_json(outputs[2], report.to_mapping())
    return {
        "scope": f"us/statute/{new}",
        "sections": len(roots),
        "rows": len(rows),
        "sources": len(sources),
        "provisions_sha256": digest,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--title", action="append", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--out", type=Path, help="write the scopes here instead of in --base")
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    options = parser.parse_args()
    for title in options.title:
        report = build(title, base=options.base, out=options.out, lock_dir=options.lock_dir)
        print(json.dumps(report, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
