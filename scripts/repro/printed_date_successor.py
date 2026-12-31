"""Write a successor scope in which rows get the date that their section prints.

A script that knows one publisher's date line (``us_vt_3squaresvt_section_dates``,
``us_az_mt_manual_section_dates``, ``us_ia_snap_manual_page_dates``,
``us_nm_nj_section_history_dates``) finds the dates; this module writes the scope. Only
the named rows change, and only in ``expression_date`` and the date fields of
``metadata``. Texts, ids by path and source files stay as they are.
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.corpus_locks import parse_lock
from axiom_corpus.corpus.coverage import compare_provision_coverage
from axiom_corpus.corpus.models import ProvisionRecord, SourceInventoryItem
from scripts.repro.ecfr_paragraph_successors import _move_identity
from scripts.repro.ecfr_section_text_successors import _require, digest, rows

# The fields that the encoder takes as a printed start, and the kind each one stands for.
KINDS = {
    "manual_effective_date": "section-effective",
    "manual_revision_date": "section-revision",
    "rule_effective_date": "section-effective",
}
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}")


def date_fields(field: str, day: str, text: str, citation_path: str) -> dict[str, str]:
    """The metadata of a dated row: the day, its kind, the printed line and its row."""
    _require(field in KINDS and _ISO.fullmatch(day) is not None, f"no date field: {field}={day}")
    return {
        field: day,
        "expression_date_kind": KINDS[field],
        "section_date_text": text,
        "section_date_citation_path": citation_path,
    }


def day_of(fields: Mapping[str, str]) -> str:
    """The day in the one date field of ``fields``."""
    (field,) = fields.keys() & KINDS.keys()
    return fields[field]


def write_successor(
    *,
    base: Path,
    lock_dir: Path,
    scope: str,
    old: str,
    new: str,
    find_dates: Callable[[list[dict[str, Any]]], dict[str, dict[str, str]]],
    replaces: Collection[str] = (),
    renames: Mapping[str, str] | None = None,
    find_undated: Callable[[list[dict[str, Any]]], Collection[str]] = lambda _: (),
) -> dict[str, int]:
    """Write scope ``new`` beside ``old``; return the number of dated rows per day.

    ``find_dates`` reads the rows of ``old`` and returns the fields of
    :func:`date_fields` for each citation path that gets a date. ``replaces`` names the
    fields that the rows of ``old`` have already, with the date of the whole document.
    ``renames`` gives a new name to a field of the dated rows; its value stays.
    ``find_undated`` reads the same rows and returns the citation paths that lose the date
    of an earlier successor; they get the ``expression_date`` of the row above them back.
    """
    jurisdiction, document_class = scope.split("/")
    outputs = {
        category: base / category / scope / f"{new}{suffix}"
        for category, suffix in (
            ("provisions", ".jsonl"),
            ("inventory", ".json"),
            ("coverage", ".json"),
        )
    }
    target = base / "sources" / scope / new
    _require(
        not any(path.exists() for path in (target, *outputs.values())),
        "successor output already exists",
    )
    lock_path = lock_dir / scope / f"{old}.json"
    lock = parse_lock(lock_path.read_bytes(), source=str(lock_path))
    locked = {
        Path(entry.path).relative_to("data/corpus").as_posix(): entry.sha256 for entry in lock.files
    }
    for relative, sha256 in locked.items():
        _require(digest(base / relative) == sha256, f"locked file differs: {relative}")

    original = rows(base / f"provisions/{scope}/{old}.jsonl")
    inventory = json.loads((base / f"inventory/{scope}/{old}.json").read_text(encoding="utf-8"))
    paths = Counter(row["citation_path"] for row in original)
    _require(
        max(paths.values()) == 1
        and paths == Counter(item["citation_path"] for item in inventory["items"]),
        "predecessor rows and inventory differ",
    )
    dates = find_dates(original)
    _require(paths.keys() >= dates.keys(), "a date for a row that the scope does not have")
    by_path = {row["citation_path"]: row for row in original}
    undated = {
        path: by_path[by_path[path]["parent_citation_path"]]["expression_date"]
        for path in find_undated(original)
    }
    _require(not undated.keys() & dates.keys(), "a row both dated and undated")

    def moved(value: Any) -> Any:
        if isinstance(value, dict):
            return {key: moved(child) for key, child in value.items()}
        if isinstance(value, list):
            return [moved(child) for child in value]
        if value == old:
            return new
        if isinstance(value, str):
            return value.replace(f"sources/{scope}/{old}/", f"sources/{scope}/{new}/")
        return value

    def successor(record: dict[str, Any]) -> dict[str, Any]:
        result = deepcopy(record)
        fields = dates.get(record["citation_path"])
        if fields:
            present = (fields.keys() & result["metadata"].keys()) - set(replaces)
            _require(not present, f"dated already: {record['citation_path']}")
            for name, other in (renames or {}).items():
                if name in result["metadata"]:
                    _require(other not in result["metadata"], f"in use: {other}")
                    result["metadata"][other] = result["metadata"].pop(name)
            result["metadata"].update(fields)
            if "expression_date" in result:  # a row; an inventory item has no such field
                result["expression_date"] = day_of(fields)
        if record["citation_path"] in undated:
            for name in date_fields("manual_effective_date", "0001-01-01", "", ""):
                _require(name in result["metadata"], f"no {name}: {record['citation_path']}")
                del result["metadata"][name]
            _require(
                not any(
                    name in KINDS or name.endswith("_month_only") or name.startswith("section_date")
                    for name in result["metadata"]
                ),
                f"another date field: {record['citation_path']}",
            )
            if "expression_date" in result:
                result["expression_date"] = undated[record["citation_path"]]
        renamed: dict[str, Any] = moved(result)
        return renamed

    updated = [successor(row) for row in original]
    for row in updated:
        _move_identity(row, old, new)
    items = [successor(item) for item in inventory["items"]]
    coverage = compare_provision_coverage(
        [SourceInventoryItem.from_mapping(item) for item in items],
        [ProvisionRecord.from_mapping(row) for row in updated],
        jurisdiction,
        document_class,
        new,
    )
    _require(coverage.complete, f"successor coverage incomplete: {coverage.to_mapping()}")

    prefix = f"sources/{scope}/{old}/"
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
        json.dumps({**moved(inventory), "items": items}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    outputs["coverage"].write_text(
        json.dumps(coverage.to_mapping(), indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return dict(sorted(Counter(map(day_of, dates.values())).items()))
