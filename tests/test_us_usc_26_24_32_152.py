"""26 U.S.C. 24, 32 and 152 hold the House's text, one numbered part a line.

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
from scripts.repro.us_usc_26_24_32_152 import (
    FILE,
    REPEALED,
    STARTS,
    VERSION,
    _finished,
    build_sections,
    table_lines,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
NOT_LAW = {"sourceCredit", "notes"}


def _tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _house() -> dict[str, ET.Element]:
    """Every numbered part of the three sections in the House's file, by citation path, in order."""
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        title = ET.fromstring(archive.read("usc26.xml"))
    parts: dict[str, ET.Element] = {}

    def read(elem: ET.Element) -> None:
        if _tag(elem) in LEVELS:
            parts["us/statute/26/" + elem.attrib["identifier"].removeprefix("/us/usc/t26/s")] = elem
        for child in elem:
            if _tag(child) not in NOT_LAW:
                read(child)

    sections = {f"/us/usc/t26/s{section}" for section in STARTS}
    for elem in title.iter():
        if _tag(elem) == "section" and elem.get("identifier") in sections:
            read(elem)
    return parts


def _text(elem: ET.Element, *leave_out: str) -> str:
    text = elem.text or ""
    for child in elem:
        if _tag(child) not in {*NOT_LAW, *leave_out}:
            text += _text(child)
        text += child.tail or ""
    return text


def _cited(elem: ET.Element) -> list[str]:
    """The sections of the U.S. Code that the law's own words link to."""

    def links(part: ET.Element) -> list[str]:
        own = [part.get("href", "")] if _tag(part) == "ref" else []
        return own + [link for c in part if _tag(c) not in {*NOT_LAW, "note"} for link in links(c)]

    found = (re.match(r"/us/usc/t([^/]+)/s([^/]+)", link) for link in links(elem))
    return sorted({f"us/statute/{match[1]}/{match[2]}" for match in found if match})


def _child(elem: ET.Element, tag: str) -> str:
    return next((_text(child) for child in elem if _tag(child) == tag), "")


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


def _without_table_marks(body: str) -> str:
    """The rows write a table with bars and one line of dashes under its head."""
    return re.sub(r"\| -{3,}(?: +\| -{3,})* +\|", "", body).replace("|", "")


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 339
    for path, elem in house.items():
        row = rows[path]
        text = _letters(_text(elem, "num", "heading"))
        heading = _child(elem, "heading")
        for note in row["metadata"].get("bracketed_notes", []):
            # The one change: what is repealed says so without the House's note in brackets.
            if path in REPEALED:
                assert _letters(note) == _letters(_child(elem, "num") + heading)
                text, heading = "Repealed.", ""
            else:
                assert text.count(_letters(note)) == 1
                text = text.replace(_letters(note), f"{note[1:4]}Repealed.")
        assert _letters(_without_table_marks(row["body"])) == text, path
        assert _letters(row.get("heading")) == _letters(heading), path
        numbers = [_child(house[p], "num").strip(" [") for p in house if p.startswith(path + "/")]
        lines = row["body"].split("\n")
        assert [line.split(")")[0] + ")" for line in lines if line.startswith("(")] == numbers, path


def test_only_the_repealed_parts_lost_a_note() -> None:
    rows = _rows(VERSION)
    noted = {path: row["metadata"].get("bracketed_notes") for path, row in rows.items()}
    notes = [
        "[(g) Repealed. Pub. L. 111–226, title II, § 219(a)(2) , Aug. 10, 2010 , 124 Stat. 2403 ]",
        "[(h) Repealed. Pub. L. 107–16, title III, § 303(c) , June 7, 2001 , 115 Stat. 55 ]",
    ]
    assert {path: note for path, note in noted.items() if note} == {
        "us/statute/26/32": notes,
        REPEALED[0]: notes[:1],
        REPEALED[1]: notes[1:],
    }
    section = rows["us/statute/26/32"]["body"].split("\n")
    assert [line for line in section if "Repealed" in line] == ["(g) Repealed.", "(h) Repealed."]


@pytest.mark.parametrize(
    ("section", "day", "printed"),
    [
        ("24", "2025-01-01", "beginning after December 31, 2024."),
        ("32", "2021-01-01", "beginning after December 31, 2020."),
        ("152", "2019-01-01", "executed after Dec. 31, 2018,"),
    ],
)
def test_the_start_of_a_section_is_the_day_after_the_one_its_note_prints(
    section: str, day: str, printed: str
) -> None:
    path = f"us/statute/26/{section}"
    for row in _rows(VERSION).values():
        if row["citation_path"] in REPEALED:
            assert "effective_date" not in row["metadata"]
        elif row["citation_path"] == path or row["citation_path"].startswith(path + "/"):
            assert row["metadata"]["effective_date"] == day
            assert printed in row["metadata"]["effective_basis"]
            assert row["metadata"]["publication_name"] == "Online@119-162not155"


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
    assert noted == ["us/statute/26/24", "us/statute/26/32", "us/statute/26/152"]


def test_a_table_has_one_line_for_each_of_its_rows() -> None:
    rows, house = _rows(VERSION), _house()
    tables = {path: [e for e in elem.iter() if _tag(e) == "tr"] for path, elem in house.items()}
    assert [path for path, trs in tables.items() if trs] == [
        "us/statute/26/32",
        "us/statute/26/32/b",
        "us/statute/26/32/b/1",
        "us/statute/26/32/b/2",
        "us/statute/26/32/b/2/A",
    ]
    for path, trs in tables.items():
        lines = [line for line in rows[path]["body"].split("\n") if "|" in line]
        lines = [line for line in lines if not line.startswith("| ---")]
        assert [_letters(line.replace("|", "")) for line in lines] == [
            _letters("".join(tr.itertext())) for tr in trs
        ], path


def test_only_line_breaks_change_in_a_table() -> None:
    flat = "Rates: | a | b | | --- | ---- | | 1 | 2 | | | 3 |"
    lines = "Rates:\n| a | b |\n| --- | ---- |\n| 1 | 2 |\n| | 3 |"
    assert table_lines(f"(1) Text.\n{flat}\n(2) More.") == f"(1) Text.\n{lines}\n(2) More."
    for other in (flat + " And so on.", flat.replace("| 3 |", "| 3 | 4 |")):
        with pytest.raises(ValueError, match="a table of another form"):
            table_lines(other)


def test_a_repealed_part_without_its_note_in_brackets_stops_the_build() -> None:
    from axiom_corpus.corpus.models import ProvisionRecord

    rows = [ProvisionRecord.from_mapping(row) for row in _rows(VERSION).values()]
    with pytest.raises(ValueError, match="isn't a note in brackets"):
        _finished(tuple(rows))


def test_the_scope_rebuilds_to_the_same_bytes(tmp_path: Path) -> None:
    build_sections(BASE, tmp_path, ROOT / ".axiom/corpus-locks")
    names = [
        f"provisions/us/statute/{VERSION}.jsonl",
        f"inventory/us/statute/{VERSION}.json",
        f"coverage/us/statute/{VERSION}.json",
    ]
    ensure_corpus_paths([BASE / name for name in names])
    for name in names:
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes(), name
