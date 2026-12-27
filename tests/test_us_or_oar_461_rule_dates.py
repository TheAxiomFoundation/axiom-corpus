"""The effective dates of OAR chapter 461, read from the printed rule histories."""

import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_or_oar_461_rule_dates import (
    CHAPTER,
    FIELD,
    SOURCE_VERSION,
    VERSION,
    rule_effective_date,
)

ROWS = Path(__file__).resolve().parents[1] / "data/corpus/provisions/us-or/regulation"


@pytest.mark.parametrize(
    ("history", "day"),
    [
        (
            "SSP 29-2026, amend filed 06/29/2026, effective 07/01/2026\n"
            "SSP 21-2026, temporary amend filed 03/19/2026, effective 03/19/2026 through 09/14/2026",
            "2026-07-01",
        ),
        (
            "SSP 28-2026, temporary amend filed 06/01/2026, effective 06/01/2026 through 11/27/2026",
            "2026-06-01",
        ),
        ("SSP 8-2006, f. & cert. ef. 6-1-06\nAFS 9-1997, f. & cert. ef. 7-1-97", "2006-06-01"),
        ("AFS 80-1989, f. 12-21-89, cert. ef. 2-1-90", "1990-02-01"),
        (
            "Reverted to SSP 18-2010, f. & cert. ef. 7-1-10\n"
            "Suspended by SSP 21-2012(Temp), f. & cert. ef. 6-8-12 thru 12-5-12",
            None,
        ),
    ],
)
def test_the_newest_line_gives_the_day(history: str, day: str | None) -> None:
    assert rule_effective_date(history, source_as_of="2026-09-10") == day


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
    ],
)
def test_other_histories_stop_the_build(history: str, message: str) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        rule_effective_date(history, source_as_of="2026-09-10")


def test_only_the_field_and_the_version_change() -> None:
    old, new = (
        [json.loads(line) for line in (ROWS / f"{version}.jsonl").read_text().splitlines()]
        for version in (SOURCE_VERSION, VERSION)
    )
    dated = [row for row in new if FIELD in row["metadata"]]
    assert len(new) == 822
    assert len(dated) == 539
    assert all(row["citation_path"].startswith(CHAPTER) for row in dated)
    for row in new:
        row["metadata"].pop(FIELD, None)
        assert row["version"] == VERSION
        row["version"] = SOURCE_VERSION
        row["source_path"] = row["source_path"].replace(VERSION, SOURCE_VERSION, 1)
    ids = {row["id"]: before["id"] for row, before in zip(new, old, strict=True)}
    for row in new:
        row["id"] = ids[row["id"]]
        if row.get("parent_id") in ids:
            row["parent_id"] = ids[row["parent_id"]]
    assert new == old
