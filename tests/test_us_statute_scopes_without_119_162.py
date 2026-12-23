"""The successors of 2026-12-23 lose the sections stored again, and nothing else."""

import json
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_statute_scopes_without_119_162 import (
    EMPTIED,
    REVISION,
    SCOPES,
    SECTIONS,
    section_of,
)

PROVISIONS = Path(__file__).resolve().parents[1] / "data/corpus/provisions/us/statute"
KEPT = dict(zip(SCOPES, (37, 2400, 294, 416, 207, 803, 642), strict=True))


def _rows(version: str) -> list[dict[str, Any]]:
    path = PROVISIONS / f"{version}.jsonl"
    ensure_corpus_paths([path])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _content(row: dict[str, Any]) -> dict[str, Any]:
    """The row without what is made from the scope's version."""
    made = ("version", "id", "parent_id", "source_path", "metadata")
    return {key: value for key, value in row.items() if key not in made}


@pytest.mark.parametrize("version", SCOPES)
def test_a_successor_loses_the_sections_stored_again_and_nothing_else(version: str) -> None:
    old = [row for row in _rows(version) if section_of(row["citation_path"]) is None]
    new_version = f"{version}-{REVISION}"
    new = _rows(new_version)
    assert len(new) == KEPT[version]
    assert [_content(row) for row in new] == [_content(row) for row in old]
    ids = {row["citation_path"]: row["id"] for row in new}
    for before, after in zip(old, new, strict=True):
        path = after["citation_path"]
        assert after["version"] == new_version
        assert after["id"] in (
            deterministic_provision_id(path),
            deterministic_provision_id(path, new_version),
        )
        parent = after.get("parent_citation_path")
        if after.get("parent_id") is not None and parent in ids:
            assert after["parent_id"] == ids[parent]
        assert (after.get("metadata") or {}).keys() == (before.get("metadata") or {}).keys()
        assert f"/{version}/" not in json.dumps(after)


@pytest.mark.parametrize("version", EMPTIED)
def test_a_scope_left_out_holds_only_sections_stored_again(version: str) -> None:
    rows = _rows(version)
    assert len(rows) == EMPTIED[version]
    assert all(section_of(row["citation_path"]) in SECTIONS for row in rows)


def test_a_section_with_a_longer_number_is_another_section() -> None:
    assert section_of("us/statute/26/62/a/2/D") == "us/statute/26/62"
    assert section_of("us/statute/26/62A") is None
    assert section_of("us/statute/26/621") is None
    assert section_of("us/statute/26") is None
