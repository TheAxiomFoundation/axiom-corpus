"""26 U.S.C. 62, 139M and 165 hold the House's text, and each part has its own first day.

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
from scripts.repro.us_usc_26_losses_educators import (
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
SECTIONS = ("62", "139M", "165")
#: The parts that the House prints as a note in brackets, and how each note begins.
REPEALED = {
    "us/statute/26/62/a/8": "[(8)Repealed.Pub.L.104–188,",
    "us/statute/26/62/a/10": "[(10)Repealed.Pub.L.115–97,",
    "us/statute/26/62/a/14": "[(14)Repealed.Pub.L.113–295,",
    "us/statute/26/62/a/18": "[(18)Repealed.Pub.L.116–260,",
}
# Literal, so a change to the script's tables cannot also change what is checked.
DAYS = {
    "1954-01-01": (
        "62/a/1 62/a/3 62/a/4 62/a/5 165/a 165/b 165/c/1 165/c/2 165/e 165/f 165/g/1 165/g/2 165/g/2/A "
        "165/g/2/B 165/g/2/C 165/g/3/B 165/m/1 165/m/2"
    ),
    "1958-09-02": "165/m/5",
    "1958-09-03": "165/m 165/m/3 165/m/4",
    "1977-01-01": "62/a/9",
    "1980-01-01": "62/a/11",
    "1980-12-29": "62/a/12",
    "1982-01-01": (
        "62/a/7 165/k/1 165/k/2 165/l 165/l/1 165/l/1/A 165/l/1/B 165/l/2 165/l/2/A 165/l/2/B 165/l/2/C "
        "165/l/2/D 165/l/3 165/l/3/A 165/l/3/B 165/l/3/C 165/l/3/D 165/l/4 165/l/5 165/l/5/A 165/l/5/B "
        "165/l/5/B/i 165/l/5/B/ii 165/l/6 165/l/6/A 165/l/6/B 165/l/7"
    ),
    "1983-01-01": "165/h/4/D 165/i/2 165/i/3 165/j/1 165/j/2/B 165/j/3/A 165/j/3/B 165/j/3/C 165/j/3/D",
    "1984-01-01": (
        "62/a/6 165/c 165/c/3 165/h/2 165/h/2/A 165/h/2/A/i 165/h/2/A/ii 165/h/2/B 165/h/2/B/i "
        "165/h/2/B/ii 165/h/3/A 165/h/4/A 165/h/4/B 165/h/4/C 165/j/3"
    ),
    "1985-01-01": "165/g 165/g/3 165/g/3/A",
    "1987-01-01": (
        "62/a/2/A 62/a/2/B 62/a/2/C 62/b 62/b/1 62/b/1/A 62/b/1/B 62/b/1/C 62/b/2 62/b/3 62/b/3/A "
        "62/b/3/B 62/b/3/B/i 62/b/3/B/ii 62/b/3/C 62/b/3/D 165/h/4 165/h/4/E"
    ),
    "1989-01-01": "62/c 62/c/1 62/c/2",
    "1990-11-05": "62/a/13",
    "1994-01-01": "62/a/15",
    "1998-01-01": "62/a/17",
    "2000-12-21": "62/a/16",
    "2002-01-01": "62/d/2",
    "2003-01-01": "62/a/2/E",
    "2004-01-01": "62/a/19",
    "2004-10-04": "165/k",
    "2004-10-23": (
        "62/e/3 62/e/4 62/e/5 62/e/6 62/e/7 62/e/8 62/e/9 62/e/10 62/e/11 62/e/12 62/e/13 62/e/14 62/e/15 "
        "62/e/16 62/e/17 62/e/18 62/e/18/i 62/e/18/ii"
    ),
    "2012-03-19": "165/j 165/j/2 165/j/2/A",
    "2014-12-19": "165/h/3 165/h/3/B 165/i 165/i/1 165/i/4 165/i/5 165/i/5/A 165/i/5/B",
    "2016-01-01": "62/a/2/D/i 62/a/2/D/ii 62/d/3/A",
    "2018-01-01": (
        "62/a/21 62/a/21/A 62/a/21/A/i 62/a/21/A/ii 62/a/21/A/ii/I 62/a/21/A/ii/II 62/a/21/A/ii/III "
        "62/a/21/B 62/d/3 62/d/3/B 165/h/5/B/ii"
    ),
    "2018-03-23": "62/a/20 62/e/1",
    "2019-12-20": "62/e 62/e/2",
    "2025-01-01": (
        "165/h/1 165/h/6 165/h/6/A 165/h/6/A/i 165/h/6/A/ii 165/h/6/B 165/h/6/B/i 165/h/6/B/ii 165/h/6/C "
        "165/h/6/C/i 165/h/6/C/ii 165/h/6/C/iii 165/h/6/C/iv"
    ),
    "2026-01-01": (
        "62 62/a 62/a/2 62/a/2/D 62/d 62/d/1 62/d/1/A 62/d/1/B 62/d/1/B/i 62/d/1/B/i/I 62/d/1/B/i/II "
        "62/d/1/B/ii 139M 139M/a 139M/b 139M/b/1 139M/b/2 139M/c 139M/c/1 139M/c/2 165 165/d 165/d/1 "
        "165/d/1/A 165/d/1/B 165/d/2 165/h 165/h/5 165/h/5/A 165/h/5/B 165/h/5/B/i 165/h/5/C 165/h/5/C/i "
        "165/h/5/C/ii"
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


@cache
def _parts() -> dict[str, dict[str, Any]]:
    """The rows by section and part."""
    return {path.removeprefix("us/statute/26/"): row for path, row in _rows(VERSION).items()}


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
    assert len(rows) == 86 + 8 + 112
    for path, elem in house.items():
        if path in REPEALED:
            continue
        row = rows[path]
        assert _letters(row["body"]) == _printed(elem, path), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        parts = [p for p in house if p.startswith(f"{path}/")]
        numbers = [_child(house[p], "num").strip().removeprefix("[") for p in parts]
        lines = [line for line in row["body"].split("\n") if line.startswith("(")]
        assert [line.split(")")[0] + ")" for line in lines] == numbers, path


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


def test_the_words_of_2026_stand_in_the_rows() -> None:
    """Pub. L. 119-108 of September 11 and Pub. L. 119-111 of September 18, 2026. The older rows lack them."""
    rows = _parts()
    assert rows["62/a/2/D"]["heading"] == (
        "Certain expenses of early childhood, elementary, and secondary school teachers"
    )
    assert (
        "who is an early childhood or kindergarten through grade 12 teacher"
        in (rows["62/d/1/A"]["body"])
    )
    assert rows["62/d/1/B/i"]["body"].startswith(
        "in the case of early childhood education, any school or childcare facility which—"
    )
    assert (
        "exceeds $100 ($500 in the case of any qualified disaster-related personal casualty"
        in (rows["165/h/1"]["body"])
    )
    assert rows["165/h/6/A/i"]["body"] == "such qualified net disaster loss, and"
    assert rows["139M/a"]["body"] == (
        "Gross income shall not include any amount received by an individual as a qualified wildfire relief "
        "payment."
    )
    old = {**_rows(REMAINDERS[0].old), **_rows(REMAINDERS[1].old)}
    assert "early childhood" not in old["us/statute/26/62"]["body"]
    assert "net disaster loss" not in old["us/statute/26/165"]["body"]
    assert "us/statute/26/139M" not in old


def test_the_row_that_63_b_8_names_is_here() -> None:
    """26 U.S.C. 63(b)(8) takes the qualified net disaster loss "as defined in section 165(h)(6)(B)"."""
    row = _parts()["165/h/6/B"]
    assert row["heading"] == "Qualified net disaster loss"
    assert row["metadata"]["effective_date"] == "2025-01-01"


def test_a_quotation_that_is_cut_short_is_closed() -> None:
    for part in ("62/a/2/D/i", "62/a/2/D/ii"):
        basis = _parts()[part]["metadata"]["effective_basis"]
        assert "“educator in connection with books, supplies …” The note goes on: " in basis
        assert basis.count("“") == basis.count("”"), part


def test_every_part_has_its_own_first_day() -> None:
    days = {part: day for day, parts in DAYS.items() for part in parts.split()}
    dated = {
        part: row["metadata"]["effective_date"]
        for part, row in _parts().items()
        if f"us/statute/26/{part}" not in REPEALED
    }
    assert dated == days
    assert len(days) == 206 - 4


def test_a_row_starts_no_earlier_than_any_of_its_parts() -> None:
    days = {p: r["metadata"].get("effective_date", "") for p, r in _parts().items()}
    for part, late in days.items():
        for below, day in days.items():
            if below.startswith(f"{part}/"):
                assert late >= day, (part, below)


def test_a_row_starts_no_earlier_than_the_provision_it_stands_in() -> None:
    """The first day of a provision that an act added to its section holds for all that stands in it."""
    added = {
        "62/b": "1987-01-01",
        "62/d": "2002-01-01",
        "62/d/3": "2016-01-01",
        "62/e": "2004-10-23",
        "139M": "2026-01-01",
        "165/h": "1983-01-01",
        "165/h/5": "2018-01-01",
        "165/h/6": "2025-01-01",
        "165/i": "1962-01-01",
        "165/j": "1983-01-01",
        "165/k": "1982-01-01",
        "165/l": "1982-01-01",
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
        years = re.findall(
            r"“(?:shall )?(?:apply|applies|applicable) (?:only )?(?:to|with respect to) (?:[a-z ]+ in )?taxable years "
            r"beginning after Dec(?:ember|\.) 31, (\d{4})",
            row["metadata"].get("effective_basis", ""),
        )
        if years:
            counted += 1
            assert row["metadata"]["effective_date"] == f"{int(years[-1]) + 1}-01-01", part
    assert counted == 139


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
        for words in (change.note, *re.findall("“([^”]*)”", change.more)):
            assert words in _section(change.part.split("/")[0]), (change.part, words)
        law = re.search(r"Pub\. L\. (\d+–\d+)", change.note)
        act = ACTS[change.act]
        assert law is None or law[1] in f"{act.law} {act.words}", change


def test_a_sentence_from_another_section_names_the_place() -> None:
    placed = 0
    for part, row in _parts().items():
        basis = row["metadata"].get("effective_basis", "")
        for act in ACTS.values():
            quoted = re.search(rf"{re.escape(act.law)}([^“]*): “{re.escape(act.words)}”", basis)
            if quoted and act.under != part.split("/")[0]:
                assert f"26 U.S.C. {act.under}" in quoted[0].split("“")[0], part
                placed += 1
    assert placed > 40


def test_the_parts_are_numbered_in_the_order_of_the_law() -> None:
    sections: dict[str, list[int]] = {}
    for path, row in _rows(VERSION).items():
        sections.setdefault("/".join(path.split("/")[:4]), []).append(row["ordinal"])
    assert len(sections) == 3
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
        # The corpus's reader of citations stops at the dash of 15 U.S.C. 78u–6 and 42 U.S.C. 2000e–2.
        before_dash = {link.split("–")[0] for link in metadata["references_to"]}
        assert read <= set(metadata["references_to"]) | before_dash, path


@pytest.mark.parametrize(
    ("scope", "rows", "left"),
    [(REMAINDERS[0], 2162, 2109), (REMAINDERS[1], 584, 484)],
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
    assert len(gone) == 53 + 100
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
