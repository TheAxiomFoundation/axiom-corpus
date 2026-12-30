#!/usr/bin/env python3
"""Complete 273.8 and attach 39 reviewed start days to the formula scope.

Run from the repository root with python -m scripts.repro.ecfr_273_combined.
The predecessor owns all text and evidence. Only 273.8 is segmented again.
The finished hash binds this use of the reviewed page exception to these rows.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.ecfr_paragraphs import (
    ParagraphPolicy,
    _section_records,
    load_paragraph_id_evidence,
)
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from scripts.repro.ecfr_273_10_formula_text import NEW as OLD
from scripts.repro.ecfr_paragraph_successors import (
    key_exception,
    key_start_days,
    successor_targets,
    with_start_days,
)
from scripts.repro.ecfr_section_text_successors import (
    _locked_files,
    _require,
    digest,
    ensure_predecessor_scope,
    rewrite,
    rows,
)

NEW = f"{OLD}-r2026-12-28-273-8-e-h-days"
BEFORE = "1d287371a8e5eb1c06df5c9fb9f635eec1ec70274241735bce015053d9c8db60"
FINISHED = "87f4049c8341e10df013ce94206e470757e421eedfaa65704cf16ab7d7497cd0"
SECTION = "us/regulation/7/273/8"
KEY = "snap-273-8-e-h"
PREFIX = f"sources/us/regulation/{OLD}/"
EVIDENCE = PREFIX + "ecfr-paragraph-ids/title-7-part-273.json"
Row = dict[str, Any]


def preflight(base: Path, lock_dir: Path) -> None:
    """Reject a different formula set before a fetch or a write."""
    path = lock_dir / f"us/regulation/{OLD}.json"
    lock = parse_lock(path.read_bytes(), source=str(path))
    relative = f"provisions/us/regulation/{OLD}.jsonl"
    hashes = [e.sha256 for e in lock.files if e.path == f"data/corpus/{relative}"]
    _require(lock.scope == ("us", "regulation", OLD) and hashes == [BEFORE], "wrong formula lock")
    held = base / relative
    _require(not held.exists() or digest(held) == BEFORE, "wrong formula rows")
    targets = successor_targets(base, NEW)
    _require(not any(p.exists() for p in targets.values()), "successor output already exists")


def _complete(
    original: list[Row], items: list[Row], evidence_path: Path
) -> tuple[list[Row], list[Row]]:
    by_path = {r["citation_path"]: r for r in original}
    index = {item["citation_path"]: item for item in items}
    _require(len(by_path) == len(original) == len(items), "duplicate or missing rows")
    _require(index.keys() == by_path.keys(), "inventory differs from predecessor")
    section = ProvisionRecord.from_mapping(by_path[SECTION])
    evidence = load_paragraph_id_evidence(evidence_path)
    exception, _ = key_exception(KEY)
    records, _ = _section_records(section, evidence.sections[SECTION], ParagraphPolicy(), exception)
    rebuilt = {r.citation_path: r.to_mapping() for r in records}
    held = [p for p in by_path if p.startswith(SECTION + "/")]
    _require([p for p in rebuilt if p in by_path] == held, "273.8 would lose or reorder rows")
    added = rebuilt.keys() - by_path.keys()
    _require(
        len(added) == 65 and all(p.split("/")[5] in ("e", "h") for p in added),
        "unexpected new paragraphs",
    )
    for path, row in rebuilt.items():
        if path in by_path:
            # Inserting the paragraphs advances 21 ordinals in (f), (g) and (i).
            old = by_path[path]
            _require({**old, "ordinal": row["ordinal"]} == row, f"changed row at {path}")
        else:
            item = index[SECTION]
            index[path] = {
                **item,
                "citation_path": path,
                "metadata": {**(item.get("metadata") or {}), **row["metadata"]},
            }

    ordered = []
    for path, row in by_path.items():
        if path.startswith(SECTION + "/"):
            continue
        ordered.append(row)
        if path == SECTION:
            ordered.extend(rebuilt.values())
    updated = rewrite(ordered, OLD, NEW)
    inventory = rewrite([index[r["citation_path"]] for r in ordered], OLD, NEW)
    days = key_start_days(KEY)
    _require(len(days) == 39, "expected the reviewed 39 start days")
    with_start_days(updated, inventory, days)
    return updated, inventory


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    preflight(base, lock_dir)
    locked = _locked_files(base, lock_dir, OLD)
    _require(EVIDENCE in locked, "paragraph evidence is not locked")
    previous = successor_targets(base, OLD)
    original = rows(previous["provisions"])
    inventory = json.loads(previous["inventory"].read_text(encoding="utf-8"))
    updated, items = _complete(original, inventory["items"], base / EVIDENCE)
    inventory = rewrite(inventory, OLD, NEW)
    inventory["items"] = items
    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items],
        [ProvisionRecord.from_mapping(row) for row in updated],
        "us",
        "regulation",
        NEW,
    )
    _require(coverage.complete, "successor coverage incomplete")
    data = "".join(json.dumps(r, sort_keys=True, ensure_ascii=False) + "\n" for r in updated)
    actual = hashlib.sha256(data.encode()).hexdigest()
    _require(actual == FINISHED, f"unexpected finished rows {actual}")

    targets = successor_targets(base, NEW)
    for relative, entry in locked.items():
        if relative.startswith(PREFIX):
            target = base / rewrite(relative, OLD, NEW)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, target)
            _require(digest(target) == entry.sha256, f"copied source differs at {target}")
    targets["provisions"].write_text(data, encoding="utf-8")
    targets["inventory"].write_text(
        json.dumps(inventory, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    targets["coverage"].write_text(
        json.dumps(coverage.to_mapping(), sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )
    return {
        "old": OLD,
        "new": NEW,
        "rows": len(updated),
        "added": len(updated) - len(original),
        "days": sum("effective_date" in r["metadata"] for r in updated),
        "sha256": actual,
    }


def main() -> None:
    base = Path("data/corpus")
    preflight(base, Path(".axiom/corpus-locks"))
    ensure_predecessor_scope(OLD, base)
    print(json.dumps(build(), sort_keys=True))


if __name__ == "__main__":
    main()
