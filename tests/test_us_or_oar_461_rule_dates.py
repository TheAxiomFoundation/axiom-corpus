"""The effective dates of OAR chapter 461, read from the printed rule histories."""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_or_oar_461_rule_dates import (
    CHAPTER,
    END_FIELD,
    FIELD,
    KIND_FIELD,
    MINOR_CORRECTION,
    SOURCE_VERSION,
    VERSION,
    rule_dates,
)

CORPUS = Path(__file__).resolve().parents[1] / "data" / "corpus"


@pytest.mark.parametrize(
    ("history", "fields"),
    [
        (
            "SSP 29-2026, amend filed 06/29/2026, effective 07/01/2026\n"
            "SSP 21-2026, temporary amend filed 03/19/2026, effective 03/19/2026 through 09/14/2026",
            {FIELD: "2026-07-01"},
        ),
        (
            "SSP 28-2026, temporary amend filed 06/01/2026, effective 06/01/2026 through 11/27/2026",
            {END_FIELD: "2026-11-27"},
        ),
        (
            "SSP 32-2026, temporary amend filed 07/14/2026, effective 07/15/2026 through 01/10/2027",
            {FIELD: "2026-07-15", END_FIELD: "2027-01-10"},
        ),
        (
            "SSP 8-2006, f. & cert. ef. 6-1-06\nAFS 9-1997, f. & cert. ef. 7-1-97",
            {FIELD: "2006-06-01"},
        ),
        (
            "SSP 1-2019, minor correction filed 01/14/2019, effective 01/14/2019\n"
            "SSP 8-2008, f. & cert. ef. 4-1-08",
            {FIELD: "2019-01-14", KIND_FIELD: MINOR_CORRECTION},
        ),
        (
            "SSP 58-2024, amend filed 11/27/2024, effective 12/01/2024\n"
            "SSP 14-2024, minor correction filed 02/21/2024, effective 02/21/2024",
            {FIELD: "2024-12-01"},
        ),
        ("AFS 80-1989, f. 12-21-89, cert. ef. 2-1-90", {FIELD: "1990-02-01"}),
        (
            "Reverted to SSP 18-2010, f. & cert. ef. 7-1-10\n"
            "Suspended by SSP 21-2012(Temp), f. & cert. ef. 6-8-12 thru 12-5-12",
            {},
        ),
    ],
)
def test_the_newest_line_gives_the_fields(history: str, fields: dict[str, str]) -> None:
    assert rule_dates(history, source_as_of="2026-09-10") == fields


@pytest.mark.parametrize(
    ("history", "message"),
    [
        ("SSP 40-2026, amend filed 09/25/2026, effective 10/01/2026", "after the capture"),
        (
            "SSP 8-2006, f. & cert. ef. 6-1-06\nSSP 9-2007, f. & cert. ef. 7-1-07",
            "older line has a later day",
        ),
        ("Suspended by SSP 21-2012(Temp), f. & cert. ef. 6-8-12 thru 12-5-12", "unknown form"),
        ("SSP 1-2026, repeal filed 01/02/2026, effective 01/02/2026", "unknown form"),
        ("SSP 1-2026, amend filed 01/02/2026", "unknown form"),
        ("SSP 1-2026, temporary amend filed 01/02/2026, effective 01/02/2026", "unknown form"),
        ("SSP 1-2026, amend filed 01/03/2026, effective 01/02/2026", "filed after"),
        ("SSP 1-2026, amend filed 13/01/2026, effective 01/02/2026", "no calendar day"),
        (
            "SSP 1-2026, temporary amend filed 01/02/2026, effective 01/02/2026 through 06/30/2026",
            "ended before the capture",
        ),
        (
            "SSP 8-2006, f. & cert. ef. 6-1-06\nSSP 9-2007, f. & cert. ef 7-1-07",
            "older line has a later day",
        ),
    ],
)
def test_other_histories_stop_the_build(history: str, message: str) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        rule_dates(history, source_as_of="2026-09-10")


def _rows(version: str) -> list[dict]:
    path = CORPUS / "provisions/us-or/regulation" / f"{version}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _items(version: str) -> list[dict]:
    path = CORPUS / "inventory/us-or/regulation" / f"{version}.json"
    return json.loads(path.read_text(encoding="utf-8"))["items"]


def test_each_rule_has_the_dates_of_its_history() -> None:
    rows = _rows(VERSION)
    items = {item["citation_path"]: item["metadata"] for item in _items(VERSION)}
    assert len(rows) == len(items) == 822
    for row in rows:
        metadata = row["metadata"]
        rule = row["kind"] == "rule" and row["citation_path"].startswith(CHAPTER)
        expected = rule_dates(metadata["history"], source_as_of=row["source_as_of"]) if rule else {}
        for found in (metadata, items[row["citation_path"]]):
            assert {
                key: found[key] for key in (FIELD, END_FIELD, KIND_FIELD) if key in found
            } == expected
    ends = {
        row["citation_path"].rsplit("rule-", 1)[1]: (
            row["metadata"].get(FIELD),
            row["metadata"][END_FIELD],
        )
        for row in rows
        if END_FIELD in row["metadata"]
    }
    assert ends == {
        "461-001-0025": (None, "2026-11-27"),
        "461-115-0230": (None, "2026-11-27"),
        "461-190-0211": (None, "2026-11-27"),
        "461-135-0900": ("2026-08-12", "2027-02-07"),
        "461-135-0930": ("2026-08-12", "2027-02-07"),
        "461-135-1200": ("2026-07-15", "2027-01-10"),
    }
    assert sum(FIELD in row["metadata"] for row in rows) == 536
    minor = {row["citation_path"] for row in rows if KIND_FIELD in row["metadata"]}
    assert len(minor) == 70
    assert minor == {
        row["citation_path"]
        for row in rows
        if row["citation_path"].startswith(CHAPTER)
        and "minor correction" in row["metadata"].get("history", "").split("\n", 1)[0]
    }


def test_only_the_fields_and_the_version_change() -> None:
    old, new = _rows(SOURCE_VERSION), _rows(VERSION)
    ids = {row["id"]: before["id"] for row, before in zip(new, old, strict=True)}
    for row in new:
        row["metadata"].pop(FIELD, None)
        row["metadata"].pop(END_FIELD, None)
        row["metadata"].pop(KIND_FIELD, None)
        assert row["version"] == VERSION
        row["version"] = SOURCE_VERSION
        row["source_path"] = row["source_path"].replace(VERSION, SOURCE_VERSION, 1)
        row["id"] = ids[row["id"]]
        if row.get("parent_id") in ids:
            row["parent_id"] = ids[row["parent_id"]]
    assert new == old
