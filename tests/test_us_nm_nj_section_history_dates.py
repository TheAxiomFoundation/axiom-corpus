"""The successors that date the sections of New Mexico's and New Jersey's SNAP rules.

The tests of the scopes read the locked predecessors (real corpus data).
"""

from __future__ import annotations

import json
import re
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.us_nm_nj_section_history_dates import (
    CURRENT_THROUGH,
    FIELD,
    LANDED,
    NO_DAY,
    SCOPES,
    Scope,
    build,
    new_jersey_day,
    new_mexico_day,
    section_days,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
NEW_MEXICO, NEW_JERSEY = SCOPES
IDS = ["new-mexico", "new-jersey"]


def _files(item: Scope, version: str) -> dict[str, str]:
    lock = json.loads((LOCKS / item.scope / f"{version}.json").read_text())
    return {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for item in SCOPES:
        for relative in _files(item, item.old):
            source = REPO_ROOT / "data/corpus" / relative
            if not source.is_file():
                pytest.fail(f"locked file is missing: {relative}")
            (base / relative).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, base / relative)
        build(item, base=base, lock_dir=LOCKS)
    return base


def _records(base: Path, item: Scope, version: str) -> tuple[dict[str, dict], dict[str, dict]]:
    lines = (base / f"provisions/{item.scope}/{version}.jsonl").read_text().splitlines()
    items = json.loads((base / f"inventory/{item.scope}/{version}.json").read_text())["items"]
    return (
        {row["citation_path"]: row for row in map(json.loads, lines)},
        {entry["citation_path"]: entry for entry in items},
    )


@pytest.mark.parametrize("item", SCOPES, ids=IDS)
def test_the_build_gives_the_signed_scope(base: Path, item: Scope) -> None:
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and item.new in path.as_posix()
    }
    assert built == _files(item, item.new)


@pytest.mark.parametrize(("item", "count"), zip(SCOPES, (313, 123), strict=True), ids=IDS)
def test_only_the_dates_change(base: Path, item: Scope, count: int) -> None:
    for before, after in zip(
        _records(base, item, item.old), _records(base, item, item.new), strict=True
    ):
        assert before.keys() == after.keys()
        dated = 0
        for path, new in after.items():
            old = json.loads(json.dumps(before[path]).replace(item.old, item.new))
            if FIELD in new["metadata"]:
                dated += 1
                assert path not in LANDED
                day = new["metadata"].pop(FIELD)
                assert new["metadata"].pop("expression_date_kind") == "section-effective"
                assert new["metadata"].pop("section_date_text")
                assert new["metadata"].pop("section_date_citation_path") == path
                through = old["metadata"].pop(item.current_through)
                assert new["metadata"].pop(CURRENT_THROUGH) == through
                if "expression_date" in old:
                    assert old["expression_date"] == through
                    old["expression_date"] = day
                    assert day <= through
            assert new == old
        assert dated == count


def test_no_new_mexico_section_starts_before_its_part(base: Path) -> None:
    """Section 5 of a part gives the day "unless a later date is cited"."""
    rows, _ = _records(base, NEW_MEXICO, NEW_MEXICO.new)
    parts = Counter()
    for path, row in rows.items():
        part, _, section = path.rpartition(".")
        if FIELD not in row["metadata"]:
            continue
        printed = re.match(r"\s*([A-Z][a-z]+ \d+, \d{4})", rows[f"{part}.5"]["body"])
        assert printed, part
        assert row["expression_date"] >= f"{datetime.strptime(printed[1], '%B %d, %Y'):%Y-%m-%d}"
        parts[part] += 1
    assert len(parts) == 24


def test_the_undated_sections(base: Path) -> None:
    rows, _ = _records(base, NEW_MEXICO, NEW_MEXICO.new)
    undated = {
        path.rsplit("/", 1)[-1]: " ".join(row["body"].split())
        for path, row in rows.items()
        if row["body"] and FIELD not in row["metadata"]
    }
    reserved = {
        name for name, body in undated.items() if re.fullmatch(r"(?i)\[ ?reserved ?\]", body)
    }
    emergency = {name for name, body in undated.items() if re.search(r"A/E, 10/15/2008\]", body)}
    assert emergency == {f"8.139.501.{number}" for number in (8, 9, 10, 13)}
    assert undated.keys() == reserved | emergency | NO_DAY.keys()

    rows, _ = _records(base, NEW_JERSEY, NEW_JERSEY.new)
    why = Counter()
    for path, row in rows.items():
        if not row["body"] or FIELD in row["metadata"]:
            continue
        history = " ".join(row["body"].split()).partition("HISTORY:")[2]
        days = list(re.finditer(r"effective [A-Z][a-z]+ \d+, \d{4}", history))
        after = history[days[-1].end() :] if days else history
        why[
            "landed"
            if path in LANDED
            else "no history"
            if not history and "HISTORY:" not in (row["heading"] or "")
            else "history in the heading"
            if not history
            else "executive order"
            if "Modified by Executive Order" in history
            else "administrative"
            if re.search("Administrative (?:change|correction)", after)
            else after
        ] += 1
    assert rows.keys() >= LANDED
    assert {name: count for name, count in why.items() if count > 1} == {
        "landed": 9,
        "no history": 25,
        "history in the heading": 34,
        "executive order": 6,
        "administrative": 65,
    }
    assert len(why) == 6  # and 10:87-12.7, which ends with a public notice


@pytest.mark.parametrize(
    ("events", "day"),
    [
        ("N, 08/30/2007", "2007-08-30"),
        ("Rp, 8.1.2.3 NMAC, 11/27/2013, A/E, 11/1/2021 ; A, 4/1/2022, 7/1/2024", "2024-07-01"),
        ("Rp 8.1.2.3 NMAC 7/16/24; A,7 /1/2025 ", "2025-07-01"),
        ("N, 09/01/2003; A/E, 10/15/2008", None),
    ],
)
def test_a_new_mexico_note(events: str, day: str | None) -> None:
    note = f"[8.1.2.3 NMAC - {events}]"
    for after in ("", " HISTORY OF 8.1.2 NMAC: filed 3/26/2001 [RESERVED]"):
        found = new_mexico_day("8.1.2.3", f"The rule. {note}{after}")
        assert (found and found.day) == day
        assert found is None or found.text == note


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("The rule.", "0 notes"),
        ("The rule. [8.1.2.4 NMAC - N, 1/1/2020]", "0 notes"),
        ("[8.1.2.3 NMAC - N, 1/1/2020] [8.1.2.3 NMAC - N, 1/1/2021]", "2 notes"),
        ("[8.1.2.3 NMAC - N, 1/1/2020] More of the rule.", "text after the note"),
        ("The rule. [8.1.2.3 NMAC - N, 1/1/2020; A, 1/1/2019]", "days out of order"),
        ("The rule. [8.1.2.3 NMAC - N, 1/2020]", "can't be read"),
        ("The rule. [8.1.2.3 NMAC - N]", "days out of order"),
    ],
)
def test_an_unclear_new_mexico_note_is_refused(text: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        new_mexico_day("8.1.2.3", text)


AMENDED = "Amended by R.2004 d.181, effective May 17, 2004. See: 36 N.J.R. 28(a)."
OPERATIVE = "Amended by R.2012 d.31, effective February 6, 2012 (operative March 7, 2012). See: x."


@pytest.mark.parametrize(
    ("history", "day"),
    [
        (AMENDED, "2004-05-17"),
        (f"{AMENDED} {OPERATIVE} Amended the reference.", "2012-03-07"),
        (f"{AMENDED} Administrative change. See: 44 N.J.R. 1529(a).", None),
        (f"{AMENDED} Public Notice: Standards. See: 34 N.J.R. 3544(a).", None),
        (f"{AMENDED} Recodified from N.J.A.C. 10:87-2.3.", None),
        (f"Administrative change. {AMENDED} Former N.J.A.C. 10:87-2.3 repealed.", "2004-05-17"),
        ("Administrative change.", None),
        (f"{AMENDED} Modified by Executive Order No. 103(2020), effective April 2, 2020.", None),
    ],
)
def test_a_new_jersey_history(history: str, day: str | None) -> None:
    found = new_jersey_day("10-87-1.1", f"The rule. History HISTORY: {history}")
    assert (found and found.day) == day
    assert new_jersey_day("10-87-1.1", f"(Reserved) History HISTORY: {history}") is None
    assert new_jersey_day("10-87-1.1", "The rule.") is None


def test_a_day_after_the_compilation_is_refused() -> None:
    row = {
        "citation_path": "us-nm/regulation/nmac/8/1/2/8.1.2.3",
        "body": "The rule. [8.1.2.3 NMAC - N, 1/1/2020]",
        "metadata": {"nmac_current_through": "2019-12-31"},
    }
    with pytest.raises(ValueError, match="later than the compilation"):
        section_days([row], NEW_MEXICO)
    row["metadata"]["nmac_current_through"] = "2020-01-01"
    assert section_days([row], NEW_MEXICO)[row["citation_path"]][FIELD] == "2020-01-01"


def test_an_unclear_new_jersey_history_is_refused() -> None:
    with pytest.raises(ValueError, match="isn't the newest"):
        new_jersey_day("x", f"The rule. HISTORY: {OPERATIVE} {AMENDED}")
    with pytest.raises(ValueError, match="two histories"):
        new_jersey_day("x", f"The rule. HISTORY: {AMENDED} HISTORY: {AMENDED}")
