"""The housing and banking sections of 2026-12-25 are the stored rows of 2026-12-23, word for word."""

import hashlib
import json
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_statute_119_162_housing_act_sections import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
BILL = "2026-07-15-hr6644-current-law-r2026-07-19-expression-date"
# Literal, so a change to the script's constants cannot also change what is checked.
SECTIONS = {
    "12": "1463 1701x 1703 1708 1761b 1820 1823 1831f 1852 3332 3338 3342 3350 3702",
    "42": (
        "1437u 1472 1474 1490r 3535 3547 5304 5305 5402 5403 5408 11313 11373 12704 12724 12742 "
        "12748 12750 12753 12755 12756 12771 12785 12838"
    ),
}
ROWS = {"12": 1117, "42": 1058}
SHA256 = {
    "12": {
        "provisions": "c1f0b04520a5c7ce563abbc3afffaaaca668e992ac0c3df7987707ff34c39545",
        "inventory": "dcba0ec369c3b305529c83255d0f1ccebc967c15071828ce61611abf36c34f6b",
        "coverage": "d22bac6bc4e5c518afebf0bfd03776c538c00f27720d94506335808991c65842",
        "sources": "2a1b82320f7f4ef23e10c3597423c4f037f24930e4a7dc39abae37a0d19d821b",
    },
    "42": {
        "provisions": "4f0b44e5a2c4279a104a4572a8464ebc3c64ded9af4cba813deb8fadc2e9230b",
        "inventory": "1ce55ba27bf06ce75917fa06c8750725e8bb9ab4543fc5b70dcbb411a0cc390a",
        "coverage": "ea9b20bb432c7486f8ccf306ebfb9a7e6038c6d82018b0b6df6198b7ac73b504",
        "sources": "7862ad66f478bef0d588f6cb1d111c6f5aa4151b14b570c04b1aec20776b61a2",
    },
}


def _stored(title: str) -> str:
    return f"2026-12-23-usc-119-162-title-{title}"


def _cut(title: str) -> str:
    return f"2026-12-25-usc-119-162-title-{title}-housing-act-sections"


def _files(title: str) -> dict[str, str]:
    scope = f"us/statute/{_cut(title)}"
    return {
        "provisions": f"provisions/{scope}.jsonl",
        "inventory": f"inventory/{scope}.json",
        "coverage": f"coverage/{scope}.json",
        "sources": f"sources/{scope}/olrc/xml_usc{title}@119-162not155.zip",
    }


@cache
def _rows(version: str) -> list[dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _content(entry: dict[str, Any]) -> dict[str, Any]:
    """The row or item without what is made from the scope's version."""
    made = ("version", "id", "parent_id", "source_path")
    return {key: value for key, value in entry.items() if key not in made}


def _of_the_sections(entries: list[dict[str, Any]], title: str) -> list[dict[str, Any]]:
    roots = {f"us/statute/{title}/{section}" for section in SECTIONS[title].split()}
    return [e for e in entries if "/".join(e["citation_path"].split("/")[:4]) in roots]


@pytest.mark.parametrize("title", SECTIONS)
def test_every_row_is_the_stored_row_word_for_word(title: str) -> None:
    rows = _rows(_cut(title))
    assert len(rows) == ROWS[title] == len({row["citation_path"] for row in rows})
    stored = _of_the_sections(_rows(_stored(title)), title)
    assert [_content(row) for row in rows] == [_content(row) for row in stored]
    assert {row["source_format"] for row in rows} == {"uslm-xml"}
    assert {row["metadata"]["publication_name"] for row in rows} == {"Online@119-162not155"}


@pytest.mark.parametrize("title", SECTIONS)
def test_every_inventory_item_is_the_stored_item(title: str) -> None:
    paths = [
        BASE / f"inventory/us/statute/{version}.json" for version in (_stored(title), _cut(title))
    ]
    ensure_corpus_paths(paths)
    stored, cut = (json.loads(path.read_text(encoding="utf-8"))["items"] for path in paths)
    assert [_content(e) for e in cut] == [_content(e) for e in _of_the_sections(stored, title)]
    assert {item["source_path"] for item in cut} == {_files(title)["sources"]}


@pytest.mark.parametrize("title", SECTIONS)
def test_a_section_names_no_parent_and_every_other_row_names_one_of_the_scope(title: str) -> None:
    version = _cut(title)
    rows = _rows(version)
    ids = {row["citation_path"]: row["id"] for row in rows}
    roots = [row for row in rows if row.get("parent_citation_path") is None]
    assert [row["citation_path"].split("/")[2:] for row in roots] == [
        [title, section] for section in SECTIONS[title].split()
    ]
    for row in roots:
        assert row.get("parent_id") is None
        assert row["metadata"]["self_contained_root"] is True
        assert row["metadata"]["detached_parent_citation_path"] == f"us/statute/{title}"
    for row in rows:
        path = row["citation_path"]
        assert row["version"] == version
        assert row["id"] in (
            deterministic_provision_id(path),
            deterministic_provision_id(path, version),
        )
        assert _stored(title) not in json.dumps(row)
        if row not in roots:
            assert row["parent_id"] == ids[row["parent_citation_path"]]


@pytest.mark.parametrize("title", SECTIONS)
def test_the_script_builds_the_same_bytes_again(title: str, tmp_path: Path) -> None:
    ensure_corpus_paths([BASE / name for name in _files(title).values()])
    build(title, base=BASE, out=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")
    made = {path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file()}
    assert made == set(_files(title).values())
    for kind, name in _files(title).items():
        for base in (tmp_path, BASE):
            assert hashlib.sha256((base / name).read_bytes()).hexdigest() == SHA256[title][kind]
    with pytest.raises(ValueError, match="output already exists"):
        build(title, base=BASE, out=tmp_path, lock_dir=ROOT / ".axiom/corpus-locks")


def test_every_path_of_the_bill_comparison_but_two_has_a_row() -> None:
    bill = {row["citation_path"] for row in _rows(BILL)}
    new = {row["citation_path"] for title in SECTIONS for row in _rows(_cut(title))}
    assert len(bill) == 39
    assert bill - new == {"us/statute/12/1823/c/4/g/iv", "us/statute/42/1437a/b/4/b"}
    # The House's letter case. The other one is in a scope that the release has already.
    assert "us/statute/12/1823/c/4/G/iv" in new
    rows = _rows("2026-07-19-rulespec-title-42-consolidated")
    other = {row["citation_path"]: row["body"] for row in rows}
    assert "(B) Excluded amounts" in other["us/statute/42/1437a/b/4"]
    assert new.isdisjoint(other)
