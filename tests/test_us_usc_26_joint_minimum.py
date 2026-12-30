"""26 U.S.C. 55, 57, 58, 59 and 6013 hold the House's text, and each part has its own first day.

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
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_usc_26_24_32_152 import FILE
from scripts.repro.us_usc_26_151_642 import Remainder
from scripts.repro.us_usc_26_joint_minimum import (
    ACTS,
    ALSO,
    CHANGES,
    REMAINDERS,
    SCOPES,
    VERSION,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
SECTIONS = ("55", "57", "58", "59", "6013")
#: The House's note begins with these words.
REPEALED = {
    "us/statute/26/57/a/3": "[(3)Repealed.Pub.L.100–647,",
    "us/statute/26/57/a/4": "[(4)Repealed.Pub.L.104–188,",
    "us/statute/26/59/b": "[(b)Repealed.Pub.L.115–97,",
    "us/statute/26/59/f": "[(f)Repealed.Pub.L.115–97,",
    "us/statute/26/6013/e": "[(e)Repealed.Pub.L.105–206,",
}
#: The House's file marks (1) and (2) here as lines, not as items.
LINES = "us/statute/26/55/d/4/B/i/II"
# The House's file prints this sentence behind the clause, in the text of the subparagraph.
CLOSINGS = {
    "us/statute/26/57/a/5/C/iii": (
        "The preceding sentence shall not apply to any refunding bond unless such preceding sentence applied to the "
        "refunded bond (or in the case of a series of refundings, the original bond)."
    ),
}
# Literal, so a change to the script's tables cannot also change what is checked.
DAYS = {
    "1954-08-17": (
        "6013/a 6013/a/1 6013/a/2 6013/a/3 6013/b/1 6013/b/2/A 6013/b/2/C 6013/b/2/D 6013/b/3/A/i "
        "6013/b/3/B 6013/b/4 6013/b/5/B 6013/d/1 6013/d/1/A 6013/d/1/B 6013/d/2 6013/d/3"
    ),
    "1961-01-01": ("6013/f/1/A 6013/f/1/B 6013/f/2/A 6013/f/3 6013/f/3/A 6013/f/3/B"),
    "1975-01-01": (
        "6013/g/3 6013/g/4 6013/g/4/A 6013/g/4/B 6013/g/4/C 6013/g/4/D 6013/g/5/A 6013/g/5/B "
        "6013/g/5/C 6013/g/6 6013/h/1/A 6013/h/1/B 6013/h/1/C 6013/h/2"
    ),
    "1976-01-01": ("6013/g/2"),
    "1977-01-01": ("6013/b/2/B 6013/d 6013/f/4"),
    "1979-03-01": ("6013/g/1/B"),
    "1983-01-01": ("6013/f/1"),
    "1984-01-01": ("6013/c"),
    "1987-01-01": (
        "55/a/1 55/d/1/A/i 55/d/1/A/ii 55/d/1/B/i 55/d/1/B/ii 55/d/2/B 57/a/2/A 57/a/2/B 57/a/2/B/i "
        "57/a/2/B/ii 57/a/2/C 57/a/2/C/i 57/a/2/C/ii 57/a/2/D/i 57/a/5/A 57/a/5/B 57/a/5/C/i "
        "57/a/5/C/ii 57/a/5/C/iv 57/a/5/C/v 57/a/5/C/v/I 57/a/5/C/v/II 57/a/5/C/v/III 57/a/6 57/b "
        "57/b/1 57/b/2 58/a/1 58/a/1/A 58/a/1/B 58/a/2/B 58/a/3 58/b/1 58/b/2 58/c 58/c/1 58/c/1/A "
        "58/c/1/B 58/c/2 59/a/1/B 59/c 59/d 59/d/1 59/d/1/A 59/d/1/B 59/d/2 59/e/2/A 59/e/2/C "
        "59/e/2/D 59/e/2/E 59/e/3 59/e/4 59/e/4/A 59/e/4/B 59/e/4/C 59/e/5 59/e/5/A 59/e/5/B 59/e/6 "
        "59/g 59/h 6013/b/3 6013/b/3/A 6013/b/3/A/ii 6013/b/3/A/iii"
    ),
    "1988-01-01": ("6013/b/5/A/i 6013/b/5/A/ii 6013/b/5/A/iii"),
    "1989-01-01": ("6013/b/5 6013/b/5/A"),
    "1990-01-01": ("59/e/1 59/i"),
    "1990-11-05": ("57/a/2/D 57/a/2/D/ii"),
    "1993-01-01": ("59/a/1/A"),
    "1996-07-31": ("6013/b 6013/b/2"),
    "1997-01-01": ("55/b/3/A 55/b/3/A/i 55/b/3/A/ii 55/b/3/A/ii/I 55/b/3/A/ii/II 55/b/3/E"),
    "1997-08-05": ("6013/g 6013/g/1 6013/g/1/A 6013/g/5 6013/h 6013/h/1"),
    "1998-01-01": (
        "59/a/3 59/a/3/A 59/a/3/A/i 59/a/3/A/ii 59/a/3/A/ii/I 59/a/3/A/ii/II 59/a/3/B 59/a/3/B/i "
        "59/a/3/B/ii 59/j/1 59/j/1/A 59/j/1/B 59/j/2/A"
    ),
    "2001-01-01": ("55/d/1/D"),
    "2003-01-01": ("6013 6013/f 6013/f/2 6013/f/2/B"),
    "2004-01-01": ("55/c/2"),
    "2008-07-31": ("57/a/5/C/iii 57/a/5/C/iii/I 57/a/5/C/iii/II 57/a/5/C/iii/III"),
    "2009-01-01": ("57/a/5 57/a/5/C 57/a/5/C/vi 57/a/5/C/vi/I 57/a/5/C/vi/II 57/a/5/C/vi/III"),
    "2010-09-28": ("57/a/7"),
    "2012-01-01": (
        "55/c/3 55/d/1 55/d/1/A 55/d/1/B 55/d/1/C 55/d/2/A 55/d/2/C 55/d/3/A/i 55/d/3/B/ii 55/d/3/C"
    ),
    "2013-01-01": ("55/b/3/B 55/b/3/C 55/b/3/C/i 55/b/3/C/ii 55/b/3/D"),
    "2014-12-19": ("57 57/a 57/a/1 57/a/2 57/a/2/E 57/a/2/E/i 57/a/2/E/ii 58/b"),
    "2018-01-01": (
        "55/b/1/A 55/b/1/A/i 55/b/1/A/ii 55/b/1/B 55/b/1/C 55/b/3 55/c 55/c/1 55/d/2 55/d/3 55/d/3/A "
        "55/d/3/A/ii 55/d/3/B 55/d/3/B/i 55/d/3/B/iii 55/d/4/A/i 55/d/4/A/i/I 55/d/4/A/i/II "
        "55/d/4/A/ii/I 55/d/4/A/ii/II 55/d/4/A/ii/III 55/d/4/A/iii 55/d/4/B/i/I 55/d/4/B/ii "
        "55/d/4/B/iii 55/d/4/B/iv 59/a/1/C 59/a/2 59/j 59/j/2 59/j/2/B"
    ),
    "2018-03-23": ("58 58/a 58/a/2 58/a/2/A 59/a 59/a/1"),
    "2023-01-01": (
        "55/a 55/a/2 55/b 55/b/1 55/b/1/D 55/b/1/D/i 55/b/1/D/ii 55/b/2 55/b/2/A 55/b/2/A/i "
        "55/b/2/A/ii 55/b/2/B 59/k 59/k/1 59/k/1/A 59/k/1/A/i 59/k/1/A/ii 59/k/1/B 59/k/1/B/i "
        "59/k/1/B/ii 59/k/1/B/ii/I 59/k/1/B/ii/II 59/k/1/C 59/k/1/C/i 59/k/1/C/i/I 59/k/1/C/i/II "
        "59/k/1/C/ii 59/k/1/D 59/k/1/E 59/k/1/E/i 59/k/1/E/ii 59/k/1/E/iii 59/k/2 59/k/2/A 59/k/2/B "
        "59/k/2/B/i 59/k/2/B/ii 59/k/2/B/iii 59/k/2/B/iii/I 59/k/2/B/iii/II 59/k/2/C 59/k/2/D "
        "59/k/2/D/i 59/k/2/D/ii 59/k/2/D/iii 59/k/3 59/k/3/A 59/l 59/l/1 59/l/1/A 59/l/1/A/i "
        "59/l/1/A/i/I 59/l/1/A/i/II 59/l/1/A/ii 59/l/1/B 59/l/1/B/i 59/l/1/B/ii 59/l/2 59/l/3"
    ),
    "2025-01-01": ("59 59/e 59/e/2 59/e/2/B"),
    "2026-01-01": (
        "55 55/d 55/d/4 55/d/4/A 55/d/4/A/ii 55/d/4/A/ii/IV 55/d/4/B 55/d/4/B/i 55/d/4/B/i/II"
    ),
}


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
    """Every numbered part of the sections in the House's file, by citation path, in order."""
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

    sections = {f"/us/usc/t26/s{section}" for section in SECTIONS}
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


def _body_letters(row: dict[str, Any]) -> str:
    return _letters(row["body"])


@cache
def _parts() -> dict[str, dict[str, Any]]:
    """The rows by section and part, without the repealed ones, which have no day."""
    rows = _rows(VERSION).items()
    return {path.removeprefix("us/statute/26/"): r for path, r in rows if path not in REPEALED}


def _printed(elem: ET.Element, path: str) -> str:
    """The House's letters for a row, with the word that is left of each repealed part."""
    text = _letters(_text(elem, "num", "heading"))
    for repealed in REPEALED:
        if repealed.startswith(f"{path}/"):
            note = _letters(_text(_house()[repealed]))
            assert note.startswith(REPEALED[repealed]) and note.endswith("]")
            assert text.count(note) == 1
            text = text.replace(note, f"({repealed.split('/')[-1]})Repealed.")
    return text


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 300
    for path, elem in house.items():
        if path in REPEALED:
            continue
        row = rows[path]
        assert _letters(row["body"]) == _printed(elem, path) + _letters(CLOSINGS.get(path)), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        parts = [p for p in house if p.startswith(f"{path}/")]
        numbers = [_child(house[p], "num").strip().removeprefix("[") for p in parts]
        lines = [line for line in row["body"].split("\n") if line.startswith("(")]
        expected = ["(1)", "(2)"] if path == LINES else numbers
        assert [line.split(")")[0] + ")" for line in lines] == expected, path


def _margin(elem: ET.Element) -> int | None:
    """How far in the House prints a piece of text, from its class (`indent3`) or that of its paragraph."""
    for piece in (elem, *(child for child in elem if _tag(child) == "p")):
        if match := re.search(r"\bindent(\d+)", piece.get("class") or ""):
            return int(match[1])
    return None


def _own_margin(elem: ET.Element) -> int | None:
    return next((_margin(child) for child in elem if _tag(child) in {"chapeau", "content"}), None)


def test_a_last_sentence_that_the_house_prints_behind_its_part_stands_in_the_part_too() -> None:
    """Such a sentence has the margin of the part that was closed before it, not that of the part around."""
    rows, house = _rows(VERSION), _house()
    path_of = {id(elem): path for path, elem in house.items()}
    found = {}
    for path, elem in house.items():
        for before, text in zip(elem, list(elem)[1:], strict=False):
            if _tag(text) != "continuation" or id(before) not in path_of or _margin(text) is None:
                continue
            if _margin(text) == _own_margin(before) != _own_margin(elem):
                found[path_of[id(before)]] = " ".join(_text(text).split())
                assert " ".join(rows[path]["body"].split()).count(found[path_of[id(before)]]) == 1
    assert found == CLOSINGS
    noted = {p for p, r in rows.items() if "at the margin of" in r["metadata"].get("text_note", "")}
    assert noted == set(CLOSINGS)
    for path, sentence in CLOSINGS.items():
        assert rows[path]["body"].endswith(f".\n\n{sentence}"), path


def test_only_a_repealed_part_lost_its_note_in_brackets() -> None:
    rows, house = _rows(VERSION), _house()
    for path in REPEALED:
        row = rows[path]
        assert (row.get("heading"), row["body"]) == (None, "Repealed."), path
        assert "effective_date" not in row["metadata"], path
    for path, row in rows.items():
        held = [p for p in REPEALED if f"{p}/".startswith(f"{path}/")]
        noted = [_letters(note) for note in row["metadata"].get("bracketed_notes", [])]
        assert noted == [_letters(_text(house[p])) for p in held], path


def test_a_footnote_stands_beside_the_text_and_a_part_without_a_number_is_named() -> None:
    footnotes, notes = {}, {}
    for path, row in _rows(VERSION).items():
        part, metadata = path.removeprefix("us/statute/26/"), row["metadata"]
        if "footnotes" in metadata:
            footnotes[part] = [note["text"] for note in metadata["footnotes"]]
        if "text_note" in metadata:
            notes[part] = metadata["text_note"]
    assert footnotes == {
        "55/c/1": ["See References in Text note below."],
        "59/k/3/A": ["So in original."],
    }
    assert set(notes) == {"55/d/4/B/i/II", "57/a/5/C/iii", "59/k/3/A"}
    assert "’(B) addressing the application of this subsection" in _parts()["59/k/3/A"]["body"]


def test_every_part_has_its_own_first_day() -> None:
    days = {part: day for day, parts in DAYS.items() for part in parts.split()}
    assert {part: row["metadata"]["effective_date"] for part, row in _parts().items()} == days
    assert len(days) == 295


def test_a_row_starts_no_earlier_than_any_of_its_parts() -> None:
    rows = _parts()
    for part, row in rows.items():
        for below, other in rows.items():
            if below.startswith(f"{part}/"):
                late = row["metadata"]["effective_date"]
                assert late >= other["metadata"]["effective_date"], (part, below)


def test_a_row_starts_no_earlier_than_the_provision_it_stands_in() -> None:
    """The first day of a provision that an act added to its section holds for all that stands in it."""
    added = {
        "55/b/3": "1997-01-01",
        "55/d/3": "2012-01-01",
        "55/d/4": "2018-01-01",
        "59/k": "2023-01-01",
        "59/l": "2023-01-01",
        "6013/f": "1961-01-01",
        "6013/g": "1975-01-01",
        "6013/h": "1975-01-01",
    }
    for provision, day in added.items():
        days = {
            part: row["metadata"]["effective_date"]
            for part, row in _parts().items()
            if f"{part}/".startswith(f"{provision}/")
        }
        assert len(days) > 2 and min(days.values()) >= day, (provision, days)


def test_the_day_follows_from_the_words_that_the_row_quotes() -> None:
    """Most rows quote a December 31 after which the taxable years begin."""
    counted = 0
    for part, row in _parts().items():
        basis = row["metadata"]["effective_basis"]
        years = re.findall(
            r"“(?:shall apply to|applicable to|shall take effect with respect to) "
            r"taxable years beginning after (?:December|Dec\.) 31, (\d{4})",
            basis,
        )
        if years:
            counted += 1
            assert row["metadata"]["effective_date"] == f"{int(years[-1]) + 1}-01-01", part
    assert counted == 190


@cache
def _section(name: str) -> str:
    """A section of title 26 with its notes, as plain words."""
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        title = ET.fromstring(archive.read("usc26.xml"))
    wanted = f"/us/usc/t26/s{name}"
    elem = next(e for e in title.iter() if _tag(e) == "section" and e.get("identifier") == wanted)
    return " ".join("".join(elem.itertext()).split())


def test_every_sentence_on_a_change_or_a_day_is_printed_by_the_house() -> None:
    for act in ACTS.values():
        assert act.words in _section(act.under)
    for quoted, under in ALSO.values():
        assert quoted in _section(under)
    for change in CHANGES:
        assert change.note in _section(change.part.split("/")[0]), change.part
        law = re.search(r"Pub\. L\. (\d+–\d+)", change.note)
        act = ACTS[change.act]
        named = f"{act.law} {act.words}"
        assert law is None or law[1] in named or change.act.startswith("2018-401"), change


def test_a_sentence_from_another_section_names_the_place() -> None:
    placed = 0
    for part, row in _parts().items():
        basis = row["metadata"]["effective_basis"]
        for act in ACTS.values():
            quoted = re.search(rf"{re.escape(act.law)}([^“]*): “{re.escape(act.words)}”", basis)
            if quoted and act.under != part.split("/")[0]:
                assert f"26 U.S.C. {act.under}" in quoted[0].split("“")[0], part
                placed += 1
    assert placed > 100


def test_every_quotation_in_a_basis_is_closed() -> None:
    for part, row in _parts().items():
        basis = row["metadata"].get("effective_basis", "")
        assert basis.count("“") == basis.count("”"), part


def test_the_and_that_was_struck_in_1976_is_named_where_it_stood() -> None:
    rows = _parts()
    struck = "struck the “and” after “of such death;”"
    changed = "put “or” for “and” between (A) and (B)"
    named = {
        words: {p for p, r in rows.items() if words in r["metadata"].get("effective_basis", "")}
        for words in (struck, changed)
    }
    assert named == {struck: {"6013/d/1/B"}, changed: {"6013/d/1", "6013/d/1/A"}}
    assert "in par. (1)(B) “of such death;” for “of such death; and”" in _section("6013")


def test_the_limit_for_children_says_since_when_it_is_off() -> None:
    """59(j) stands in the Code, but 55(d)(4)(A)(iii) keeps it from applying after 2017."""
    rows = _parts()
    assert rows["55/d/4/A/iii"]["body"] == "subsection (j) of section 59 shall not apply."
    noted = {
        p
        for p, r in rows.items()
        if "26 U.S.C. 55(d)(4)(A)(iii)" in r["metadata"]["effective_basis"]
    }
    assert noted == {part for part in rows if f"{part}/".startswith("59/j/")}


def test_section_6013_starts_with_subtitle_f_and_not_with_chapter_1() -> None:
    """26 U.S.C. 7851(a)(6)(A): the day after the enactment of August 16, 1954."""
    first = {p for p, r in _parts().items() if r["metadata"]["effective_date"] < "1961-01-01"}
    assert {_parts()[p]["metadata"]["effective_date"] for p in first} == {"1954-08-17"}
    assert {"6013/a/3", "6013/d/3"} <= first
    for part in first:
        assert "26 U.S.C. 7851(a)(6)(A): “" in _parts()[part]["metadata"]["effective_basis"], part


def test_the_parts_are_numbered_in_the_order_of_the_law() -> None:
    sections: dict[str, list[int]] = {}
    for path, row in _rows(VERSION).items():
        sections.setdefault("/".join(path.split("/")[:4]), []).append(row["ordinal"])
    assert len(sections) == 5
    for section, (first, *parts) in sections.items():
        assert parts == [first * 1000 + n for n in range(1, len(parts) + 1)], section


def test_the_citations_of_the_notes_stand_apart() -> None:
    linked = {path: _cited(elem) for path, elem in _house().items()}
    for path, row in _rows(VERSION).items():
        metadata = row["metadata"]
        assert metadata["references_to"] == linked[path], path
        assert not set(metadata.get("references_in_notes", [])) & set(linked[path]), path
        found = extract_all(row["body"], jurisdiction="us", source_citation_path=path)
        read = {"/".join(ref.target_citation_path.split("/")[:4]) for ref in found}
        assert read <= set(metadata["references_to"]), path


@pytest.mark.parametrize(
    ("scope", "rows", "left"),
    [(REMAINDERS[0], 2231, 2182), (REMAINDERS[1], 804, 646)],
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
        moved = json.loads(json.dumps(rest[path]).replace(scope.new, scope.old))
        for field, named in (("id", path), ("parent_id", old[path].get("parent_citation_path"))):
            # Where an id was made with the scope's name, it's made with the new one.
            if named and old[path].get(field) == deterministic_provision_id(named, scope.old):
                assert moved[field] == deterministic_provision_id(named, scope.new), path
                moved[field] = old[path][field]
        assert moved == old[path], path


def test_no_path_of_the_older_scopes_is_lost() -> None:
    gone = {path for scope in REMAINDERS for path in _rows(scope.old)} - {
        path for scope in REMAINDERS for path in _rows(scope.new)
    }
    assert len(gone) == 17 + 32 + 43 + 17 + 98
    assert gone <= set(_rows(VERSION))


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
