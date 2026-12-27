"""29 U.S.C. 206 holds the House's text, one numbered part a line, and only one scope holds it.

The House's file is read here with a few lines of its own, not with the corpus's reader.
"""

import json
import re
import zipfile
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_usc_29_206 import FILE, REMAINDER, SCOPES, VERSION

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
SECTION = "us/statute/29/206"
LEVELS = {"section", "subsection", "paragraph", "subparagraph"}
REPEAL = "Repealed. Pub. L. 104–188, [title II], § 2104(c), Aug. 20, 1996, 110 Stat. 1929"


def _tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def _is_law(elem: ET.Element) -> bool:
    """The House's notes, its footnotes and their marks are no law."""
    footnote = "footnote" in f"{elem.get('type')} {elem.get('class')}".lower()
    return _tag(elem) not in {"note", "notes", "sourceCredit"} and not footnote


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _house() -> dict[str, ET.Element]:
    """Every numbered part of the section in the House's file, by citation path, in order."""
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        title = ET.fromstring(archive.read("usc29.xml"))
    parts: dict[str, ET.Element] = {}

    def read(elem: ET.Element) -> None:
        if name := elem.get("identifier"):
            assert _tag(elem) in LEVELS, name
            parts["us/statute/29/" + name.removeprefix("/us/usc/t29/s")] = elem
        for child in elem:
            if _is_law(child):
                read(child)

    for elem in title.iter():
        if elem.get("identifier") == "/us/usc/t29/s206":
            read(elem)
    return parts


def _text(elem: ET.Element, *leave_out: str) -> str:
    text = elem.text or ""
    for child in elem:
        if _is_law(child) and _tag(child) not in leave_out:
            text += _text(child)
        text += child.tail or ""
    return text


def _child(elem: ET.Element, tag: str) -> str:
    return next((_text(child) for child in elem if _tag(child) == tag), "")


def _cited(elem: ET.Element) -> list[str]:
    """The sections of the U.S. Code that the law's own words link to."""

    def links(part: ET.Element) -> list[str]:
        own = [part.get("href", "")] if _tag(part) == "ref" else []
        return own + [link for child in part if _is_law(child) for link in links(child)]

    found = (re.match(r"/us/usc/t([^/]+)/s([^/]+)", link) for link in links(elem))
    return sorted({f"us/statute/{match[1]}/{match[2]}" for match in found if match})


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 30
    for path, elem in house.items():
        row, heading = rows[path], _child(elem, "heading")
        printed = _letters(_text(elem, "num", "heading"))
        if path == SECTION:
            assert printed.count(_letters(REPEAL)) == 1
            printed = printed.replace(_letters(REPEAL), "Repealed.")
        elif path == f"{SECTION}/c":
            assert (printed, _letters(heading)) == ("", _letters(REPEAL))
            printed, heading = "Repealed.", ""
        assert _letters(row["body"]) == printed, path
        assert _letters(row.get("heading")) == _letters(heading), path
        numbers = [_child(house[p], "num").strip() for p in house if p.startswith(path + "/")]
        lines = row["body"].split("\n")
        assert [line.split(")")[0] + ")" for line in lines if line.startswith("(")] == numbers, path


def test_the_repealed_subsection_keeps_one_word_and_the_note_stands_beside_it() -> None:
    rows = _rows(VERSION)
    assert rows[f"{SECTION}/c"]["body"] == "Repealed."
    assert "(c) Repealed." in rows[SECTION]["body"].split("\n")
    noted = {path: row["metadata"].get("text_note", "") for path, row in rows.items()}
    assert [path for path, note in noted.items() if REPEAL in note] == [SECTION, f"{SECTION}/c"]
    assert not any("104–188" in row["body"] for row in rows.values())


def test_the_words_behind_a_list_stay_with_the_subsection_and_a_note_tells_it() -> None:
    rows = _rows(VERSION)
    words = "shall be paid wages for such employment in such workweek at a rate not less than"
    assert [path for path, row in rows.items() if words in row["body"]] == [SECTION, f"{SECTION}/f"]
    told = [path for path, row in rows.items() if words in row["metadata"].get("text_note", "")]
    assert told == [f"{SECTION}/f/2"]


def test_a_footnote_stands_beside_the_text() -> None:
    notes = {
        path: [note["text"] for note in row["metadata"]["footnotes"]]
        for path, row in _rows(VERSION).items()
        if "footnotes" in row["metadata"]
    }
    assert notes == {f"{SECTION}/b": ["See References in Text note below."]}
    assert "subsection (a)(5) applies)" in _rows(VERSION)[f"{SECTION}/b"]["body"]


def test_the_start_is_the_day_of_the_latest_act() -> None:
    wage = date(2007, 5, 25) + timedelta(days=60)
    assert wage.isoformat() == "2007-07-24"
    told = []
    for path, row in _rows(VERSION).items():
        metadata = row["metadata"]
        assert metadata["publication_name"] == "Online@119-120"
        if path == f"{SECTION}/c":
            assert "effective_date" not in metadata
            continue
        assert metadata["effective_date"] == "2016-06-30"
        assert "Pub. L. 114–187, title IV, § 403, June 30, 2016" in metadata["effective_basis"]
        if "$7.25 an hour applies from July 24, 2009" in metadata["effective_basis"]:
            told.append(path.removeprefix(SECTION))
    assert told == ["", "/a", "/a/1", "/a/1/A", "/a/1/B", "/a/1/C"]


def test_the_parts_are_numbered_in_the_order_of_the_law() -> None:
    assert [row["ordinal"] for row in _rows(VERSION).values()] == [2060, *range(2060001, 2060030)]


def test_no_citation_that_the_extractor_reads_in_the_text_is_missing() -> None:
    for path, row in _rows(VERSION).items():
        found = extract_all(row["body"], jurisdiction="us", source_citation_path=path)
        read = {"/".join(ref.target_citation_path.split("/")[:4]) for ref in found}
        assert read <= set(row["metadata"]["references_to"]), path


def test_the_section_keeps_the_citations_of_its_notes_apart() -> None:
    linked = {path: _cited(elem) for path, elem in _house().items()}
    for path, row in _rows(VERSION).items():
        assert row["metadata"]["references_to"] == linked[path], path
        assert not set(row["metadata"].get("references_in_notes", [])) & set(linked[path]), path
    noted = [
        path for path, row in _rows(VERSION).items() if "references_in_notes" in row["metadata"]
    ]
    assert noted == [SECTION]


def test_the_older_scope_lost_this_section_and_nothing_else() -> None:
    old, rest = _rows(REMAINDER.old), _rows(REMAINDER.new)
    kept = [path for path in old if path.split("/")[3] != "206"]
    assert list(rest) == kept
    assert (len(old), len(rest)) == (119, 89)
    assert set(old) == set(rest) | set(_rows(VERSION))
    for path in kept:
        assert json.dumps(rest[path]).replace(REMAINDER.new, REMAINDER.old) == json.dumps(old[path])


@pytest.mark.parametrize("version", tuple(SCOPES))
def test_the_scopes_rebuild_to_the_same_bytes(version: str, tmp_path: Path) -> None:
    SCOPES[version](BASE, tmp_path, ROOT / ".axiom/corpus-locks")
    names = [
        f"provisions/us/statute/{version}.jsonl",
        f"inventory/us/statute/{version}.json",
        f"coverage/us/statute/{version}.json",
    ]
    ensure_corpus_paths([BASE / name for name in names])
    for name in names:
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes(), name
