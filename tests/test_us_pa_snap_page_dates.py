"""The date lines of the Pennsylvania SNAP handbook, on the rows of their pages."""

from __future__ import annotations

import datetime as dt
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from axiom_corpus.corpus.models import ProvisionRecord
from scripts.repro.us_pa_snap_page_dates import (
    CARE,
    FIELDS,
    HANDBOOK,
    HELD,
    LANDED,
    NOTE_FIELD,
    READ,
    SOURCE_VERSION,
    START_FIELD,
    TEXT_FIELD,
    VERSION,
    WORD_FIELD,
    build_scope,
    page_dates,
    page_line,
    page_word,
)

CORPUS = Path(__file__).resolve().parents[1] / "data" / "corpus"
LINE = "Updated March 11, 2026, replacing March 1, 2012"
LETTERS = "OPS-1"


def _page(*bodies: str, page: str = "503-1") -> list[ProvisionRecord]:
    return [
        ProvisionRecord(
            jurisdiction="us-pa",
            document_class="manual",
            citation_path=f"{HANDBOOK}{page}/block-{number}",
            parent_citation_path=f"{HANDBOOK}{page}",
            kind="block",
            ordinal=number,
            body=body,
            source_as_of="2026-07-21",
        )
        for number, body in enumerate(bodies, 1)
    ]


def _dates(rows, read=None, landed=None, held=None):
    found = page_dates(rows, read=read or {}, landed=landed or {}, held=held or {})
    return {path.removeprefix(HANDBOOK): fields for path, fields in found.items()}


def test_every_row_of_the_page_gets_the_line_and_no_start() -> None:
    found = _dates(_page("The first rule.", f"The second rule.\n\n{LINE}"))
    assert set(found) == {"503-1/block-1", "503-1/block-2"}
    for fields in found.values():
        assert (fields[WORD_FIELD], fields[TEXT_FIELD]) == ("Updated", LINE)
        assert START_FIELD not in fields
        assert fields[NOTE_FIELD].startswith("No start day yet")


def test_only_a_row_that_a_reader_cleared_starts() -> None:
    rows = _page("The first rule.", f"The second rule.\n\n{LINE}")
    found = _dates(rows, read={"503-1": {2: LETTERS}})
    assert found["503-1/block-2"][START_FIELD] == "2026-03-11"
    assert LETTERS in found["503-1/block-2"][NOTE_FIELD]
    assert "not an effective day" in found["503-1/block-2"][NOTE_FIELD]
    assert START_FIELD not in found["503-1/block-1"]


def test_a_row_that_does_not_print_the_line_cannot_start() -> None:
    # The encoder takes a revision day only from a row that prints it.
    rows = _page("The first rule.", f"The second rule.\n\n{LINE}")
    with pytest.raises(MetadataSuccessorError, match="does not print the line"):
        _dates(rows, read={"503-1": {1: LETTERS}})


def test_a_held_row_says_why_and_cannot_start() -> None:
    rows = _page(f"A rule.\n\n{LINE}")
    held = {"503-1": {1: "a later letter."}}
    fields = _dates(rows, held=held)["503-1/block-1"]
    assert fields[NOTE_FIELD] == "No start day: a later letter."
    assert START_FIELD not in fields
    for other in ({"read": {"503-1": {1: LETTERS}}}, {"landed": {"503-1": (1,)}}):
        with pytest.raises(MetadataSuccessorError, match="in another table"):
            _dates(rows, held=held, **other)


def test_a_landed_row_stays_as_it_is() -> None:
    rows = _page("The first rule.", f"The second rule.\n\n{LINE}")
    assert set(_dates(rows, landed={"503-1": (2,)})) == {"503-1/block-1"}
    with pytest.raises(MetadataSuccessorError, match="signed module"):
        _dates(rows, read={"503-1": {2: LETTERS}}, landed={"503-1": (2,)})


@pytest.mark.parametrize(
    ("body", "message"),
    [
        (f"The limit is $ 35.\n\n{LINE}", "prints an amount"),
        ("A rule.\n\nReissued March 1, 2012, replacing May 3, 2007", "names no replaced day"),
        ("A rule.\n\nReviewed May 9, 2024, replacing March 1, 2012", "names no replaced day"),
        ("A rule.\n\nUpdated May 8, 2024, replacing July", "names no replaced day"),
        ("A rule.\n\nUpdated March 1, 2012, replacing March 11, 2026", "out of order"),
        ("A rule.\n\nUpdated August 27, 2026, replacing March 11, 2026", "out of order"),
        ("A rule.\n\nUpdated February 30, 2026, replacing March 1, 2012", "no calendar day"),
        ("A rule without a line.", "no date line"),
    ],
)
def test_a_reader_cannot_start_a_row_that_allows_no_start(body: str, message: str) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        _dates(_page(body), read={"503-1": {1: LETTERS}})


@pytest.mark.parametrize(
    ("line", "word"),
    [
        ("Reissued March 1, 2012 , replacing May 3, 2007", "Reissued"),
        ("Reissued, March 1, 2012 replacing April 27, 2009", "Reissued"),
        ("R eviewed May 8, 2024, replacing March 1, 2012", "Reviewed"),
        ("updated February 1, 2023, replacing March 1, 2012", "Updated"),
        ("Revised September 17, 2025, replacingOctober 6, 2022", "Revised"),
        ("Reserved March 11, 2026", "Reserved"),
    ],
)
def test_the_forms_of_the_line(line: str, word: str) -> None:
    assert page_line(_page(f"A rule.\n\n{line}")) == line
    assert page_word(line) == word


def test_a_letter_at_the_top_of_a_page_is_not_its_line() -> None:
    top = "Revised December 30, 2024, Issued December 16, 2024"
    assert page_line(_page(f"{top}\n\nA rule.")) is None
    assert page_line(_page(f"{top}\n\nA rule.", LINE)) == LINE


def test_a_table_that_names_an_absent_row_stops_the_build() -> None:
    for table in ("read", "landed", "held"):
        with pytest.raises(MetadataSuccessorError, match="absent"):
            _dates(_page(LINE), **{table: {"503-1": {9: LETTERS}}})


def test_no_row_is_in_both_tables() -> None:
    both = [(p, b) for p, blocks in READ.items() for b in blocks if b in LANDED.get(p, ())]
    assert both == []
    assert "effective_date_note" not in FIELDS  # The encoder reads that name as a refusal.


def _rows(version: str) -> dict[str, dict[str, Any]]:
    text = (CORPUS / f"provisions/us-pa/manual/{version}.jsonl").read_text()
    return {row["citation_path"]: row for row in map(json.loads, text.splitlines())}


def test_the_signed_scope_adds_only_the_named_fields() -> None:
    before, after = _rows(SOURCE_VERSION), _rows(VERSION)
    assert list(before) == list(after)
    signed = {
        f"{HANDBOOK}{page}/block-{number}" for page, blocks in LANDED.items() for number in blocks
    }
    started = {
        f"{HANDBOOK}{page}/block-{number}" for page, blocks in READ.items() for number in blocks
    }
    dated = set()
    for path, row in after.items():
        old = before[path]
        added = row["metadata"].keys() - old["metadata"].keys()
        assert added <= FIELDS, path
        assert {k: v for k, v in row["metadata"].items() if k not in added} == old["metadata"]
        moved = {
            "version": VERSION,
            "source_path": old["source_path"].replace(SOURCE_VERSION, VERSION),
            "metadata": row["metadata"],
        }
        assert row == {**old, **moved}, path
        if path in signed:
            assert not added, path
        if added:
            dated.add(path)
        assert (START_FIELD in added) == (path in started), path
    assert (len(after), len(dated), len(started)) == (1055, 643, 26)


def test_every_start_day_is_the_first_day_of_the_printed_line() -> None:
    """Other code than the script's: the last line of the body, split at "replacing"."""
    short = {}
    for path, row in _rows(VERSION).items():
        day = row["metadata"].get(START_FIELD)
        if day is None:
            continue
        line = row["body"].strip().splitlines()[-1].strip()
        new, _, older = line.lower().partition("replacing")
        assert older.strip(), path
        words = re.sub(r"[ ,]+", " ", new.replace("updated", "").replace("revised", "")).strip()
        assert dt.datetime.strptime(words, "%B %d %Y").date().isoformat() == day, path
        assert row["metadata"][TEXT_FIELD] == " ".join(line.split()), path
        page, block = path.removeprefix(HANDBOOK).rsplit("/block-", 1)
        number = re.search(r"-(\d{3}-\d+)", page)
        assert number is not None
        short[f"{number[1]}/{block}"] = day
    assert short == {
        "503-1/3": "2026-03-11",
        "503-3/2": "2026-03-11",
        "503-4/4": "2026-03-11",
        "503-7/1": "2026-03-11",
        "503-8/1": "2026-03-11",
        "504-1/13": "2026-01-14",
        "504-2/7": "2026-01-14",
        "504-4/6": "2026-01-14",
        "504-5/1": "2026-01-14",
        "504-6/4": "2026-01-14",
        "504-7/1": "2026-01-14",
        "505-1/1": "2025-01-21",
        "505-2/1": "2025-01-21",
        "505-5/1": "2024-05-08",
        "505-6/1": "2024-05-08",
        "505-8/1": "2024-05-08",
        "505-9/1": "2024-05-08",
        "510-1/2": "2026-03-12",
        "510-2/5": "2026-03-12",
        "511-3/1": "2025-09-17",
        "511-5/1": "2025-09-17",
        "511-8/2": "2025-09-17",
        "514-2/3": "2023-08-30",
        "571-6/5": "2024-03-21",
        "575-3/4": "2026-04-10",
        "575-4/1": "2026-04-10",
    }


def test_the_line_of_a_page_is_on_its_rows_as_printed() -> None:
    rows = _rows(VERSION)
    last = {path.rsplit("/", 1)[0]: row for path, row in rows.items() if row["kind"] == "block"}
    for path, row in rows.items():
        if TEXT_FIELD in row["metadata"]:
            printed = last[path.rsplit("/", 1)[0]]["body"].strip().splitlines()[-1]
            text = row["metadata"][TEXT_FIELD]
            assert text == " ".join(printed.split()), path
            word = text.replace("R eviewed", "Reviewed").replace("R eissued", "Reissued")
            assert word.lower().startswith(row["metadata"][WORD_FIELD].lower()), path


def test_the_reason_of_each_group() -> None:
    rows = _rows(VERSION)
    groups: Counter[str] = Counter()
    for path, row in rows.items():
        note = row["metadata"].get(NOTE_FIELD)
        if note is None:
            continue
        page, block = path.removeprefix(HANDBOOK).rsplit("/block-", 1)
        held = HELD.get(page, {}).get(int(block))
        if held:
            assert note == f"No start day: {held}"
            groups["held"] += 1
        elif START_FIELD in row["metadata"]:
            assert READ[page][int(block)] in note
            assert ("Care: " in note) == ((page, int(block)) in CARE)
            groups["start"] += 1
        else:
            groups[note.split(":")[0] + " " + row["metadata"][WORD_FIELD]] += 1
            assert ("prints an amount" in note) <= ("$" in row["body"]), path
    assert groups["start"] == 26
    assert groups["held"] == sum(map(len, HELD.values())) == 18


def test_the_build_gives_the_signed_scope(tmp_path: Path) -> None:
    build_scope(source_base=CORPUS, base=tmp_path)
    for category, suffix in (("provisions", "jsonl"), ("inventory", "json"), ("coverage", "json")):
        relative = f"{category}/us-pa/manual/{VERSION}.{suffix}"
        assert (tmp_path / relative).read_bytes() == (CORPUS / relative).read_bytes()
