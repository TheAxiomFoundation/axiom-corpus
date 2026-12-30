"""Sections 24 and 152 of 26 U.S.C. in a scope without section 32, and section 32 in its older rows."""

import copy
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_usc_26_24_32_152 import VERSION as THREE_SECTIONS
from scripts.repro.us_usc_26_32_as_stored import (
    RECOVERY_WITH_32,
    SCOPES,
    STORED_32,
    TEXTS,
    build,
    same_words,
)
from scripts.repro.us_usc_26_changes_2027 import RECOVERY_NOTED

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
SECTION = "us/statute/26/32"
Rows = dict[str, dict[str, Any]]


def _in_32(path: str) -> bool:
    return path == SECTION or path.startswith(f"{SECTION}/")


@cache
def _entries(version: str, kind: str) -> Rows:
    suffix = "jsonl" if kind == "provisions" else "json"
    path = BASE / f"{kind}/us/statute/{version}.{suffix}"
    ensure_corpus_paths([path])
    text = path.read_text(encoding="utf-8")
    entries = (
        [json.loads(line) for line in text.splitlines()]
        if kind == "provisions"
        else json.loads(text)["items"]
    )
    found = {entry["citation_path"]: entry for entry in entries}
    assert len(found) == len(entries)
    return found


def _placeless(entry: dict[str, Any], version: str) -> dict[str, Any]:
    """An entry without what its own scope gives it: the version and the folder of its source. The ids stay."""
    plain = copy.deepcopy(entry)
    assert plain.pop("version", version) == version
    folder = f"sources/us/statute/{version}/"
    assert plain["source_path"].startswith(folder)
    text = json.dumps(plain, sort_keys=True).replace(folder, "<source>/")
    assert version not in text
    return dict(json.loads(text))


@pytest.mark.parametrize("kind", ["provisions", "inventory"])
def test_the_rows_of_24_and_152_are_unchanged_and_32_is_gone(kind: str) -> None:
    old, new = _entries(THREE_SECTIONS, kind), _entries(TEXTS, kind)
    assert list(new) == [path for path in old if not _in_32(path)]
    assert (len(old), len(new)) == (339, 220)
    for path, entry in new.items():
        assert _placeless(entry, TEXTS) == _placeless(old[path], THREE_SECTIONS), path


@pytest.mark.parametrize("kind", ["provisions", "inventory"])
def test_only_section_32_came_back_to_the_recovery_scope(kind: str) -> None:
    first, before = _entries(STORED_32, kind), _entries(RECOVERY_NOTED, kind)
    now = _entries(RECOVERY_WITH_32, kind)
    assert (len(before), len(now)) == (2109, 2151)
    assert [path for path in now if path not in before] == [path for path in first if _in_32(path)]
    assert list(now) == [path for path in first if path in now]
    for path, entry in now.items():
        held, version = (first, STORED_32) if _in_32(path) else (before, RECOVERY_NOTED)
        assert _placeless(entry, RECOVERY_WITH_32) == _placeless(held[path], version), path


def test_no_path_stands_in_both_scopes() -> None:
    assert not set(_entries(TEXTS, "provisions")) & set(_entries(RECOVERY_WITH_32, "provisions"))


def test_section_32_has_the_letters_of_the_newer_rows() -> None:
    older, newer = _entries(RECOVERY_WITH_32, "provisions"), _entries(THREE_SECTIONS, "provisions")
    other = {
        path
        for path, row in older.items()
        if _in_32(path)
        and any(
            "".join((row.get(key) or "").split()) != "".join((newer[path].get(key) or "").split())
            for key in ("body", "heading")
        )
    }
    assert other == {SECTION, f"{SECTION}/g", f"{SECTION}/h"}
    printed = "[({}) Repealed. Pub. L."
    assert all(older[SECTION]["body"].count(printed.format(part)) == 1 for part in "gh")
    assert all(not older[f"{SECTION}/{part}"]["body"] for part in "gh")
    assert all(older[f"{SECTION}/{part}"]["heading"].startswith("Repealed. ") for part in "gh")


def test_a_changed_word_stops_the_script() -> None:
    older = [copy.deepcopy(r) for p, r in _entries(STORED_32, "provisions").items() if _in_32(p)]
    newer = list(_entries(THREE_SECTIONS, "provisions").values())
    same_words(older, newer)
    row = next(r for r in older if r["citation_path"] == f"{SECTION}/i/1")
    row["body"] = row["body"].replace("shall", "may", 1)
    with pytest.raises(ValueError, match="other words: us/statute/26/32/i/1"):
        same_words(older, newer)
    with pytest.raises(ValueError, match="41 older rows"):
        same_words(older[1:], newer)
    row["body"], row["heading"] = row["body"].replace("may", "shall", 1), "Another heading"
    with pytest.raises(ValueError, match="other words: us/statute/26/32/i/1"):
        same_words(older, newer)


@pytest.mark.parametrize("version", SCOPES)
def test_rebuild_gives_the_same_bytes(version: str, tmp_path: Path) -> None:
    build(version, BASE, tmp_path, ROOT / ".axiom/corpus-locks")
    names = [
        f"{kind}/us/statute/{version}.{suffix}"
        for kind, suffix in (("provisions", "jsonl"), ("inventory", "json"), ("coverage", "json"))
    ]
    ensure_corpus_paths([BASE / name for name in names])
    for name in names:
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes()
