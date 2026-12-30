"""The units below five SNAP paragraphs of 7 U.S.C. 2014 and 2015, each as a row of its own."""

import html
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_usc_7_snap_subparagraphs as repro
from scripts.repro.us_usc_7_snap_subparagraphs import PATHS, SOURCE, SOURCE_SCOPE, VERSION

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
TITLE = "us/statute/7"
# Literal, so a change to the script's table cannot also change what is checked.
ROWS = {
    "2014/e/6": ["A", "B", "C", "D", "E"],
    "2014/e/6/C": ["i", "ii", "iii", "iv"],
    "2014/e/6/C/iv": ["I", "II", "III", "IV"],
    "2014/k/4": ["A", "B"],
    "2015/o/4": ["A", "B", "C"],
    "2015/o/4/A": ["i", "ii"],
    "2015/o/6": ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"],
    "2015/o/7": ["A", "B", "C", "D", "E"],
}
# What sections 10101(a), 10102(a) to (c), 10103(a) and (b), 10104 and 10108 of Public Law 119-21 changed.
CHANGED = (
    "2012/u",
    "2014/e/6/C/iv/I",
    "2014/e/6/E",
    "2014/k/4/A",
    "2014/k/4/B",
    "2015/f",
    "2015/o/3",
    "2015/o/4/A/ii",
    "2015/o/4/C",
    "2015/o/7",
)


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


@cache
def _source() -> str:
    ensure_corpus_paths([BASE / SOURCE])
    return (BASE / SOURCE).read_text(encoding="utf-8")


def _element(place: str) -> str:
    """The markup inside the unit, read without an XML parser and without the script."""
    source, start = _source(), f'identifier="/us/usc/t7/s{place}"'
    assert source.count(start) == 1, place
    at = source.index(start)
    tag = source[source.rindex("<", 0, at) + 1 : at].split()[0]
    text = source[source.index(">", at) + 1 :]
    depth = 1
    for mark in re.finditer(rf"<(/?){tag}\b[^>]*>", text):
        depth += -1 if mark[1] else 1
        if not depth:
            return text[: mark.start()]
    raise AssertionError(f"no end: {place}")


def _tokens(text: str) -> list[str]:
    """Every word and every mark. The reader puts a space beside a cross-reference; that is no fault."""
    return re.findall(r"\w+|[^\w\s]", text)


def _printed(place: str) -> str:
    """The text of the unit, its label and heading included, without the editors' footnotes."""
    text = re.sub(r'<ns0:ref class="footnoteRef".*?</ns0:ref>', "", _element(place), flags=re.S)
    text = re.sub(r"<ns0:note\b.*?</ns0:note>", "", text, flags=re.S)
    units = "subparagraph|clause|subclause|item|subitem|chapeau|content|continuation|p"
    text = re.sub(rf"</?ns0:(?:{units})\b", r" \g<0>", text)
    text = re.sub(r"</ns0:(?:num|heading)>", r"\g<0> ", text)
    return html.unescape(re.sub(r"<[^>]*>", "", text))


def test_the_scope_holds_the_35_rows_and_repeats_none_of_the_other_scope() -> None:
    new, old = _rows(VERSION), _rows(SOURCE_SCOPE)
    assert list(new) == [f"{TITLE}/{place}/{label}" for place in ROWS for label in ROWS[place]]
    assert tuple(new) == PATHS
    assert len(new) == 35
    assert not set(new) & set(old)
    for path, row in new.items():
        parent = path.rpartition("/")[0]
        if parent in new:
            assert row["parent_citation_path"] == parent
            assert "detached_parent_citation_path" not in row["metadata"]
        else:
            assert parent in old
            assert row["metadata"]["detached_parent_citation_path"] == parent
            assert row.get("parent_citation_path") is None
        assert row["expression_date"] == row["source_as_of"] == "2026-06-26"


def test_the_rows_hold_every_unit_that_the_file_has_there() -> None:
    for place, labels in ROWS.items():
        found = re.findall(rf'identifier="/us/usc/t7/s{place}/([^/"]+)"', _element(place))
        assert found == labels, place


@pytest.mark.parametrize("path", PATHS)
def test_the_text_is_word_for_word_the_text_of_the_official_file(path: str) -> None:
    row, label = _rows(VERSION)[path], path.rpartition("/")[2]
    made = f"({label}) {row.get('heading') or ''} {row['body']}"
    assert _tokens(made) == _tokens(_printed(path.removeprefix(f"{TITLE}/")))


def test_the_file_is_the_one_that_the_released_paragraphs_were_read_from() -> None:
    document = usc.parse_uslm_title(_source(), title="7", law_text_only=False)
    printed = {row.citation_path: row.body for row in repro.every_record(document)}
    old = _rows(SOURCE_SCOPE)
    released = [f"{TITLE}/{place}" for place in ROWS if f"{TITLE}/{place}" in old]
    assert len(released) == 5
    assert all(printed[path] == old[path]["body"] for path in released)


def test_a_unit_that_public_law_119_21_left_alone_has_a_row_beside_each_changed_one() -> None:
    """A record dates the stored row that is read, so a missing row would lend its parent's day."""
    stored = set(_rows(VERSION)) | set(_rows(SOURCE_SCOPE))
    for target in (f"{TITLE}/{place}" for place in CHANGED):
        assert target in stored
        place, _, _ = target.removeprefix(f"{TITLE}/").rpartition("/")
        beside = re.findall(rf'identifier="(/us/usc/t7/s{place}/[^/"]+)"', _source())
        assert target in {path.replace("/us/usc/t7/s", f"{TITLE}/") for path in beside}
        assert {path.replace("/us/usc/t7/s", f"{TITLE}/") for path in beside} <= stored


def test_the_footnotes_stand_beside_the_text() -> None:
    marks = {
        path.removeprefix(f"{TITLE}/"): [note["mark"] for note in row["metadata"]["footnotes"]]
        for path, row in _rows(VERSION).items()
        if "footnotes" in row["metadata"]
    }
    assert marks == {"2015/o/6/F": ["1"], "2015/o/6/G": ["2"]}
    assert "So in original" not in " ".join(row["body"] for row in _rows(VERSION).values())


def test_no_row_states_a_day_on_which_it_took_effect() -> None:
    """The notes print days for older amendments of parts of a unit, and none for those of 2025."""
    for row in _rows(VERSION).values():
        assert {key for key in row["metadata"] if "effective" in key or "commence" in key} == set()


@pytest.mark.parametrize("missing", ["2014/e/6", "2015/o/7"])
def test_a_file_with_other_units_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, missing: str
) -> None:
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_text(_source(), encoding="utf-8")
    monkeypatch.setitem(repro.UNITS, missing, "A B C D")
    with pytest.raises(ValueError, match=f"other units below {missing}"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    rows = _rows(VERSION)
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_text(_source(), encoding="utf-8")
    assert repro.build(base=tmp_path)["provision_count"] == 35
    made = (tmp_path / f"provisions/us/statute/{VERSION}.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line) for line in made.splitlines()] == list(rows.values())


def test_another_source_file_is_refused(tmp_path: Path) -> None:
    (tmp_path / SOURCE).parent.mkdir(parents=True)
    (tmp_path / SOURCE).write_text("<uscDoc/>", encoding="utf-8")
    with pytest.raises(ValueError, match="isn't the locked one"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()
