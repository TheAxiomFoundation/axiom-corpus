"""The sixteen subparagraphs of 8 U.S.C. 1612(a)(2) and (a)(3), with the days that the notes print."""

import json
import re
import xml.etree.ElementTree as ET
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_usc_8_1612_subparagraphs as repro
from scripts.repro.us_usc_8_1612_subparagraphs import (
    PATHS,
    SECTION,
    SOURCE,
    SOURCE_SCOPE,
    VERSION,
    date_fields,
    printed_day,
    read_notes,
)

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
DAYS = {"a/2/I": "1998-11-01", "a/2/K": "1998-11-01", "a/2/L": "2003-04-01"}
# The printed day belongs to a part of these rows: a note, and no date field.
PARTS = {
    "a/2/A": "1998-11-01",
    "a/2/F": "2008-10-01",
    "a/2/G": "1998-11-01",
    "a/2/J": "2003-10-01",
    "a/3/B": "2008-10-01",
}
BEFORE_THE_PROGRAMS = "ForpurposesofthischapterthetermspecifiedFederalprogrammeansanyofthefollowing"
MONTHS = {"04": ("April",), "10": ("Oct.",), "11": ("November",)}


def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/statute/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def _source() -> str:
    ensure_corpus_paths([BASE / SOURCE])
    return (BASE / SOURCE).read_text(encoding="utf-8")


def _letters(text: str) -> str:
    return re.sub(r"\W", "", text)


def test_the_scope_holds_the_sixteen_rows_and_repeats_none_of_the_other_scope() -> None:
    new, old = _rows(VERSION), _rows(SOURCE_SCOPE)
    assert tuple(new) == PATHS
    assert len(PATHS) == 16
    assert not set(new) & set(old)
    for path, row in new.items():
        parent = path.rpartition("/")[0]
        assert parent in old
        assert row["metadata"]["detached_parent_citation_path"] == parent
        assert row.get("parent_citation_path") is None
        assert row["expression_date"] == row["source_as_of"] == "2026-07-13"


def _read(law_text_only: bool) -> dict[str, str]:
    document = usc.parse_uslm_title(_source(), title="8", law_text_only=law_text_only)
    return {row.citation_path: row.body or "" for row in repro._every_record(document)}


def test_the_rows_hold_the_whole_text_of_the_two_paragraphs() -> None:
    new, old = _rows(VERSION), _rows(SOURCE_SCOPE)
    printed, law = _read(False), _read(True)
    for paragraph in (f"{SECTION}/a/2", f"{SECTION}/a/3"):
        # The file is the one that the released paragraph was read from.
        assert printed[paragraph] == old[paragraph]["body"]
        # Without its footnotes, the paragraph is its rows one after the other.
        rows = [new[path] for path in PATHS if path.startswith(f"{paragraph}/")]
        made = "".join(
            _letters(row["citation_path"][-1] + row["heading"] + row["body"]) for row in rows
        )
        whole = _letters(law[paragraph])
        assert whole.endswith(made)
        before = whole.removesuffix(made)
        assert before == ("" if paragraph.endswith("2") else BEFORE_THE_PROGRAMS)


def test_a_footnote_of_a_deeper_place_stays_with_the_row() -> None:
    rows = _rows(VERSION)
    marks = {
        path.removeprefix(f"{SECTION}/"): [note["mark"] for note in row["metadata"]["footnotes"]]
        for path, row in rows.items()
        if "footnotes" in row["metadata"]
    }
    assert marks == {"a/2/D": ["1"], "a/2/F": ["1", "2"], "a/3/B": ["1"]}


def test_only_a_printed_day_of_the_whole_row_is_a_date_field() -> None:
    rows = _rows(VERSION)
    held = {
        path.removeprefix(f"{SECTION}/"): row["metadata"]["effective_date"]
        for path, row in rows.items()
        if "effective_date" in row["metadata"]
    }
    assert held == DAYS
    source = " ".join("".join(ET.fromstring(_source()).itertext()).split())
    for path, row in rows.items():
        note = row["metadata"].get("effective_date_note")
        day = {**DAYS, **PARTS}.get(path.removeprefix(f"{SECTION}/"))
        assert (note is None) == (day is None)
        if note is None or day is None:
            continue
        entry, printed = re.fullmatch(
            r"(?:No effective_date: the printed day belongs .+\. )?Amendments note, \d{4}: “(.+)” "
            r"Effective date note: “(.+)”",
            note,
        ).groups()
        assert entry in source
        assert printed in source
        year, month, number = day.split("-")
        assert any(f"{name} {int(number)}, {year}" in printed for name in MONTHS[month])


def test_a_day_that_covers_only_a_part_is_in_the_note_and_in_no_date_field() -> None:
    rows = _rows(VERSION)
    for path in PARTS:
        metadata = rows[f"{SECTION}/{path}"]["metadata"]
        assert metadata["effective_date_note"].startswith("No effective_date: the printed day")
        # The day on which the House made the file is no day of the law.
        assert {key for key in metadata if key.endswith("_date")} == {"created_date"}
    # The other dated rows were added whole on their day, and no later amendment is listed.
    for path in DAYS:
        note = rows[f"{SECTION}/{path}"]["metadata"]["effective_date_note"]
        assert note.startswith("Amendments note")
        assert f"added subpar. ({path[-1]})" in note


def test_a_change_of_a_part_cannot_become_the_day_of_the_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changes, days = read_notes(ET.fromstring(_source()))
    for path in PARTS:
        change = repro.NEWEST[path]
        assert change is not None
        monkeypatch.setitem(repro.NEWEST, path, replace(change, covers=None))
        with pytest.raises(ValueError, match="didn't add the whole"):
            date_fields(f"{SECTION}/{path}", changes, days)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (
            "2024—Subsec. (a)(2)(N).",
            "2025—Pub. L. 119–1 amended section generally. 2024—Subsec. (a)(2)(N).",
        ),
        ("2024—Subsec. (a)(2)(N).", "2025—Par. (2)(G). Pub. L. 119–1. 2024—Subsec. (a)(2)(N)."),
        ("take effect on November 1, 1998", "take effect on November 2, 1998"),
        ("Effective Date of 2020 Amendment", "Effective Date of 2020 Amendment changed"),
    ],
)
def test_other_notes_than_those_read_stop_the_build(old: str, new: str) -> None:
    root = ET.fromstring(_source())
    read_notes(root)
    changed = 0
    for note in root.iter():
        topic = note.get("topic")
        if note.tag.endswith("}note") and topic in ("amendments", "effectiveDateOfAmendment"):
            text = " ".join("".join(note.itertext()).split())
            if old in text:
                note.clear()
                note.set("topic", topic)
                note.text = text.replace(old, new)
                changed += 1
    assert changed == 1
    with pytest.raises(ValueError, match="other notes than those read"):
        read_notes(root)


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("2025—Subsec. (a)(2)(G). Pub. L. 119–1 amended subpar. (G). ", "another newest amendment"),
        (
            "2025—Subsec. (a)(2). Pub. L. 119–1 amended par. (2). ",
            "an amendment of the text around",
        ),
        ("2025—Subsecs. (a)(2)(G), (b)(2). Pub. L. 119–1 amended both. ", "more than one place"),
        ("2025—Subsec. [G]. Pub. L. 119–1. ", "wasn't read"),
    ],
)
def test_an_entry_that_the_table_does_not_name_is_refused(entry: str, message: str) -> None:
    changes, days = read_notes(ET.fromstring(_source()))
    first = "2024—Subsec. (a)(2)(N)."
    assert changes.count(first) == 1
    with pytest.raises(ValueError, match=message):
        date_fields(f"{SECTION}/a/2/G", changes.replace(first, entry + first), days)


def test_the_day_comes_from_the_note() -> None:
    assert printed_day("Pub. L. 1, June 23, 1998: take effect on November 1, 1998.") == "1998-11-01"
    assert printed_day("Amendment effective Oct. 1, 2003, see note.") == "2003-10-01"
    for note in ("Pub. L. 1, June 23, 1998.", "effective May 1, 2008, and effective Oct. 1, 2008"):
        with pytest.raises(ValueError, match="doesn't print one effective day"):
            printed_day(note)


def test_the_build_gives_the_committed_rows_again(tmp_path: Path) -> None:
    rows = _rows(VERSION)
    _source()
    ensure_corpus_paths([BASE / repro.PROVENANCE])
    for name in (repro.SOURCE, repro.PROVENANCE):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes((BASE / name).read_bytes())
    assert repro.build(base=tmp_path)["provision_count"] == 16
    made = (tmp_path / f"provisions/us/statute/{VERSION}.jsonl").read_text(encoding="utf-8")
    assert [json.loads(line) for line in made.splitlines()] == list(rows.values())


def test_another_source_file_is_refused(tmp_path: Path) -> None:
    for name in (repro.SOURCE, repro.PROVENANCE):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="isn't the locked one"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()
