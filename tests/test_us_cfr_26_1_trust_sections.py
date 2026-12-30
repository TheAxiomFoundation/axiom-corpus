"""The 26 CFR part 1 scope got 81 trust sections and the first days of the trust regulations, and nothing else changed."""

import json
import re
from datetime import date, datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pytest

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from scripts.repro.us_cfr_26_1_trust_sections import (
    ADDED,
    ADDED_XML,
    GROUP,
    OLD,
    PART,
    SAME_XML,
    STARTS,
    VERSION,
    source_lines,
    successor,
)

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "data/corpus"
SECTION = "us/regulation/26/1/1411-3"
#: The first day of each trust section, without the "1." of the part.
DAYS = {
    "1960-12-31": "641(a)-2 641(b)-1 642(b)-1 642(d)-1 642(g)-1 642(g)-2 642(h)-3 642(h)-4 643(a)-0 643(a)-1 643(a)-2 643(c)-1 651(a)-1 651(a)-3 651(a)-4 651(a)-5 651(b)-1 652(a)-1 652(a)-2 652(b)-2 652(b)-3 652(c)-1 652(c)-2 652(c)-3 661(a)-1 661(b)-1 661(b)-2 661(c)-2 662(a)-1 662(a)-4 662(b)-1 662(b)-2 662(c)-1 662(c)-2 662(c)-3 662(c)-4 663(a)-3",
    "1961-12-05": "641(b)-2",
    "1964-03-24": "642(e)-1 652(c)-4",
    "1964-12-16": "661(c)-1",
    "1969-01-17": "643(d)-2",
    "1969-08-01": "642(c)-7",
    "1970-01-01": "642(c)-4",
    "1971-05-25": "641(a)-1",
    "1972-08-25": "641(a)-0 643(a)-4 643(b)-2 652(b)-1 663(b)-1 663(b)-2",
    "1973-09-27": "662(a)-2 662(a)-3",
    "1975-06-02": "642(c)-0 643(a)-7",
    "1976-08-16": "663(a)-2",
    "1978-09-12": "642(h)-1",
    "1979-10-26": "642(i)-1 642(i)-2",
    "1980-06-06": "642(f)-1",
    "1980-11-03": "643(a)-6",
    "1992-09-03": "67-3",
    "1999-08-11": "643(h)-1",
    "1999-10-19": "643(a)-8",
    "1999-12-28": "663(a)-1 663(c)-1 663(c)-3 663(c)-4",
    "1999-12-29": "663(c)-2",
    "2000-03-28": "663(c)-5 663(c)-6",
    "2002-05-14": "641(c)-0",
    "2002-12-24": "641(b)-3 642(c)-1",
    "2004-01-01": "643(a)-3 643(b)-1",
    "2004-01-02": "651(a)-2 661(a)-2",
    "2004-01-03": "642(c)-2 642(c)-5",
    "2012-04-16": "643(a)-5",
    "2018-01-01": "641(c)-1 643(f)-1",
    "2019-03-14": "643(d)-1",
    "2019-06-13": "642(c)-3",
    "2020-10-20": "67-4 642(h)-2 642(h)-5",
    "2023-06-01": "642(c)-6",
}


@cache
def _rows(version: str) -> dict[str, dict[str, Any]]:
    path = BASE / f"provisions/us/regulation/{version}.jsonl"
    ensure_corpus_paths([path])
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return {row["citation_path"]: row for row in rows}


def _undated(metadata: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in metadata.items() if not k.startswith("effective_")}


def _own() -> dict[str, dict[str, Any]]:
    rows = _rows(VERSION).items()
    return {path: row for path, row in rows if f"{path}/".startswith(f"{SECTION}/")}


def test_the_section_and_its_paragraphs_start_with_the_year_after_the_one_it_prints() -> None:
    words = _rows(VERSION)[f"{SECTION}/f"]["body"].removeprefix(
        "(f) Effective/applicability date. "
    )
    year = re.match(
        r"This section applies to taxable years beginning after December 31, (\d{4}), except that paragraph "
        r"\(d\) of this section applies to taxable years of CRTs that begin after December 31, 2012\.",
        words,
    )
    assert year and int(year[1]) + 1 == 2014
    assert len(_own()) == 36
    for path, row in _own().items():
        assert row["metadata"]["effective_date"] == "2014-01-01", path
        assert f"“{words}”" in row["metadata"]["effective_basis"], path


def _trusts() -> dict[str, dict[str, Any]]:
    """The 89 trust sections by their number."""
    listed = {f"1.{number}" for numbers in DAYS.values() for number in numbers.split()}
    named = {
        (row.get("legal_identifier") or "").removeprefix("26 CFR "): row
        for path, row in _rows(VERSION).items()
        if path.count("/") == 4
    }
    return {number: named[number] for number in sorted(listed)}


@cache
def _ecfr() -> ET.Element:
    path = BASE / f"sources/us/regulation/{VERSION}/{SAME_XML}"
    ensure_corpus_paths([path])
    return ET.fromstring(path.read_bytes())


def _words(elem: ET.Element) -> str:
    return " ".join("".join(elem.itertext()).split())


def test_every_trust_section_has_its_own_first_day() -> None:
    days = {number: row["metadata"]["effective_date"] for number, row in _trusts().items()}
    assert days == {f"1.{n}": day for day, numbers in DAYS.items() for n in numbers.split()}
    assert len(days) == 89


def test_no_other_row_got_a_day() -> None:
    dated = {path for path, row in _rows(VERSION).items() if "effective_date" in row["metadata"]}
    assert dated == {*_own(), *(row["citation_path"] for row in _trusts().values())}


def test_the_day_of_a_sentence_follows_from_its_words() -> None:
    for number, start in STARTS.items():
        found = []
        for place, words in start.words:
            assert words in " ".join(_trusts()[place]["body"].split()), number
            if words.startswith(("Taxpayers may choose", "For taxable years ending before")):
                continue
            how, printed = re.findall(
                r"(on and after|on or after|ending after|after) ([A-Z][a-z]+ \d+, \d{4})", words
            )[0]
            told = datetime.strptime(printed, "%B %d, %Y").date()
            if how == "after":
                told += timedelta(days=1)
            elif how == "ending after":
                told = date((told + timedelta(days=1)).year, 1, 1)
            found.append(told.isoformat())
        assert max(found) == start.day, number
        assert _trusts()[number]["metadata"]["effective_date"] >= start.day, number


def test_the_other_days_are_the_last_ones_of_ecfrs_source_lines() -> None:
    lines = source_lines(BASE / f"sources/us/regulation/{VERSION}/{SAME_XML}")
    for number, row in _trusts().items():
        day, basis = row["metadata"]["effective_date"], row["metadata"]["effective_basis"]
        assert f"“{lines[number] or GROUP}”" in basis, number
        start = STARTS.get(number)
        if number == "1.643(d)-2" or (start and (start.whole or start.day == day)):
            continue
        month, *rest = re.findall(
            r"([A-Z][a-z]{2})[a-z]*\.? (\d+), (\d{4})", lines[number] or GROUP
        )[-1]
        assert day == datetime.strptime(" ".join([month, *rest]), "%b %d %Y").date().isoformat(), (
            number
        )


def test_the_line_over_the_group_has_the_page_that_the_sections_beside_it_cite() -> None:
    without = {
        number for number, row in _trusts().items() if GROUP in row["metadata"]["effective_basis"]
    }
    assert len(without) == 37
    seen = set()
    for group in _ecfr().iter("DIV7"):
        lines = {e.get("N"): [_words(c) for c in e.iter("CITA")] for e in group.iter("DIV8")}
        if here := without & lines.keys():
            assert not any(lines[number] for number in here)
            assert any("T.D. 6500, 25 FR 11814" in line for own in lines.values() for line in own)
            seen |= here
    assert seen == without


def test_the_paragraph_with_another_day_has_no_row() -> None:
    letters = {path.split("/")[5] for path in _own() if path != SECTION}
    assert letters == set("abef")
    body = _rows(VERSION)[SECTION]["body"]
    assert "(d) Application to charitable remainder trusts (CRTs)" in body


def test_the_81_sections_are_added_and_no_path_is_lost_or_doubled() -> None:
    old, added, new = _rows(OLD), _rows(ADDED), _rows(VERSION)
    assert old.keys() & added.keys() == {PART}
    assert not added[PART]["body"]
    assert list(new) == [*old, *(path for path in added if path != PART)]
    assert (len(old), len(added), len(new)) == (422, 82, 503)
    path = BASE / f"provisions/us/regulation/{VERSION}.jsonl"
    assert len(path.read_text(encoding="utf-8").splitlines()) == 503


def test_an_added_section_changed_only_what_names_its_scope() -> None:
    new = _rows(VERSION)
    for path, before in _rows(ADDED).items():
        if path == PART:
            continue
        row = new[path]
        changed = {key for key in {*row, *before} if row.get(key) != before.get(key)}
        assert changed == {"id", "metadata", "parent_id", "source_path", "version"}, path
        assert _undated(row["metadata"]) == before["metadata"], path
        assert before["source_path"] == ADDED_XML, path
        assert row["source_path"] == f"sources/us/regulation/{VERSION}/{SAME_XML}", path
        assert row["parent_id"] == new[PART]["id"], path


def test_the_added_sections_name_the_same_ecfr_file_by_its_hash() -> None:
    items = {}
    for version in (ADDED, VERSION):
        path = BASE / f"inventory/us/regulation/{version}.json"
        ensure_corpus_paths([path])
        listed = json.loads(path.read_text(encoding="utf-8"))["items"]
        items[version] = {item["citation_path"]: item for item in listed}
    assert list(items[VERSION]) == list(_rows(VERSION))
    own = f"sources/us/regulation/{VERSION}/{SAME_XML}"
    held = {item["sha256"] for item in items[VERSION].values() if item["source_path"] == own}
    assert len(held) == 1
    for path, before in items[ADDED].items():
        if path != PART:
            item = items[VERSION][path]
            item = {**item, "metadata": _undated(item["metadata"])}
            assert item == {**before, "source_path": own}, path
            assert before["sha256"] in held, path


def test_every_row_that_was_here_keeps_its_text_and_its_other_fields() -> None:
    new = _rows(VERSION)
    for path, before in _rows(OLD).items():
        row = new[path]
        moved = json.dumps(_undated(row["metadata"])).replace(VERSION, OLD)
        assert json.loads(moved) == before["metadata"], path
        changed = {key for key in {*row, *before} if row.get(key) != before.get(key)}
        assert changed <= {"id", "metadata", "parent_id", "source_path", "version"}, path
        assert row["source_path"].replace(VERSION, OLD) == before["source_path"], path


@pytest.mark.parametrize("kind", ["provisions", "inventory"])
def test_the_rows_and_the_inventory_rebuild_to_the_same_bytes(kind: str) -> None:
    names = [f"provisions/us/regulation/{v}.jsonl" for v in (OLD, ADDED, VERSION)]
    names += [f"inventory/us/regulation/{v}.json" for v in (OLD, ADDED, VERSION)]
    evidence = f"sources/us/regulation/{VERSION}/ecfr-paragraph-ids/title-26-part-1.json"
    ensure_corpus_paths(
        [BASE / name for name in [*names, evidence, f"sources/us/regulation/{VERSION}/{SAME_XML}"]]
    )
    xml = BASE / f"sources/us/regulation/{VERSION}/{SAME_XML}"
    rows, inventory = successor(BASE, BASE / evidence, source_lines(xml))
    built = {
        "provisions": "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows),
        "inventory": json.dumps(inventory, indent=2, sort_keys=True) + "\n",
    }
    stored = {name.split("/")[0]: name for name in names if VERSION in name}
    assert (BASE / stored[kind]).read_text(encoding="utf-8") == built[kind]
