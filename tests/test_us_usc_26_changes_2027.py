"""The stored rows of 26 U.S.C. 25, 36B, 401 and 461 say what changes in 2027 and 2028.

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

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.supabase import deterministic_provision_id
from scripts.repro.us_usc_26_24_32_152 import FILE
from scripts.repro.us_usc_26_changes_2027 import (
    CLOSURE,
    CLOSURE_NOTED,
    RECOVERY,
    RECOVERY_NOTED,
    SCOPES,
    VERSION,
    _build,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
ACT = "us/statute/public-law/119-21-section-70601"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
# Literal, so a change to the script's tables cannot also change what is checked.
NOTED = {
    CLOSURE_NOTED: (
        "25 25/e 25/e/1 25/e/1/C 401 401/a 401/a/35 461 461/l 461/l/1 461/l/1/A 461/l/1/B"
    ),
    RECOVERY_NOTED: "36B 36B/c 36B/c/3 36B/e 36B/e/1 36B/e/2",
}
DAYS = {
    "2018-01-01": (
        "l/2 l/3/A l/3/A/i l/3/A/ii l/3/A/ii/I l/3/A/ii/II l/3/B l/3/B/i l/3/B/ii l/3/B/ii/I l/3/B/ii/II "
        "l/3/C/i l/4 l/4/A l/4/B l/5 l/6"
    ),
    "2026-01-01": "l l/1 l/1/A l/1/B l/3 l/3/C l/3/C/ii",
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
    found = {row["citation_path"]: row for row in rows}
    assert len(found) == len(rows)
    return found


@cache
def _title() -> ET.Element:
    path = BASE / f"sources/us/statute/{CLOSURE_NOTED}/olrc/{FILE}"
    ensure_corpus_paths([path])
    with zipfile.ZipFile(path) as archive:
        return ET.fromstring(archive.read("usc26.xml"))


@cache
def _section(name: str) -> ET.Element:
    wanted = f"/us/usc/t26/s{name}"
    return next(
        e for e in _title().iter() if _tag(e) == "section" and e.get("identifier") == wanted
    )


@cache
def _law_of_l() -> dict[str, ET.Element]:
    """Section 461(l) and its numbered parts in the House's file, by path, in order."""
    parts: dict[str, ET.Element] = {}

    def read(elem: ET.Element) -> None:
        if _tag(elem) in LEVELS:
            parts["us/statute/26/" + elem.attrib["identifier"].removeprefix("/us/usc/t26/s")] = elem
        for child in elem:
            if _is_law(child):
                read(child)

    read(next(e for e in _section("461") if e.get("identifier") == "/us/usc/t26/s461/l"))
    return parts


def _text(elem: ET.Element, *leave_out: str) -> str:
    text = elem.text or ""
    for child in elem:
        if _is_law(child) and _tag(child) not in leave_out:
            text += _text(child)
        text += child.tail or ""
    return text


def _letters(text: str | None) -> str:
    return "".join((text or "").split())


def _words(elem: ET.Element) -> str:
    return " ".join("".join(elem.itertext()).split())


def test_section_461_l_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    law, rows = _law_of_l(), _rows(CLOSURE_NOTED)
    assert list(law) == [path for path in rows if f"{path}/".startswith("us/statute/26/461/l/")]
    assert len(law) == 24
    for path, elem in law.items():
        body = rows[path]["body"]
        assert _letters(body) == _letters(_text(elem, "num", "heading")), path
        lines = [line.split(" ")[0] for line in body.split("\n") if line]
        for below in law:
            if below.startswith(f"{path}/"):
                assert f"({below.split('/')[-1]})" in lines, (path, below)


def test_the_words_that_end_with_2026_still_stand() -> None:
    rows = _rows(CLOSURE_NOTED)
    for part in "AB":
        assert _letters("and before January 1, 2027") in _letters(
            rows[f"us/statute/26/461/l/1/{part}"]["body"]
        )


def test_section_461_l_has_first_days_and_nothing_else_got_one() -> None:
    want = {
        f"us/statute/26/461/{part}": day for day, parts in DAYS.items() for part in parts.split()
    }
    rows, before = _rows(CLOSURE_NOTED), _rows(CLOSURE)
    have = {
        p: r["metadata"]["effective_date"]
        for p, r in rows.items()
        if "effective_date" in r["metadata"]
    }
    assert have == want
    assert not [path for path, row in before.items() if "effective_date" in row["metadata"]]


def test_a_row_starts_no_earlier_than_any_of_its_parts() -> None:
    rows = _rows(CLOSURE_NOTED)
    days = {path: rows[path]["metadata"]["effective_date"] for path in _law_of_l()}
    for path, day in days.items():
        assert day == max([day, *(d for p, d in days.items() if p.startswith(f"{path}/"))])


def test_every_quotation_of_a_day_or_a_note_is_printed_by_the_house() -> None:
    for version in (CLOSURE_NOTED, RECOVERY_NOTED):
        for path, row in _rows(version).items():
            metadata, printed = row["metadata"], ""
            if path.startswith("us/statute/26/") and path.split("/")[3] in {
                "25",
                "36B",
                "401",
                "461",
            }:
                printed = _words(_section(path.split("/")[3]))
            if note := metadata.get("later_amendment_note"):
                quoted = [part.split("” ")[0] for part in note.split("The House notes: “")[1:]]
                assert quoted
                for words in quoted:
                    assert words.removesuffix("”") in printed, path
            if basis := metadata.get("effective_basis") if printed else None:
                rules = re.findall(r": “([^”]*)”", basis)
                assert rules
                for rule in rules:
                    assert rule in printed, path
                if basis.startswith("The House prints: "):
                    change = basis.removeprefix("The House prints: ").rsplit(" Pub. L. ", 1)[0]
                    assert change in printed, path


def test_the_rows_on_a_later_change_say_so() -> None:
    for version, parts in NOTED.items():
        noted = {
            path.removeprefix("us/statute/26/"): row["metadata"]["later_amendment_note"]
            for path, row in _rows(version).items()
            if "later_amendment_note" in row["metadata"]
        }
        assert set(noted) == set(parts.split())
        for part, note in noted.items():
            years = {"25": ["2027"], "401": ["2028"], "461": ["2027"]}.get(part.split("/")[0]) or {
                "36B": ["2027", "2028"],
                "36B/c": ["2028"],
                "36B/c/3": [],
            }.get(part, ["2027"])
            assert [y for y in ("2027", "2028") if f"before January 1, {y}." in note] == years, part


def test_a_clause_that_stands_in_the_text_before_it_counts_is_named() -> None:
    row = _rows(RECOVERY_NOTED)["us/statute/26/36B/c/3"]
    assert "Pre-enrollment verification process required" in row["body"]
    note = row["metadata"]["later_amendment_note"]
    assert note.startswith(
        "Clause (ii) of subsection (c)(3)(A) stands in the text already, but it counts only for taxable years "
        "beginning after December 31, 2027."
    )
    assert (
        "Clause (iii) of subsection (c)(3)(A) counts for plan years beginning after December 31, 2025."
        in note
    )


def test_the_note_on_461_l_names_the_row_with_the_change() -> None:
    note = _rows(CLOSURE_NOTED)["us/statute/26/461/l/1"]["metadata"]["later_amendment_note"]
    assert f"{ACT}/a" in note
    assert "us/statute/public-law/117-169/page-198" in note
    assert f"{ACT}/a" in _rows(VERSION)
    assert "“and before January 1, 2029,”" in _rows(VERSION)[f"{ACT}/a"]["body"]


def test_the_act_has_its_three_subsections_and_their_days() -> None:
    rows = _rows(VERSION)
    assert list(rows) == [f"{ACT}/{letter}" for letter in "abc"]
    metadata = [row["metadata"] for row in rows.values()]
    assert [m.get("effective_date") for m in metadata] == ["2027-01-01", "2026-01-01", None]
    assert [m.get("amends") for m in metadata] == [
        ["us/statute/26/461/l/1"],
        ["us/statute/26/461/l/3/C"],
        None,
    ]
    assert rows[f"{ACT}/a"]["body"] == (
        "Section 461(l)(1) is amended by striking “and before January 1, 2029,” each place it appears."
    )
    assert rows[f"{ACT}/b"]["body"] == (
        "Section 461(l)(3)(C) is amended—\n"
        "(1) in the matter preceding clause (i), by striking “December 31, 2018” and inserting “December 31, "
        "2025”, and\n"
        "(2) in clause (ii), by striking “2017” and inserting “2024”."
    )
    last = rows[f"{ACT}/c"]["body"].split("\n")
    assert [line[:3] for line in last] == ["(1)", "(2)"]
    for own, line in zip(metadata, last, strict=False):
        assert line.removeprefix(f"{line[:3]} ") in own["effective_basis"]


@pytest.mark.parametrize(
    ("old", "new", "count"), [(CLOSURE, CLOSURE_NOTED, 4299), (RECOVERY, RECOVERY_NOTED, 2109)]
)
def test_every_other_row_is_as_before(old: str, new: str, count: int) -> None:
    before, after = _rows(old), _rows(new)
    assert list(before) == list(after)
    assert len(before) == count
    for path, row in after.items():
        moved = json.loads(json.dumps(row).replace(new, old))
        for field, named in (("id", path), ("parent_id", before[path].get("parent_citation_path"))):
            # Where an id was made with the scope's name, it's made with the new one.
            if named and before[path].get(field) == deterministic_provision_id(named, old):
                assert moved[field] == deterministic_provision_id(named, new), path
                moved[field] = before[path][field]
        moved["metadata"].pop("later_amendment_note", None)
        if old == CLOSURE and path in _law_of_l():
            for key in ("body", "id", "parent_id", "ordinal", "heading", "citation_label", "level"):
                assert _letters(str(moved.get(key))) == _letters(str(before[path].get(key))), (
                    path,
                    key,
                )
            continue
        assert moved == before[path], path


@pytest.mark.parametrize("version", SCOPES)
def test_the_scopes_rebuild_to_the_same_bytes(version: str, tmp_path: Path) -> None:
    _build(version, BASE, tmp_path, ROOT / ".axiom/corpus-locks")
    names = [
        f"provisions/us/statute/{version}.jsonl",
        f"inventory/us/statute/{version}.json",
        f"coverage/us/statute/{version}.json",
    ]
    ensure_corpus_paths([BASE / name for name in names])
    for name in names:
        assert (tmp_path / name).read_bytes() == (BASE / name).read_bytes(), name
