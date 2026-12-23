"""The California WIC scope keeps every paragraph and every version of a section."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path
from typing import Any

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import ca_wic_full_text_successor as successor

WIC = "us-ca/statute/wic"
# Sections that other scopes of the release hold.
RELEASED = ("11450", "11450.12", "11451.5", "11452", "11452.018", "12200", "18901.3", "18901.5")


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = successor.paths(Path("data/corpus"), version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    rows = map(json.loads, path.read_text(encoding="utf-8").splitlines())
    return {row["citation_path"]: row for row in rows}


def _words(row: dict[str, Any]) -> list[str]:
    return (row.get("body") or "").split()


def test_a_section_keeps_its_path_or_has_one_path_for_each_version() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    split = old.keys() - new.keys()
    assert (len(old), len(new), len(split)) == (7979, 8069, 89)
    versions = [path for path in new if path not in old]
    assert len(versions) == 179
    assert {successor.section_path(path) for path in versions} == split
    for path in versions:
        assert path in new[path]["metadata"]["variant_citation_paths"]
    assert not {f"{WIC}/{section}" for section in RELEASED} & set(map(successor.section_path, new))


def test_the_other_rows_change_only_where_text_was_lost() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    shared = old.keys() & new.keys()
    for path in shared:
        names = {
            name
            for name in old[path].keys() | new[path].keys()
            if old[path].get(name) != new[path].get(name)
        }
        assert names <= {"body", "id", "parent_id", "source_path", "version"}
    changed = [path for path in shared if old[path].get("body") != new[path].get("body")]
    assert len(changed) == 112
    assert sum(len(_words(new[path])) - len(_words(old[path])) for path in changed) == 10194


def test_known_faults_are_corrected() -> None:
    old, new = _rows(successor.OLD), _rows(successor.NEW)
    assert "133 1/3 percent" in new[f"{WIC}/14005.12--inoperative-2025-01-01"]["body"]
    assert "3 1/8 x 3 1/8" in new[f"{WIC}/1180"]["body"]
    # The released row of 11495.15 was the version that is not operative before 2028.
    later = new[f"{WIC}/11495.15--operative-2028-01-01"]
    assert _words(old[f"{WIC}/11495.15"]) == _words(later)
    assert _words(new[f"{WIC}/11495.15--inoperative-2028-01-01"]) != _words(later)


def test_every_parent_is_a_row_of_the_scope() -> None:
    new = _rows(successor.NEW)
    ids = {path: row["id"] for path, row in new.items()}
    for row in new.values():
        parent = row.get("parent_citation_path")
        assert parent is None or ids[parent] == row["parent_id"]
