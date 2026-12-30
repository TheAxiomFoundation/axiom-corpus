"""26 U.S.C. 2, 63 and 7703 hold the House's text, and each part has its own first day.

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
from scripts.repro.us_usc_26_marital_status import (
    ACTS,
    ALSO,
    CHANGES,
    REMAINDERS,
    SCOPES,
    SENTENCE_1969,
    VERSION,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
LEVELS = {"section", "subsection", "paragraph", "subparagraph", "clause", "subclause"}
SECTIONS = ("2", "63", "7703")
# The House's file prints this sentence behind the clause, in the text of the subparagraph.
CLOSINGS = {
    "us/statute/26/63/c/7/B/ii": (
        "If any increase under this clause is not a multiple of $50, such increase shall be rounded to the next lowest "
        "multiple of $50."
    ),
}
# Literal, so a change to the script's tables cannot also change what is checked.
DAYS = {
    "1961-01-01": ("2/a/3/A"),
    "1971-01-01": ("2/a/1/A 2/a/2 2/a/2/A 2/a/2/B 2/b/1/A/ii 2/b/1/B 2/b/2/A 2/b/2/B 2/b/3/A 2/e"),
    "1983-01-01": ("2/a/3 2/a/3/B"),
    "1986-08-16": ("2/c 7703/a 7703/a/1 7703/a/2 7703/b/2 7703/b/3"),
    "1987-01-01": (
        "2/d 63/a 63/b/1 63/b/2 63/c/3 63/c/4/A 63/c/5/A 63/c/6 63/c/6/A 63/c/6/B 63/c/6/C 63/c/6/D "
        "63/d/1 63/e 63/e/1 63/e/2 63/e/3 63/e/3/A 63/e/3/B 63/f 63/f/1 63/f/1/A 63/f/1/B 63/f/2 "
        "63/f/2/A 63/f/2/B 63/f/3 63/f/4 63/g"
    ),
    "1998-01-01": ("63/c/4/B/ii 63/c/5 63/c/5/B"),
    "2004-01-01": ("63/c/2 63/c/2/A 63/c/2/A/i 63/c/2/A/ii 63/c/2/B 63/c/2/C 63/c/4/B/i"),
    "2005-01-01": (
        "2/a 2/a/1 2/a/1/B 2/b/1 2/b/1/A 2/b/1/A/i 2/b/1/A/i/I 2/b/1/A/i/II 2/b/3 2/b/3/B 2/b/3/B/i "
        "2/b/3/B/ii 7703 7703/b 7703/b/1"
    ),
    "2005-12-21": ("2 2/b 2/b/2 2/b/2/C"),
    "2014-12-19": ("63/c/1 63/c/1/A 63/c/1/B"),
    "2018-01-01": ("63/b/3 63/c/4 63/c/4/B 63/c/7/B/i 63/c/7/B/ii/I"),
    "2021-01-01": ("63/b/4 63/d 63/d/2"),
    "2025-01-01": (
        "63 63/b 63/b/5 63/b/6 63/b/7 63/b/8 63/c 63/c/7 63/c/7/A 63/c/7/A/i 63/c/7/A/ii 63/c/7/B "
        "63/c/7/B/ii 63/c/7/B/ii/II"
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
    """The rows by section and part."""
    return {path.removeprefix("us/statute/26/"): row for path, row in _rows(VERSION).items()}


def test_every_row_has_the_letters_of_the_house_and_one_line_for_each_part() -> None:
    rows, house = _rows(VERSION), _house()
    assert list(rows) == list(house)
    assert len(rows) == 31 + 63 + 8
    for path, elem in house.items():
        row = rows[path]
        printed = _letters(_text(elem, "num", "heading"))
        assert _letters(row["body"]) == printed + _letters(CLOSINGS.get(path)), path
        assert _letters(row.get("heading")) == _letters(_child(elem, "heading")), path
        parts = [p for p in house if p.startswith(f"{path}/")]
        numbers = [_child(house[p], "num").strip() for p in parts]
        lines = [line for line in row["body"].split("\n") if line.startswith("(")]
        assert [line.split(")")[0] + ")" for line in lines] == numbers, path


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


def test_section_63_has_the_deduction_that_the_older_row_lacked() -> None:
    """Pub. L. 119-108 of September 11, 2026 added (b)(8)."""
    rows = _parts()
    assert rows["63/b/7"]["body"].endswith("under section 163(h)(4)(A), and")
    assert rows["63/b/8"]["body"] == (
        "so much of the deduction allowed by section 165(a) as is attributable to the qualified net disaster "
        "loss (as defined in section 165(h)(6)(B))."
    )


def test_every_part_has_its_own_first_day() -> None:
    days = {part: day for day, parts in DAYS.items() for part in parts.split()}
    assert {part: row["metadata"]["effective_date"] for part, row in _parts().items()} == days
    assert len(days) == 102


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
        "2/a/3": "1961-01-01",
        "63/c/7": "2018-01-01",
        "63/f": "1987-01-01",
        "7703": "1986-08-16",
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
            r"“(?:shall apply to|shall apply with respect to) taxable years beginning after December 31, (\d{4})",
            row["metadata"]["effective_basis"],
        )
        if years:
            counted += 1
            assert row["metadata"]["effective_date"] == f"{int(years[-1]) + 1}-01-01", part
    assert counted == 85


def test_the_additional_amounts_for_age_and_blindness_are_those_of_1986() -> None:
    """The amounts of 1986 stand in 63(f). The acts of 2017 and 2025 changed only (c)(7) there."""
    rows = _parts()
    amounts = {part: row for part, row in rows.items() if f"{part}/".startswith("63/f/")}
    assert len(amounts) == 9
    assert {row["metadata"]["effective_date"] for row in amounts.values()} == {"1987-01-01"}
    assert "“$750” for “$600”" in rows["63/f/3"]["body"]


def test_section_2_starts_with_the_act_that_wrote_it_anew() -> None:
    """Pub. L. 91-172 wrote the whole section, also the words that had stood in section 1."""
    assert SENTENCE_1969 == (
        "Section 2 (relating to tax in case of joint return or return of surviving spouse) is amended to read as "
        "follows"
    )
    rows = _parts()
    anew = {p for p, r in rows.items() if SENTENCE_1969 in r["metadata"]["effective_basis"]}
    assert anew == set(DAYS["1971-01-01"].split())
    moved = {
        p
        for p, r in rows.items()
        if "these provisions stood in section 1" in r["metadata"]["effective_basis"]
    }
    assert moved == {"2/b/1/A/ii", "2/b/1/B", "2/b/2/A", "2/b/2/B", "2/b/3/A", "2/e"}


def test_a_start_rule_on_bonds_is_named_where_the_words_are_on_something_else() -> None:
    rows = _parts()
    bonds = {
        p
        for p, r in rows.items()
        if "The words aren't on bonds" in r["metadata"]["effective_basis"]
    }
    assert bonds == {"2/c", "7703/a", "7703/a/1", "7703/a/2", "7703/b/2", "7703/b/3"}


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
        basis = row["metadata"]["effective_basis"]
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
        assert read <= set(metadata["references_to"]), path


@pytest.mark.parametrize(
    ("scope", "rows", "left"),
    [(REMAINDERS[0], 2182, 2162), (REMAINDERS[1], 646, 584)],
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
    assert len(gone) == 12 + 8 + 62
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
