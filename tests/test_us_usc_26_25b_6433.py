"""26 U.S.C. 25B and 6433 hold the House's text, one numbered part a line, in the law's order.

The House's file is read here with a few lines of its own, not with the corpus's reader.
"""

import json
import zipfile
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.citations import extract_all
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_usc_26_24_32_152 as earlier
from scripts.repro.us_usc_26_25b_6433 import STARTS, VERSION, build_sections

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
NOT_LAW = {"sourceCredit", "notes"}


def _tag(elem: ET.Element) -> str:
    return elem.tag.rsplit("}", 1)[-1]


def _is_law(elem: ET.Element) -> bool:
    """The House's own notes, and the mark and text of a footnote, are no law."""
    footnote = "footnote" in f"{elem.get('type')} {elem.get('class')}".lower()
    return _tag(elem) not in NOT_LAW and not (_tag(elem) in {"note", "ref"} and footnote)


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _house() -> dict[str, ET.Element]:
    """Every numbered part of the two sections in the House's file, by citation path, in order."""
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{earlier.FILE}"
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


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 133
    for path, elem in house.items():
        row = rows[path]
        assert _letters(row["body"]) == _letters(_text(elem, "num", "heading")), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        numbers = [_child(house[p], "num").strip() for p in house if p.startswith(path + "/")]
        lines = row["body"].split("\n")
        assert [line.split(")")[0] + ")" for line in lines if line.startswith("(")] == numbers, path


@pytest.mark.parametrize(
    ("section", "day", "printed"),
    [
        ("25B", "2026-01-01", "taxable years ending after December 31, 2025."),
        ("6433", "2027-01-01", "taxable years beginning after December 31, 2026."),
    ],
)
def test_the_start_of_a_section_is_the_day_after_the_one_its_note_prints(
    section: str, day: str, printed: str
) -> None:
    path = f"us/statute/26/{section}"
    rows = [row for p, row in _rows(VERSION).items() if p == path or p.startswith(path + "/")]
    assert len(rows) == {"25B": 40, "6433": 93}[section]
    for row in rows:
        assert row["metadata"]["effective_date"] == day
        assert printed in row["metadata"]["effective_basis"]
        assert row["metadata"]["publication_name"] == "Online@119-162not155"


def test_the_later_amount_is_told_where_the_text_has_the_earlier_one() -> None:
    rows = _rows(VERSION)
    noted = {path for path, row in rows.items() if "later_amendment_note" in row["metadata"]}
    assert noted == {"us/statute/26/25B", "us/statute/26/25B/a"}
    for path in noted:
        assert "do not exceed $2,000." in rows[path]["body"]
        assert "$2,100" not in rows[path]["body"]
        assert "inserting “$2,100”" in rows[path]["metadata"]["later_amendment_note"]


@pytest.mark.parametrize(
    ("part", "above", "sentence"),
    [
        (
            "b/2",
            "b",
            "If any reduction determined under this paragraph is not a whole percentage point, such "
            "reduction shall be rounded to the next lowest whole percentage point.",
        ),
        (
            "d/1",
            "d",
            "Such term shall not include any amount attributable to a payment under subsection (a)(2).",
        ),
    ],
)
def test_a_paragraph_names_the_sentence_that_stands_behind_it(
    part: str, above: str, sentence: str
) -> None:
    rows, root = _rows(VERSION), "us/statute/26/6433"
    assert sentence in rows[f"{root}/{above}"]["body"].split("\n")
    assert sentence not in rows[f"{root}/{part}"]["body"]
    note = rows[f"{root}/{part}"]["metadata"]["text_note"]
    assert f"in the text of {root}/{above} and not in this one" in note
    assert " ".join(sentence.split()[:8]) in note
    noted = {path for path, row in rows.items() if "text_note" in row["metadata"]}
    assert noted == {f"{root}/b/2", f"{root}/d/1"}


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


def test_a_citation_from_the_notes_is_no_citation_of_the_law() -> None:
    rows = _rows(VERSION)
    for section in STARTS:
        metadata = rows[f"us/statute/26/{section}"]["metadata"]
        assert metadata["references_to"] == []
        assert metadata["references_in_notes"]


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
