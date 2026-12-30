"""The effective days of Oklahoma and Ohio rules, read from the publishers' own words."""

import datetime as dt
import json
from pathlib import Path

import pytest

from axiom_corpus.corpus.metadata_successor import MetadataSuccessorError
from scripts.repro.us_ok_oh_rule_dates import (
    EMERGENCY_FIELD,
    EMERGENCY_TEXT_FIELD,
    FIELD,
    FIELDS,
    OHIO,
    SCOPES,
    SUFFIX,
    TEXT_FIELD,
    build_scope,
    ohio_dates,
    oklahoma_dates,
    row_dates,
)

REPO = Path(__file__).resolve().parents[1]
CORPUS = REPO / "data" / "corpus"
OK_RULES = "us-ok/regulation/2026-07-21-ok-snap-rules"
OH_RULES = "us-oh/regulation/2026-07-16-agency-5101-4"
OAC = "us-ok/regulation/oac/340/50/"


def _start(day: str, text: str) -> dict[str, str]:
    return {FIELD: day, TEXT_FIELD: text}


@pytest.mark.parametrize(
    ("notes", "fields"),
    [
        (
            ["Added at 19 Ok Reg 2199, eff 6-27-02 ", "Amended at 31 Ok Reg 1820, eff 9-15-14 "],
            _start("2014-09-15", "Amended at 31 Ok Reg 1820, eff 9-15-14"),
        ),
        (
            ["Amended at 33 Ok Reg 1587, eff 9-15-16 ", "Added at 19 Ok Reg 2199, eff 6-27-02 "],
            _start("2016-09-15", "Amended at 33 Ok Reg 1587, eff 9-15-16"),
        ),
        (
            [
                "Amended at 38 Ok Reg 1, eff 9-15-21",
                "Amended at 42 Ok Reg, Number 20, effective 9-15-25",
            ],
            _start("2025-09-15", "Amended at 42 Ok Reg, Number 20, effective 9-15-25"),
        ),
        (["Added eff 7-1-85"], _start("1985-07-01", "Added eff 7-1-85")),
        (
            [
                "Amended at 41 Ok Reg, Number 23, effective 9-14-24",
                "<div>Amended at 43 Ok Reg, Number 6, effective 10-31-25 (emergency)</div>",
            ],
            {
                EMERGENCY_FIELD: "2025-10-31",
                EMERGENCY_TEXT_FIELD: "Amended at 43 Ok Reg, Number 6, effective 10-31-25 "
                "(emergency)",
            },
        ),
        (
            [
                "Amended at 9 Ok Reg 1, eff 7-1-92  (emergency)",
                "Amended at 10 Ok Reg 2, eff 7-1-92",
            ],
            _start("1992-07-01", "Amended at 10 Ok Reg 2, eff 7-1-92"),
        ),
        (
            [
                "Amended at 9 Ok Reg 1, eff 7-1-92 through 7-14-92  (emergency)",
                "Amended at 10 Ok Reg 2, eff 6-1-93",
            ],
            _start("1993-06-01", "Amended at 10 Ok Reg 2, eff 6-1-93"),
        ),
    ],
)
def test_the_newest_note_gives_the_fields(notes: list[str], fields: dict[str, str]) -> None:
    assert oklahoma_dates(notes, source_as_of="2026-07-21") == fields


@pytest.mark.parametrize(
    ("notes", "message"),
    [
        ([], "no dated note"),
        (["Revoked at 31 Ok Reg 1820, eff 9-15-14"], "unknown form"),
        (["Amended at 25 Ok Reg 1329"], "unknown form"),
        (["Amended at 31 Ok Reg 1820, eff 13-15-14"], "no calendar day"),
        (["Amended at 43 Ok Reg, Number 20, effective 9-15-26"], "after the capture"),
    ],
)
def test_other_notes_stop_the_build(notes: list[str], message: str) -> None:
    with pytest.raises(MetadataSuccessorError, match=message):
        oklahoma_dates(notes, source_as_of="2026-07-21")


def test_the_printed_ohio_day() -> None:
    assert ohio_dates("December 1, 2023", source_as_of="2026-07-16") == _start(
        "2023-12-01", "Effective: December 1, 2023"
    )
    for printed, message in (
        ("None", "no calendar day"),
        ("2023-12-01", "no calendar day"),
        ("August 1, 2026", "after the capture"),
    ):
        with pytest.raises(MetadataSuccessorError, match=message):
            ohio_dates(printed, source_as_of="2026-07-16")


def _rows(scope: str) -> dict[str, dict]:
    path = CORPUS / "provisions" / f"{scope}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def _items(scope: str) -> dict[str, dict]:
    path = CORPUS / "inventory" / f"{scope}.json"
    items = json.loads(path.read_text(encoding="utf-8"))["items"]
    return {item["citation_path"]: item for item in items}


@pytest.mark.parametrize(
    ("scope", "starts", "emergencies"),
    [
        ("us-ok/policy/2026-07-21-ok-snap-policy", 84, 0),
        (OK_RULES, 71, 6),
        (OH_RULES, 82, 0),
        ("us-oh/statute/2026-11-24-ui-benefits-statute-us-oh-title-41", 669, 0),
    ],
)
def test_only_the_date_fields_differ(scope: str, starts: int, emergencies: int) -> None:
    version = scope.rsplit("/", 1)[1]
    old, new, items = _rows(scope), _rows(scope + SUFFIX), _items(scope + SUFFIX)
    assert list(old) == list(new) and new.keys() == items.keys()
    counts = {FIELD: 0, EMERGENCY_FIELD: 0}
    for path, row in new.items():
        before = old[path]
        rule = row["kind"] == SCOPES[scope]
        expected = (
            row_dates(scope, path, before["metadata"], before["source_as_of"]) if rule else {}
        )
        assert row["metadata"] == {**before["metadata"], **expected}
        assert {k: v for k, v in items[path]["metadata"].items() if k in FIELDS} == expected
        for name in counts:
            counts[name] += name in expected
        changed = {k for k in row.keys() | before.keys() if row.get(k) != before.get(k)}
        assert changed <= {"id", "metadata", "parent_id", "source_path", "version"}
        assert row["source_path"] == before["source_path"].replace(
            f"/{version}/", f"/{version}{SUFFIX}/"
        )
    assert counts == {FIELD: starts, EMERGENCY_FIELD: emergencies}


def test_the_withdrawn_amendment_gives_no_day() -> None:
    row = _rows(OK_RULES + SUFFIX)[f"{OAC}340-50-15-6"]
    assert row["metadata"][FIELD] == "2018-09-17"
    with pytest.raises(MetadataSuccessorError, match="unknown form"):
        row_dates(OK_RULES, "another/row", row["metadata"], row["source_as_of"])


def test_the_state_names_its_pdf_files_after_the_same_day() -> None:
    for scope in OHIO:
        for path, row in _rows(scope + SUFFIX).items():
            if FIELD not in row["metadata"]:
                continue
            day = dt.date.fromisoformat(row["metadata"][FIELD])
            url = row["metadata"]["pdf_url"]
            assert f"{day:%Y%m%d}" in url or f"{day.month}-{day.day}-{day.year}" in url, path


def test_the_build_gives_the_signed_scopes(tmp_path: Path) -> None:
    for scope in SCOPES:
        build_scope(scope, source_base=CORPUS, base=tmp_path)
        for category, suffix in (
            ("provisions", ".jsonl"),
            ("inventory", ".json"),
            ("coverage", ".json"),
        ):
            relative = f"{category}/{scope}{SUFFIX}{suffix}"
            assert (tmp_path / relative).read_bytes() == (CORPUS / relative).read_bytes()
