"""26 U.S.C. 1, 67, 641, 651, 652, 661 and 662 hold the House's text, and each part has its own first day.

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
from scripts.repro.us_usc_26_151_642 import Remainder
from scripts.repro.us_usc_26_trust_days import (
    ACTS,
    CHANGES,
    FOR_TRUSTS,
    REMAINDERS,
    SCOPES,
    VERSION,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
SECTIONS = ("1", "67", "641", "651", "652", "661", "662")
REPEALED = "us/statute/26/1/j/4"
# Literal, so a change to the script's tables cannot also change what is checked.
DAYS = {
    "1954-01-01": (
        "641/a/1 641/a/2 641/a/3 641/a/4 651 651/a 651/a/1 651/a/2 651/b 652/a 652/c 661/a "
        "661/a/1 661/a/2 661/c 662/a 662/a/1 662/a/2 662/a/2/A 662/a/2/B 662/c"
    ),
    "1977-01-01": ("641/a 652 652/b 661 661/b 662 662/b"),
    "1987-01-01": (
        "1/f/2/B 1/f/2/C 1/f/4 1/f/5 1/g/1 1/g/1/A 1/g/1/B 1/g/1/B/i 1/g/1/B/ii 1/g/2/B 1/g/3/A "
        "1/g/3/A/i 1/g/3/A/ii 1/g/3/B 1/g/3/C 1/g/4/A 1/g/4/A/i 1/g/4/A/ii 1/g/4/A/ii/I "
        "1/g/4/A/ii/II 1/g/4/B 1/g/5 1/g/5/A 1/g/5/B 1/g/6 67/a 67/b/1 67/b/2 67/b/3 67/b/4 "
        "67/b/5 67/b/6 67/b/7 67/b/8 67/b/9 67/b/10 67/b/11 67/b/12 67/d 67/d/1 67/d/2 67/e "
        "67/e/1 67/e/2"
    ),
    "1988-01-01": (
        "67/c 67/c/1 67/c/2 67/c/2/A 67/c/2/B 67/c/2/B/i 67/c/2/B/i/I 67/c/2/B/i/II "
        "67/c/2/B/i/III 67/c/2/B/ii 67/c/3 67/c/3/A 67/c/3/B"
    ),
    "1989-01-01": ("1/g/7/A/i 1/g/7/A/iii 1/g/7/A/iv 1/g/7/B/ii/I 1/g/7/B/iii 1/g/7/C"),
    "1991-01-01": ("1/f/7/A"),
    "1993-01-01": ("1/a 1/a/1 1/a/2 1/b 1/c 1/d 1/e 1/e/1 1/e/2 1/f/1"),
    "1996-01-01": ("1/g/7/A 1/g/7/A/ii 1/g/7/B/i"),
    "1997-01-01": (
        "1/h/1/A/i 1/h/1/A/ii/II 1/h/1/B/ii 1/h/1/E/ii 1/h/1/E/ii/I 1/h/1/E/ii/II 1/h/1/F 1/h/2 "
        "1/h/5/B 1/h/6/B 1/h/8 1/h/9 1/h/10/A 1/h/10/B 1/h/10/C 1/h/10/D 1/h/10/E 1/h/10/F "
        "1/h/10/G 641/b 641/c/1 641/c/1/A 641/c/1/B 641/c/2/A 641/c/2/B 641/c/2/C/i 641/c/2/C/ii "
        "641/c/2/C/iii 641/c/2/D 641/c/3 641/c/3/A 641/c/3/B 641/c/4 641/c/5"
    ),
    "1997-08-06": ("1/g/3"),
    "1998-01-01": (
        "1/h/4 1/h/4/A 1/h/4/A/i 1/h/4/A/ii 1/h/4/B 1/h/4/B/i 1/h/4/B/ii 1/h/4/B/iii 1/h/5 "
        "1/h/5/A 1/h/6/A/i"
    ),
    "2000-12-21": ("67/f"),
    "2000-12-22": ("1/h/7 1/h/7/A 1/h/7/B"),
    "2001-01-01": (
        "1/h/1/A 1/h/1/A/ii 1/h/1/A/ii/I 1/h/1/B/i 1/i/1/A 1/i/1/A/i 1/i/1/A/ii 1/i/1/B/ii "
        "1/i/1/B/iii 1/i/4"
    ),
    "2003-01-01": (
        "1/f/7 1/f/7/B 1/h/1/E 1/h/1/E/i 1/h/3 1/h/3/A 1/h/3/A/i 1/h/3/A/ii 1/h/3/B 1/h/11/A "
        "1/h/11/B 1/h/11/B/i 1/h/11/B/i/I 1/h/11/B/i/II 1/h/11/B/ii 1/h/11/B/ii/I 1/h/11/B/ii/II "
        "1/h/11/B/ii/III 1/h/11/B/iii 1/h/11/B/iii/I 1/h/11/B/iii/II 1/h/11/C/i 1/h/11/C/i/I "
        "1/h/11/C/i/II 1/h/11/C/ii 1/h/11/C/iv 1/h/11/D 1/h/11/D/i 1/h/11/D/ii 1/h/11/D/iii"
    ),
    "2004-01-01": ("1/f/8 1/f/8/A 1/f/8/B 1/i/1/B 1/i/1/B/i 1/i/1/C/ii"),
    "2004-10-04": (
        "1/g/7 1/g/7/B 1/g/7/B/ii 1/g/7/B/ii/II 1/h/6 1/h/6/A 1/h/6/A/ii 1/h/6/A/ii/I 1/h/6/A/ii/II"
    ),
    "2005-01-01": ("1/h/10 1/h/11/C/iii/I"),
    "2006-01-01": ("1/g/2/C 1/g/4 1/g/4/C"),
    "2007-01-01": ("641/c/2/C 641/c/2/C/iv"),
    "2007-05-26": ("1/g 1/g/2 1/g/2/A 1/g/2/A/i 1/g/2/A/ii 1/g/2/A/ii/I 1/g/2/A/ii/II"),
    "2013-01-01": (
        "1/h/1 1/h/1/B 1/h/1/C 1/h/1/C/i 1/h/1/C/ii 1/h/1/C/ii/I 1/h/1/C/ii/II 1/h/1/D 1/i/2 "
        "1/i/2/A 1/i/2/B 1/i/2/C 1/i/3/A 1/i/3/A/i 1/i/3/A/i/I 1/i/3/A/i/II 1/i/3/A/ii 1/i/3/B "
        "1/i/3/B/i 1/i/3/B/ii 1/i/3/B/iii 1/i/3/B/iv"
    ),
    "2017-12-23": ("1/h 1/h/11 1/h/11/C 1/h/11/C/iii 1/h/11/C/iii/II"),
    "2018-01-01": (
        "1/f 1/f/2 1/f/2/A 1/f/2/A/i 1/f/2/A/ii 1/f/3 1/f/3/A 1/f/3/A/i 1/f/3/A/ii 1/f/3/B "
        "1/f/3/B/i 1/f/3/B/ii 1/f/3/C 1/f/6 1/f/6/A 1/f/6/B 1/i 1/i/1 1/i/1/C 1/i/1/C/i 1/i/3 "
        "1/i/3/C 1/j/1/A 1/j/1/B 1/j/2 1/j/2/A 1/j/2/B 1/j/2/C 1/j/2/D 1/j/2/E 1/j/2/F 1/j/3/A "
        "1/j/3/B/ii 1/j/3/B/iii 1/j/5 1/j/5/A 1/j/5/A/i 1/j/5/A/ii 1/j/5/B 1/j/5/B/i 1/j/5/B/i/I "
        "1/j/5/B/i/II 1/j/5/B/i/III 1/j/5/B/i/IV 1/j/5/B/ii 1/j/5/B/ii/I 1/j/5/B/ii/II "
        "1/j/5/B/ii/III 1/j/5/B/ii/IV 1/j/5/C 1/j/5/C/i 1/j/5/C/ii 1/j/6 641 641/c 641/c/2 "
        "641/c/2/E 641/c/2/E/i 641/c/2/E/ii"
    ),
    "2026-01-01": (
        "1 1/j 1/j/1 1/j/3 1/j/3/B 1/j/3/B/i 67 67/b 67/b/13 67/g 67/g/1 67/g/1/A 67/g/1/B "
        "67/g/1/C 67/g/2 67/h"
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
    """A row's letters without the marks of its tables: the rules under the heads and the bars."""
    lines = [line for line in row["body"].split("\n") if not re.fullmatch(r"\|[ |-]+\|", line)]
    assert "|" not in "".join(line for line in lines if not line.startswith("|"))
    return _letters("".join(lines).replace("|", ""))


def _count(elem: ET.Element, tag: str) -> int:
    return (_tag(elem) == tag) + sum(_count(child, tag) for child in elem if _is_law(child))


@cache
def _parts() -> dict[str, dict[str, Any]]:
    """The rows by section and part, without the repealed one, which has no day."""
    rows = _rows(VERSION).items()
    return {path.removeprefix("us/statute/26/"): r for path, r in rows if path != REPEALED}


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 327
    for path, elem in house.items():
        if REPEALED.startswith(path):
            continue
        row = rows[path]
        assert _body_letters(row) == _letters(_text(elem, "num", "heading")), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        numbers = [_child(house[p], "num").strip() for p in house if p.startswith(path + "/")]
        lines = row["body"].split("\n")
        assert [line.split(")")[0] + ")" for line in lines if line.startswith("(")] == numbers, path


def test_only_the_repealed_paragraph_lost_its_note_in_brackets() -> None:
    rows, house = _rows(VERSION), _house()
    note = _letters(_text(house[REPEALED]))
    assert note.startswith("[(4)Repealed.Pub.L.116–94,") and note.endswith("]")
    for path in ("us/statute/26/1", "us/statute/26/1/j"):
        printed = _letters(_text(house[path], "num", "heading"))
        assert printed.count(note) == 1
        assert _body_letters(rows[path]) == printed.replace(note, "(4)Repealed.")
        assert _letters(rows[path]["metadata"]["bracketed_notes"][0]) == note
    repealed = rows[REPEALED]
    assert (repealed.get("heading"), repealed["body"]) == (None, "Repealed.")
    assert "effective_date" not in repealed["metadata"]


def test_a_footnote_stands_beside_the_text() -> None:
    notes = {
        path: [note["text"] for note in row["metadata"]["footnotes"]]
        for path, row in _rows(VERSION).items()
        if "footnotes" in row["metadata"]
    }
    assert notes == {"us/statute/26/1/f/7/A": ["See References in Text note below."]}


def test_every_part_has_its_own_first_day() -> None:
    days = {part: day for day, parts in DAYS.items() for part in parts.split()}
    assert {part: row["metadata"]["effective_date"] for part, row in _parts().items()} == days


def test_a_row_starts_no_earlier_than_any_of_its_parts() -> None:
    rows = _parts()
    for part, row in rows.items():
        for below, other in rows.items():
            if below.startswith(f"{part}/"):
                late = row["metadata"]["effective_date"]
                assert late >= other["metadata"]["effective_date"], (part, below)


def test_the_day_follows_from_the_words_that_the_row_quotes() -> None:
    """253 of the 326 days: the row quotes a December 31 after which the taxable years begin."""
    counted = 0
    for part, row in _parts().items():
        basis = row["metadata"]["effective_basis"]
        years = re.findall(
            r"“(?:shall apply to|applicable to|shall take effect with respect to|Section applicable to|"
            r"shall apply only with respect to) "
            r"taxable years beginning after (?:December|Dec\.) 31, (\d{4})",
            basis,
        )
        if part == "1/h/11":  # A later clause sets its day; the act of the paragraph is quoted too.
            assert (years, row["metadata"]["effective_date"]) == (["2002"], "2017-12-23")
        elif years:
            counted += 1
            assert row["metadata"]["effective_date"] == f"{int(years[-1]) + 1}-01-01", part
    assert counted == 253


def test_every_sentence_on_a_change_or_a_day_is_printed_by_the_house() -> None:
    path = BASE / f"sources/us/statute/{VERSION}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        title = ET.fromstring(archive.read("usc26.xml"))
    printed = {
        (elem.get("identifier") or "").removeprefix("/us/usc/t26/s"): elem
        for elem in title.iter()
        if _tag(elem) == "section"
    }

    @cache
    def words(section: str) -> str:
        return " ".join("".join(printed[section].itertext()).split())

    for act in ACTS.values():
        assert act.words in words(act.under)
    for quoted, under in FOR_TRUSTS.values():
        assert quoted in words(under)
    for change in CHANGES:
        assert change.note in words(change.part.split("/")[0]), change.part
        law = re.search(r"Pub\. L\. (\d+–\d+)", change.note)
        act = ACTS[change.act]
        assert (
            law is None
            or change.act == "2000-319"
            or law[1] in f"{act.law} {act.words}"
            or (change.act == "2004-408" and law[1] == "108–311")
        ), change


def test_a_start_from_the_2003_act_has_its_rule_for_estates_and_trusts() -> None:
    """Pub. L. 108-27, section 302(f)(2): other taxable years count for pass-thru entities."""
    rule, _ = FOR_TRUSTS["2003-302"]
    assert _rows(VERSION)["us/statute/26/1/h/10/E"]["body"] == "an estate or trust;"
    quoted, named = set(), set()
    for part, row in _parts().items():
        basis = row["metadata"]["effective_basis"]
        if "§ 302(f)(1), May 28, 2003" in basis:
            assert f"§ 302(f)(2) has: “{rule}”" in basis, part
            assert "began in 2002 and ended in 2003" in basis, part
            quoted.add(part)
        elif "§ 302(f)(1) and (2)" in basis:
            named.add(part)
    own = {part for part in _parts() if f"{part}/".startswith(("1/h/3/", "1/h/11/"))}
    assert named == {"1/h/1/E", "1/h/1/E/i", "1/h/11/B/iii/I", "1/h/11/D/ii"}
    assert own - quoted - named == {"1/h/11/C", "1/h/11/C/iii", "1/h/11/C/iii/I", "1/h/11/C/iii/II"}
    assert quoted < own


def test_the_parts_are_numbered_in_the_order_of_the_law() -> None:
    sections: dict[str, list[int]] = {}
    for path, row in _rows(VERSION).items():
        sections.setdefault("/".join(path.split("/")[:4]), []).append(row["ordinal"])
    assert len(sections) == 7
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


def test_a_table_has_one_line_for_each_of_its_rows() -> None:
    rows, tables = _rows(VERSION), {}
    for path, elem in _house().items():
        lines = [line for line in rows[path]["body"].split("\n") if line.startswith("|")]
        # One more line for each table: the rule under its head.
        assert len(lines) == _count(elem, "tr") + _count(elem, "table"), path
        tables[path] = _count(elem, "table")
    assert tables["us/statute/26/1"] == 10
    assert [path.removeprefix("us/statute/26/1/") for path, n in tables.items() if n == 1] == [
        *"abcde",
        *(f"j/2/{letter}" for letter in "ABCDE"),
    ]


@pytest.mark.parametrize(
    ("scope", "rows", "left"),
    [(REMAINDERS[0], 2313, 2231), (REMAINDERS[1], 107, 60), (REMAINDERS[2], 1409, 1405)],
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
    gone = {path for scope in REMAINDERS for path in _rows(scope.old)} - {
        path for scope in REMAINDERS for path in _rows(scope.new)
    }
    assert len(gone) == 51 + 31 + 28 + 5 + 6 + 8 + 4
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
