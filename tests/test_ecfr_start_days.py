"""Start days of eCFR paragraph rows: the file that holds them, and how a build writes them."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

import scripts.repro.ecfr_paragraph_successors as script
from axiom_corpus.corpus.ecfr_paragraphs import UNIT_RULES_VERSION
from scripts.repro.ecfr_paragraph_successors import (
    SCOPES,
    START_DAYS_SCHEMA,
    StartDay,
    key_start_days,
    load_start_days,
    with_start_days,
)

EVIDENCE = Path(__file__).resolve().parents[1] / "sources/ecfr-paragraph-ids/title-7-part-273.json"
KEY = "snap-273-8-e-h"
PART = "us/regulation/7/273/"
BASIS = "1 FR 2, effective March 4, 2005."


def _entry(path: str, text: str = "Text.", day: str = "2005-03-04") -> dict[str, str]:
    digest = hashlib.sha256(text.encode()).hexdigest()
    return {"path": path, "effective_date": day, "effective_basis": BASIS, "text_sha256": digest}


def _day(text: str = "Text.") -> StartDay:
    return StartDay("2005-03-04", BASIS, hashlib.sha256(text.encode()).hexdigest())


def _scope() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A section as stored and two paragraph rows made below it, with their inventory items."""
    made = {"paragraph_unit_rules": UNIT_RULES_VERSION}
    rows: list[dict[str, Any]] = [
        {"citation_path": "us/regulation/1/1/1", "body": "Text."},
        {"citation_path": "us/regulation/1/1/1/a", "body": "Text.", "metadata": dict(made)},
        {"citation_path": "us/regulation/1/1/1/b", "body": "More.", "metadata": dict(made)},
    ]
    items = [{**row, "body": None, "source_path": "s"} for row in copy.deepcopy(rows)]
    return rows, items


def test_a_day_goes_into_its_row_and_its_item_and_nowhere_else() -> None:
    rows, items = _scope()
    before = copy.deepcopy((rows, items))
    with_start_days(rows, items, {})
    assert (rows, items) == before
    with_start_days(rows, items, {"us/regulation/1/1/1/a": _day()})
    for entries, old in zip((rows, items), before, strict=True):
        assert entries[1]["metadata"] == old[1]["metadata"] | {
            "effective_date": "2005-03-04",
            "effective_basis": BASIS,
        }
        assert {**entries[1], "metadata": None} == {**old[1], "metadata": None}
        assert [entries[0], entries[2]] == [old[0], old[2]]


@pytest.mark.parametrize(
    ("path", "text", "match"),
    [
        ("us/regulation/1/1/1/c", "Text.", "1/c: a start day, but no row"),
        ("us/regulation/1/1/1/a", "Text", "1/a: another text"),
        ("us/regulation/1/1/1/b", "Text.", "1/b: another text"),
    ],
)
def test_a_day_without_its_row_or_its_text_stops_the_build(
    path: str, text: str, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        with_start_days(*_scope(), {path: _day(text)})


def test_only_a_row_that_the_build_makes_and_that_has_no_day_gets_one() -> None:
    with pytest.raises(ValueError, match="1/1: a start day for a row that this build doesn't make"):
        with_start_days(*_scope(), {"us/regulation/1/1/1": _day()})
    path = "us/regulation/1/1/1/a"
    rows, items = _scope()
    rows[1]["metadata"]["paragraph_unit_rules"] = "other/1.0.0"
    with pytest.raises(ValueError, match="1/a: a start day for a row that this build doesn't make"):
        with_start_days(rows, items, {path: _day()})
    for place in (0, 1):
        for field in ("effective_date", "effective_basis"):
            scope = _scope()
            scope[place][1]["metadata"][field] = "2001-02-03"
            with pytest.raises(ValueError, match="1/a: a day already"):
                with_start_days(*scope, {path: _day()})


@pytest.mark.parametrize(
    ("data", "match"),
    [
        ({"schema": "other/v1", "days": [_entry("p")]}, "no whole file"),
        ({"schema": START_DAYS_SCHEMA}, "no whole file"),
        ({"schema": START_DAYS_SCHEMA, "days": []}, "no whole file"),
        ({"schema": START_DAYS_SCHEMA, "days": [_entry("p") | {"note": "x"}]}, "no whole file"),
        ({"schema": START_DAYS_SCHEMA, "days": 5}, "no whole file"),
        ({"schema": START_DAYS_SCHEMA, "days": ["p"]}, "no whole file"),
        *(
            ({"schema": START_DAYS_SCHEMA, "days": [_entry("p") | {field: value}]}, "no whole")
            for field in ("path", *StartDay._fields)
            for value in ("", " ", 5, None)
        ),
        ({"schema": START_DAYS_SCHEMA, "days": [_entry("p"), _entry("p", "More.")]}, "twice"),
        ({"schema": START_DAYS_SCHEMA, "days": [_entry("p", day="20050304")]}, "YYYY-MM-DD"),
        ({"schema": START_DAYS_SCHEMA, "days": [_entry("p", day="2005-02-30")]}, "day"),
    ],
)
def test_a_file_of_days_is_whole_or_refused(tmp_path: Path, data: object, match: str) -> None:
    path = tmp_path / "days.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match=match):
        load_start_days(path)
    path.write_text(
        json.dumps({"schema": START_DAYS_SCHEMA, "days": [_entry("p")]}), encoding="utf-8"
    )
    assert load_start_days(path) == {"p": _day()}


def test_one_key_names_days_and_each_basis_prints_its_day() -> None:
    assert [key for key in SCOPES if key_start_days(key)] == [KEY]
    days = {path.removeprefix(PART): day for path, day in key_start_days(KEY).items()}
    assert Counter(day.effective_date for day in days.values()) == {
        "1996-11-18": 2,
        "1997-01-01": 12,
        "2000-12-29": 1,
        "2001-01-20": 3,
        "2017-05-08": 14,
        "2019-06-14": 1,
        "2021-03-08": 3,
        "2025-01-16": 3,
    }
    for path, day in days.items():
        printed = date.fromisoformat(day.effective_date)
        words = f"{printed:%B} {printed.day}, {printed.year}"
        since = f"At least since {words}: the annual edition of that day"
        # An annual edition proves that the words stood on its day, not that they began then.
        assert day.effective_basis.startswith(since) == (day.effective_date == "1997-01-01"), path
        assert since in day.effective_basis or f"effective {words}" in day.effective_basis, path
    assert days["10/e/3"].effective_date == "1997-01-01"


def test_a_date_that_a_paragraph_prints_is_not_taken_for_the_day_of_its_words() -> None:
    # The test of the finished scope compares these with the dates in the rows' texts.
    days = {path.removeprefix(PART): day for path, day in key_start_days(KEY).items()}
    told = {
        path: day.effective_date
        for path, day in days.items()
        if "The paragraph prints " in day.effective_basis
    }
    assert told == {
        **dict.fromkeys(("2/j/1/iv", "2/j/3", "8/b", "8/f", "10/d/7", "10/e/4/ii"), "2017-05-08"),
        "24/b": "2021-03-08",
        "24/c": "2025-01-16",
    }


def test_a_row_that_the_predecessor_has_gets_no_day(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = SCOPES[KEY]["old"]
    path = f"{PART}3/a"
    row = {
        "citation_path": path,
        "body": "Text.",
        "metadata": {"paragraph_unit_rules": UNIT_RULES_VERSION},
    }
    for name, text in (
        (f"provisions/us/regulation/{old}.jsonl", json.dumps(row) + "\n"),
        (f"inventory/us/regulation/{old}.json", json.dumps({"items": [{"citation_path": path}]})),
    ):
        (tmp_path / name).parent.mkdir(parents=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    before = sorted(tmp_path.rglob("*"))
    monkeypatch.setattr(script, "_locked_files", lambda *_: {})
    with pytest.raises(ValueError, match=rf"rows that the predecessor has: \['{path}'\]"):
        script.build(KEY, EVIDENCE, base=tmp_path)
    assert sorted(tmp_path.rglob("*")) == before
