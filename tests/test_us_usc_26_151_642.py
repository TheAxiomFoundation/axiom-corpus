"""26 U.S.C. 151 and 642 hold the House's text, one numbered part a line, and only one scope holds them.

The House's file is read here with a few lines of its own, not with the corpus's reader.
"""

import json
import re
import zipfile
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_usc_26_24_32_152 import FILE
from scripts.repro.us_usc_26_151_642 import (
    REMAINDERS,
    SCOPES,
    STARTS,
    VERSION,
    Remainder,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}


def _tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def _is_law(elem: ET.Element) -> bool:
    """The House's notes, its footnotes and their marks are no law.

    151(d)(3)(B) repeats the mark of (A) as a raised number. The two sections have no other one.
    """
    footnote = "footnote" in f"{elem.get('type')} {elem.get('class')}".lower()
    return _tag(elem) not in {"note", "notes", "sourceCredit", "sup"} and not footnote


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _house() -> dict[str, ET.Element]:
    """Every numbered part of the two sections in the House's file, by citation path, in order."""
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        title = ET.fromstring(archive.read("usc26.xml"))
    parts: dict[str, ET.Element] = {}

    def read(elem: ET.Element) -> None:
        if _tag(elem) in LEVELS:
            parts["us/statute/26/" + elem.attrib["identifier"].removeprefix("/us/usc/t26/s")] = elem
        for child in elem:
            if _is_law(child):
                read(child)

    sections = {f"/us/usc/t26/s{section}" for section in STARTS}
    for elem in title.iter():
        if _tag(elem) == "section" and elem.get("identifier") in sections:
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
    assert len(rows) == 78
    for path, elem in house.items():
        row = rows[path]
        assert _letters(row["body"]) == _letters(_text(elem, "num", "heading")), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        numbers = [_child(house[p], "num").strip() for p in house if p.startswith(path + "/")]
        lines = row["body"].split("\n")
        assert [line.split(")")[0] + ")" for line in lines if line.startswith("(")] == numbers, path


def test_a_footnote_stands_beside_the_text() -> None:
    notes = {
        path: [note["text"] for note in row["metadata"]["footnotes"]]
        for path, row in _rows(VERSION).items()
        if "footnotes" in row["metadata"]
    }
    assert notes == {
        "us/statute/26/151/d/3/A": ["See References in Text note below."],
        "us/statute/26/151/d/3/B": ["See References in Text note below."],
        "us/statute/26/642/b/2/C/i/I": ["See References in Text note below."],
        "us/statute/26/642/b/2/C/iii/II": ["So in original."],
    }


@pytest.mark.parametrize(
    ("section", "rows", "day", "printed"),
    [
        ("151", 30, "2025-01-01", "taxable years beginning after December 31, 2024."),
        ("642", 48, "2018-01-01", "taxable years beginning after Dec. 31, 2017, see"),
    ],
)
def test_the_start_of_a_section_is_the_day_after_the_one_its_note_prints(
    section: str, rows: int, day: str, printed: str
) -> None:
    own = [row for path, row in _rows(VERSION).items() if path.split("/")[3] == section]
    assert len(own) == rows
    for row in own:
        corrected = "“other than” for “other then”" in row["metadata"]["effective_basis"]
        assert row["metadata"]["effective_date"] == ("2018-03-23" if corrected else day)
        assert printed in row["metadata"]["effective_basis"]
        assert row["metadata"]["publication_name"] == "Online@119-162not155"


def test_the_corrected_word_is_told_where_it_stands() -> None:
    told = [
        path
        for path, row in _rows(VERSION).items()
        if "“other than” for “other then”" in row["metadata"]["effective_basis"]
    ]
    assert told == ["us/statute/26/642", "us/statute/26/642/c", "us/statute/26/642/c/1"]
    # Subsection (c)(2) has the words in another sentence, which that act didn't change.
    sentence = "In the case of an estate or trust (other than a trust"
    with_the_word = [path for path, row in _rows(VERSION).items() if sentence in row["body"]]
    assert with_the_word == told
    assert _rows(VERSION)["us/statute/26/642/b"]["metadata"]["effective_date"] == "2018-01-01"


def test_the_parts_are_numbered_in_the_order_of_the_law() -> None:
    sections: dict[str, list[int]] = {}
    for path, row in _rows(VERSION).items():
        sections.setdefault("/".join(path.split("/")[:4]), []).append(row["ordinal"])
    for section, (first, *parts) in sections.items():
        assert parts == [first * 1000 + n for n in range(1, len(parts) + 1)], section
        # A larger number loses its last digits in JavaScript, which sorts the parts on the site.
        assert parts[-1] < 2**53


def test_no_citation_that_the_extractor_reads_in_the_text_is_missing() -> None:
    for path, row in _rows(VERSION).items():
        found = extract_all(row["body"], jurisdiction="us", source_citation_path=path)
        read = {"/".join(ref.target_citation_path.split("/")[:4]) for ref in found}
        assert read <= set(row["metadata"]["references_to"]), path


def test_a_section_keeps_the_citations_of_its_notes_apart() -> None:
    linked = {path: _cited(elem) for path, elem in _house().items()}
    for path, row in _rows(VERSION).items():
        assert row["metadata"]["references_to"] == linked[path], path
        assert not set(row["metadata"].get("references_in_notes", [])) & set(linked[path]), path
    noted = [
        path for path, row in _rows(VERSION).items() if "references_in_notes" in row["metadata"]
    ]
    assert noted == ["us/statute/26/151", "us/statute/26/642"]


@pytest.mark.parametrize(
    ("scope", "rows", "left"), [(REMAINDERS[0], 2453, 2313), (REMAINDERS[1], 155, 107)]
)
def test_an_older_scope_lost_the_declared_sections_and_nothing_else(
    scope: Remainder, rows: int, left: int
) -> None:
    old, rest = _rows(scope.old), _rows(scope.new)
    kept = [path for path in old if "/".join(path.split("/")[:4]) not in scope.left_out]
    assert list(rest) == kept
    assert (len(old), len(rest)) == (rows, left)
    assert not set(rest) & set(_rows(VERSION))
    for path in kept:
        assert json.dumps(rest[path]).replace(scope.new, scope.old) == json.dumps(old[path])


def test_no_path_of_the_older_scopes_is_lost() -> None:
    own = {path for scope in REMAINDERS for path in _rows(scope.old)} - {
        path for scope in REMAINDERS for path in _rows(scope.new)
    }
    here = {path for path in own if path.split("/")[3] in STARTS}
    assert here and here <= set(_rows(VERSION))
    # The other four sections stand in the scopes of two other scripts of the same day.
    assert {path.split("/")[3] for path in own - here} == {"24", "25B", "32", "152"}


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
