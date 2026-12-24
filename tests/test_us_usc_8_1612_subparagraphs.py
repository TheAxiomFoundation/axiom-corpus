"""The sixteen subparagraphs of 8 U.S.C. 1612(a)(2) and (a)(3), with the days that the notes print."""

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus import usc
from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro import us_usc_8_1612_subparagraphs as repro
from scripts.repro.us_usc_8_1612_subparagraphs import (
    NEWEST,
    PATHS,
    SECTION,
    SOURCE,
    SOURCE_SCOPE,
    VERSION,
    amendments,
    date_fields,
    newest_change,
)

BASE = Path(__file__).resolve().parents[1] / "data/corpus"
DAYS = {
    "a/2/A": "1998-11-01",
    "a/2/F": "2008-10-01",
    "a/2/G": "1998-11-01",
    "a/2/I": "1998-11-01",
    "a/2/J": "2003-10-01",
    "a/2/K": "1998-11-01",
    "a/2/L": "2003-04-01",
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


def test_only_a_day_that_a_note_prints_is_a_date_field() -> None:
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
        assert (note is None) == (path.removeprefix(f"{SECTION}/") not in DAYS)
        if note is None:
            continue
        entry, printed = re.fullmatch(
            r"(?:The day belongs .+?\. .+?\. )?Amendments note, \d{4}: “(.+)” "
            r"Effective date note: “(.+)”",
            note,
        ).groups()
        assert entry in source
        assert printed in source
        year, month, day = row["metadata"]["effective_date"].split("-")
        assert any(f"{name} {int(day)}, {year}" in printed for name in MONTHS[month])


def test_a_day_of_a_cross_reference_says_so() -> None:
    rows = _rows(VERSION)
    said = {
        path.removeprefix(f"{SECTION}/")
        for path, row in rows.items()
        if "changed cross-reference" in row["metadata"].get("effective_date_note", "")
    }
    assert said == {"a/2/F", "a/3/B"}
    assert "clause (ii) only" in rows[f"{SECTION}/a/2/F"]["metadata"]["effective_date_note"]


def test_the_newest_listed_amendment_of_each_row_is_the_named_one() -> None:
    root = ET.fromstring(_source())
    entries = amendments(repro._notes(root, "amendments")[0])
    for path in PATHS:
        found = newest_change(path, entries)
        named = NEWEST[path.removeprefix(f"{SECTION}/")]
        assert (found and found[0]) == (named and named.year)


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        (
            "2024—Subsec. (a)(2)(N).",
            "2025—Subsec. (a)(2)(G). Pub. L. 119–1 amended subpar. (G). 2024—Subsec. (a)(2)(N).",
            "another newest amendment",
        ),
        (
            "2024—Subsec. (a)(2)(N).",
            "2025—Subsec. (a)(2). Pub. L. 119–1 amended par. (2). 2024—Subsec. (a)(2)(N).",
            "an amendment of the text around",
        ),
        (
            "2024—Subsec. (a)(2)(N).",
            "2025—Subsecs. (a)(2)(G), (b)(2). Pub. L. 119–1 amended both. 2024—Subsec. (a)(2)(N).",
            "more than one place",
        ),
        (
            "2024—Subsec. (a)(2)(N).",
            "2025—Subsec. [G]. Pub. L. 119–1. 2024—Subsec. (a)(2)(N).",
            "wasn't read",
        ),
        ("take effect on November 1, 1998", "take effect on November 2, 1998", "don't print"),
    ],
)
def test_other_notes_stop_the_build(old: str, new: str, message: str) -> None:
    root = ET.fromstring(_source())
    changed = 0
    for note in root.iter():
        if note.tag.endswith("}note") and note.get("topic") in (
            "amendments",
            "effectiveDateOfAmendment",
        ):
            text = " ".join("".join(note.itertext()).split())
            if old in text:
                topic = note.get("topic")
                note.clear()
                note.set("topic", topic or "")
                note.text = text.replace(old, new)
                changed += 1
    assert changed == 1
    with pytest.raises(ValueError, match=message):
        date_fields(f"{SECTION}/a/2/G", root)


def test_another_source_file_is_refused(tmp_path: Path) -> None:
    for name in (repro.SOURCE, repro.PROVENANCE):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="isn't the locked one"):
        repro.build(base=tmp_path)
    assert not (tmp_path / "provisions").exists()
