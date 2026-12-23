#!/usr/bin/env python3
"""Write the tables of two income tax statute scopes as rows.

The Utah and Indiana readers ran the cells of a table together. In Utah no space stood
between them, so "$5" and "9 or more years" read as "$59 or more years". In Indiana a
whole table was one line, and an empty cell left no trace.

A successor holds the same rows and retained files as its predecessor. Every section is
read again from its retained file with the corrected reader. Only the listed sections may
differ, and only in spaces, line ends and the " | " between cells. Nothing is downloaded.

    python -m scripts.repro.ut_in_statute_tables_successors --state us-ut
"""

from __future__ import annotations

import argparse
import json
import shutil
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters import indiana, utah
from scripts.repro.state_code_rate_tables_successors import SUFFIX, _moved, _paths, _require


@dataclass(frozen=True)
class Scope:
    predecessor: str
    read: Callable[[dict[str, Any], Path], str | None]
    changed: tuple[str, ...]


@lru_cache(maxsize=1)
def _utah_release(path: Path) -> dict[str, list[ET.Element]]:
    """The sections of the file that holds the whole code, by number."""
    sections: dict[str, list[ET.Element]] = {}
    for section in ET.parse(path).getroot().iter("section"):
        sections.setdefault(section.get("number", ""), []).append(section)
    return sections


def _read_utah(row: dict[str, Any], path: Path) -> str | None:
    label = row["citation_path"].rsplit("/", 1)[1]
    if path.name.startswith("C_"):
        found = _utah_release(path)[label]
    else:
        found = [utah._section_xml_root(path.read_bytes())]
    _require(len(found) == 1, f"{row['citation_path']}: {len(found)} versions in the file")
    _require(found[0].get("number") == label, f"{row['citation_path']}: another section")
    return utah._section_body(found[0], label)


@lru_cache(maxsize=1)
def _indiana_bodies(path: Path) -> dict[str, list[str | None]]:
    bodies: dict[str, list[str | None]] = {}
    for provision in indiana.parse_indiana_title_html(path.read_bytes()):
        bodies.setdefault(provision.source_id, []).append(provision.body)
    return bodies


def _read_indiana(row: dict[str, Any], path: Path) -> str | None:
    found = set(_indiana_bodies(path)[row["citation_path"].rsplit("/", 1)[1]])
    _require(len(found) == 1, f"{row['citation_path']}: {len(found)} texts on the page")
    return found.pop()


SCOPES = {
    "us-ut": Scope(
        "2026-09-14-income-tax-chapter-title-59",
        _read_utah,
        (
            "59-2-214",
            "59-2-301.9",
            "59-2-405.1",
            "59-2-405.2",
            "59-2-405.3",
            "59-2a-205",
            "59-2a-305",
            "59-7-504",
            "59-8-104",
            "59-13-402",
            "59-22-304",
            "59-22-307",
            "59-34-102",
        ),
    ),
    "us-in": Scope(
        "2026-07-16-pit-east-us-in-title-6",
        _read_indiana,
        (
            "6-1.1-3-23",
            "6-1.1-3-24",
            "6-1.1-10-38",
            "6-1.1-12.1-4.1",
            "6-1.1-12.4-2",
            "6-1.1-12.4-3",
            "6-1.1-21.5-4",
            "6-1.1-23-3",
            "6-1.1-23.5-13",
            "6-1.1-24-4.6",
            "6-1.1-25-5",
            "6-1.1-28-2",
            "6-1.1-42-28",
            "6-3.1-10-8",
            "6-3.5-4-7.3",
            "6-3.6-11-5",
            "6-4.1-5-1",
            "6-6-5-3",
            "6-6-5.1-12",
            "6-6-5.1-13",
            "6-6-6.5-13",
            "6-6-11-10",
            "6-6-14-4",
        ),
    ),
}


def _characters(text: str | None) -> str:
    """The text without spaces, line ends and the mark between two cells."""
    return "".join((text or "").replace("|", "").split())


def build(state: str, base: Path) -> Path:
    scope = SCOPES[state]
    old, new = scope.predecessor, f"{scope.predecessor}-{SUFFIX}"
    before, after = _paths(base, state, old), _paths(base, state, new)
    lock = json.loads(
        Path(f".axiom/corpus-locks/{state}/statute/{old}.json").read_text(encoding="utf-8")
    )
    ensure_corpus_paths([Path(entry["path"]).absolute() for entry in lock["files"]])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    rows, changed = [], []
    for line in before["provisions"].read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["kind"] == "section":
            body = scope.read(row, base / row["source_path"])
            if body != row["body"]:
                path = row["citation_path"]
                _require(_characters(body) == _characters(row["body"]), f"{path}: the text changes")
                changed.append(path.rsplit("/", 1)[1])
                row = {**row, "body": body}
        rows.append(row)
    _require(sorted(changed) == sorted(scope.changed), f"changed sections: {changed}")

    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), old, new)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].write_text(
        "".join(
            json.dumps(_moved(row, old, new), ensure_ascii=False, sort_keys=True) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    shutil.copytree(before["sources"], after["sources"])
    return after["provisions"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    print(build(args.state, args.base))


if __name__ == "__main__":
    main()
