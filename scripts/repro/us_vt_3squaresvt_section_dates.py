#!/usr/bin/env python3
"""Put the printed effective date of each section of 3SquaresVT chapter 2100 on its rows.

Each section of the chapter ends with a "Last Update" row that prints, for
example, "Effective Date: 07/08/2025". The rules of the section stand in other
rows, so an encoder that reads one rule doesn't see that date. All rows of the
manual carry 2026-07-01 as ``expression_date`` instead, the newest entry of the
manual's change list, which starts no section of this chapter.

The successor gives each row of a dated section

- ``expression_date`` and ``metadata.manual_effective_date``: the printed day;
- ``metadata.expression_date_kind``: ``section-effective``;
- ``metadata.section_date_text`` and ``metadata.section_date_citation_path``: the
  printed line and the row that prints it.

A "Last Update" row dates the numbered part that holds it: 2100.2.5 dates all of
2100.2, but 2100.9.3.4 dates 2100.9.3 only, so 2100.9.1 and 2100.9.2 get no date. The rows with a
landed RuleSpec module stay as they are, because a new date on them would refuse
the module's signature.

No text, id or source file changes. The script neither signs nor locks nor
uploads its output. Run it from the repository root:

    uv run python -m scripts.repro.us_vt_3squaresvt_section_dates
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from collections import Counter
from collections.abc import Iterable
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from axiom_corpus.corpus.resolver import ensure_corpus_scopes
from scripts.repro.ecfr_paragraph_successors import _move_identity
from scripts.repro.ecfr_section_text_successors import _require, digest, rows

JURISDICTION, DOCUMENT_CLASS = "us-vt", "manual"
SCOPE = f"{JURISDICTION}/{DOCUMENT_CLASS}"
OLD = "2026-07-21-vt-3squaresvt-manual"
NEW = f"{OLD}-r2026-12-27-section-dates"
CHAPTER = "us-vt/manual/dcf/3squaresvt/2100-special-household-situations"
# The rows that a landed RuleSpec module cites (rulespec-us main on 2026-12-27).
LANDED = frozenset(f"{CHAPTER}/block-{number}" for number in (14, 19, 39, 44, 54, 68))
OLD_DATE = "2026-07-01"

_HEADING = re.compile(r"(2100(?:\.\d+)+) (\S.*)")
_LINE = re.compile(r"^Effective Date: (\d{2}/\d{2}/\d{4})$", re.MULTILINE)
_ANY_DATE = re.compile(r"\d{1,2}/\d{1,2}/\d{2,4}")


def section_dates(chapter: Iterable[dict[str, Any]]) -> dict[str, dict[str, str]]:
    """What each row of the chapter gets, by citation path. An unclear line is refused."""
    numbered = {}
    for row in chapter:
        heading = _HEADING.fullmatch(row.get("heading") or "")
        if heading:
            numbered[row["citation_path"]] = (heading[1], heading[2], row["body"])
    _require(
        len({number for number, _, _ in numbered.values()}) == len(numbered),
        "a section number occurs twice",
    )
    dated: dict[str, dict[str, str]] = {}
    for path, (number, title, body) in numbered.items():
        lines = list(_LINE.finditer(body))
        if title != "Last Update":
            _require(not lines, f"another row prints an effective date line: {path}")
            continue
        _require(len(lines) == len(_ANY_DATE.findall(body)) == 1, f"not one printed date: {path}")
        day = datetime.strptime(lines[0][1], "%m/%d/%Y").date().isoformat()
        section = number.rpartition(".")[0]
        for member, (other, _, _) in numbered.items():
            if not f"{other}.".startswith(f"{section}."):
                continue
            _require(member not in dated, f"two dates for one row: {member}")
            dated[member] = {
                "manual_effective_date": day,
                "expression_date_kind": "section-effective",
                "section_date_text": lines[0][0],
                "section_date_citation_path": path,
            }
    return dated


def _moved(value: Any) -> Any:
    """``value`` with the version and the paths of the scope's own files moved."""
    if isinstance(value, dict):
        return {key: _moved(child) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child) for child in value]
    if value == OLD:
        return NEW
    if isinstance(value, str):
        return value.replace(f"sources/{SCOPE}/{OLD}/", f"sources/{SCOPE}/{NEW}/")
    return value


def _with_date(record: dict[str, Any], added: dict[str, str]) -> dict[str, Any]:
    """A row or an inventory item with the date fields. Only a row has the top-level date."""
    result = deepcopy(record)
    metadata = result["metadata"]
    _require(not added.keys() & metadata.keys(), f"dated already: {record['citation_path']}")
    metadata.update(added)
    if "expression_date" in result:
        _require(result["expression_date"] == OLD_DATE, f"another date: {record['citation_path']}")
        result["expression_date"] = added["manual_effective_date"]
    return result


def build(
    *, base: Path = Path("data/corpus"), lock_dir: Path = Path(".axiom/corpus-locks")
) -> dict[str, Any]:
    """Write the successor scope and return its JSON-compatible report."""
    outputs = {
        category: base / category / SCOPE / f"{NEW}{suffix}"
        for category, suffix in (
            ("provisions", ".jsonl"),
            ("inventory", ".json"),
            ("coverage", ".json"),
        )
    }
    target = base / "sources" / SCOPE / NEW
    _require(
        not any(path.exists() for path in (target, *outputs.values())),
        "successor output already exists",
    )
    lock_path = lock_dir / SCOPE / f"{OLD}.json"
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    locked = {
        Path(entry.path).relative_to("data/corpus").as_posix(): entry.sha256 for entry in lock.files
    }
    for relative, sha256 in locked.items():
        _require(digest(base / relative) == sha256, f"locked file differs: {relative}")

    original = rows(base / f"provisions/{SCOPE}/{OLD}.jsonl")
    inventory = json.loads((base / f"inventory/{SCOPE}/{OLD}.json").read_text(encoding="utf-8"))
    paths = Counter(row["citation_path"] for row in original)
    _require(
        max(paths.values()) == 1
        and paths == Counter(item["citation_path"] for item in inventory["items"]),
        "predecessor rows and inventory differ",
    )
    dated = section_dates(row for row in original if row["citation_path"].startswith(f"{CHAPTER}/"))
    _require(dated.keys() >= LANDED, f"no date for {sorted(LANDED - dated.keys())}")
    added = {path: fields for path, fields in dated.items() if path not in LANDED}

    def successor(record: dict[str, Any]) -> dict[str, Any]:
        fields = added.get(record["citation_path"])
        moved: dict[str, Any] = _moved(_with_date(record, fields) if fields else record)
        return moved

    updated = [successor(row) for row in original]
    for row in updated:
        _move_identity(row, OLD, NEW)
    items = [successor(item) for item in inventory["items"]]
    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items],
        [ProvisionRecord.from_mapping(row) for row in updated],
        JURISDICTION,
        DOCUMENT_CLASS,
        NEW,
    )
    _require(coverage.complete, f"successor coverage incomplete: {coverage.to_mapping()}")

    prefix = f"sources/{SCOPE}/{OLD}/"
    for relative in locked:
        if relative.startswith(prefix):
            copy = target / relative.removeprefix(prefix)
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base / relative, copy)
    for path in outputs.values():
        path.parent.mkdir(parents=True, exist_ok=True)
    outputs["provisions"].write_text(
        "".join(json.dumps(row, sort_keys=True) + "\n" for row in updated), encoding="utf-8"
    )
    outputs["inventory"].write_text(
        json.dumps({**_moved(inventory), "items": items}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    outputs["coverage"].write_text(
        json.dumps(coverage.to_mapping(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return {
        "old": OLD,
        "new": NEW,
        "rows": len(updated),
        "dated": dict(sorted(Counter(f["manual_effective_date"] for f in added.values()).items())),
        "landed_unchanged": sorted(LANDED),
        "without_date": sorted(
            path for path in paths if path.startswith(f"{CHAPTER}/") and path not in dated
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    parser.add_argument("--lock-dir", type=Path, default=Path(".axiom/corpus-locks"))
    args = parser.parse_args()
    ensure_corpus_scopes([(JURISDICTION, DOCUMENT_CLASS, OLD)])
    print(json.dumps(build(base=args.base, lock_dir=args.lock_dir), indent=2))


if __name__ == "__main__":
    main()
