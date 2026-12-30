"""The successors that date the pages of the Vermont, Georgia and Connecticut SNAP manuals.

The tests of the scopes read the locked predecessors (real corpus data).
"""

from __future__ import annotations

import json
import re
import shutil
from html import unescape
from pathlib import Path

import pytest

from scripts.repro.ecfr_section_text_successors import digest
from scripts.repro.printed_date_successor import KINDS, date_fields
from scripts.repro.us_vt_ga_ct_manual_page_dates import (
    CT,
    CT_BASIS,
    CT_BASIS_ROW,
    ENCODED,
    ENDED,
    GA,
    LANDED,
    MANUALS,
    NO_DATE,
    TABLES,
    VT,
    Manual,
    build,
    connecticut,
    georgia,
    held,
    month_fields,
    repeats,
    undated,
    vermont,
    vermont_line,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
LOCKS = REPO_ROOT / ".axiom/corpus-locks"
VERMONT, GEORGIA, CONNECTICUT = MANUALS
IDS = ["vermont", "georgia", "connecticut"]
MONTH_ONLY = {"manual_effective_date_month_only", "expression_date_month_only"}


@pytest.fixture(scope="module")
def base(tmp_path_factory: pytest.TempPathFactory) -> Path:
    base = tmp_path_factory.mktemp("corpus")
    for manual in MANUALS:
        lock = json.loads((LOCKS / manual.scope / f"{manual.old}.json").read_text())
        for entry in lock["files"]:
            source = REPO_ROOT / entry["path"]
            if not source.is_file():
                pytest.fail(f"locked file is missing: {entry['path']}")
            target = base / Path(entry["path"]).relative_to("data/corpus")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        build(manual, base=base, lock_dir=LOCKS)
    return base


def _rows(base: Path, manual: Manual, version: str) -> dict[str, dict]:
    lines = (base / f"provisions/{manual.scope}/{version}.jsonl").read_text().splitlines()
    return {row["citation_path"]: row for row in map(json.loads, lines)}


def _items(base: Path, manual: Manual, version: str) -> dict[str, dict]:
    text = (base / f"inventory/{manual.scope}/{version}.json").read_text()
    return {item["citation_path"]: item for item in json.loads(text)["items"]}


def _dated(rows: dict[str, dict]) -> dict[str, dict]:
    """The rows that a build of this script dated or, in chapter 2100, an earlier one."""
    return {path: row for path, row in rows.items() if "section_date_text" in row["metadata"]}


@pytest.mark.parametrize("manual", MANUALS, ids=IDS)
def test_the_build_gives_the_signed_scope(base: Path, manual: Manual) -> None:
    lock = json.loads((LOCKS / manual.scope / f"{manual.new}.json").read_text())
    signed = {
        Path(entry["path"]).relative_to("data/corpus").as_posix(): entry["sha256"]
        for entry in lock["files"]
    }
    built = {
        path.relative_to(base).as_posix(): digest(path)
        for path in base.rglob("*")
        if path.is_file() and manual.new in path.as_posix()
    }
    assert built == signed


@pytest.mark.parametrize(("manual", "count"), zip(MANUALS, (668, 405, 533), strict=True), ids=IDS)
def test_only_the_dates_change(base: Path, manual: Manual, count: int) -> None:
    fields = {
        "expression_date_kind",
        "section_date_text",
        "section_date_citation_path",
        *KINDS,
        *MONTH_ONLY,
        "section_date_inherited_from",
        "section_date_basis",
        "section_date_basis_citation_path",
    }
    lost = undated(list(_rows(base, manual, manual.old).values()))
    for read in (_rows, _items):
        before = read(base, manual, manual.old)
        after = read(base, manual, manual.new)
        assert before.keys() == after.keys()
        changed = 0
        for path, new in after.items():
            # Georgia's one source file has the old version in its name, and keeps it.
            text = json.dumps(before[path])
            for form in ('"{}"', f"sources/{manual.scope}/{{}}/"):
                text = text.replace(form.format(manual.old), form.format(manual.new))
            old = json.loads(text)
            # A row's id has its version in it.
            if read is _rows:
                assert new.pop("id") and old.pop("id")
                assert (new.pop("parent_id", None) is None) == (old.pop("parent_id", None) is None)
            if new == old:
                continue
            if path not in lost:
                changed += 1
                (field,) = new["metadata"].keys() & KINDS.keys()
                assert new["metadata"]["expression_date_kind"] == KINDS[field]
                if read is _rows:
                    assert new["expression_date"] == new["metadata"][field] <= new["source_as_of"]
            for record in (old, new):
                record.pop("expression_date", None)
                for name in fields:
                    record["metadata"].pop(name, None)
            assert new == old
            assert path not in LANDED | ENCODED | ENDED
            assert before[path].get("parent_citation_path", TABLES) not in LANDED
        assert changed == count


@pytest.mark.parametrize("manual", MANUALS, ids=IDS)
def test_the_named_row_prints_the_line(base: Path, manual: Manual) -> None:
    rows = _rows(base, manual, manual.new)
    dated = _dated(rows)
    assert dated
    for path, row in dated.items():
        data = row["metadata"]
        printed_in = rows[data["section_date_citation_path"]]
        assert data["section_date_text"] in printed_in["body"], path
        page = printed_in["parent_citation_path"]
        if manual is not CONNECTICUT:
            assert page == row["parent_citation_path"]


@pytest.mark.parametrize("manual", (VERMONT, CONNECTICUT), ids=("vermont", "connecticut"))
def test_the_stored_page_prints_the_line(base: Path, manual: Manual) -> None:
    rows = _rows(base, manual, manual.new)
    lines = {
        (row["metadata"]["section_date_citation_path"], row["metadata"]["section_date_text"])
        for row in _dated(rows).values()
    }
    for path, line in lines:
        html = (base / rows[path]["source_path"]).read_text(encoding="utf-8", errors="replace")
        text = "".join(unescape(re.sub(r"<[^>]+>", "", html)).split())
        assert "".join(line.split()) in text, path


def test_georgia_dates_every_page_with_a_head(base: Path) -> None:
    rows = _rows(base, GEORGIA, GEORGIA.old)
    pages = {path for path, row in rows.items() if row["kind"] == "document"}
    read = {row["parent_citation_path"] for row, _ in georgia(list(rows.values()))}
    assert read == pages - NO_DATE.keys()
    assert len(read) == 95
    dated = _dated(_rows(base, GEORGIA, GEORGIA.new))
    overview = dated[f"{GA}/3000/block-2"]
    assert overview["expression_date"] == "2019-10-01"
    assert overview["metadata"]["manual_effective_date"] == "2019-10-01"
    assert overview["metadata"]["manual_effective_date_month_only"] == "2019-09"
    assert overview["metadata"]["expression_date_month_only"] == "2019-09"
    assert overview["metadata"]["section_date_text"] == "Effective Date: September 2019"
    full = dated[f"{GA}/3030/block-2"]
    assert full["expression_date"] == "2026-01-01"
    assert not MONTH_ONLY & full["metadata"].keys()


def test_the_manual_says_what_connecticuts_date_covers(base: Path) -> None:
    rows = _rows(base, CONNECTICUT, CONNECTICUT.old)
    row = rows[f"{CT}/navigation/block-11"]
    assert row["heading"] == "Last Update"
    assert row["body"].strip() == (
        "Last Update contains the most recent Source # and Effective Date of the update to the Item."
    )


def test_connecticut_takes_the_nearest_last_update(base: Path) -> None:
    dated = _dated(_rows(base, CONNECTICUT, CONNECTICUT.new))
    days = {
        page: dated[f"{CT}/{page}/block-{block}"]["expression_date"]
        for page, block in {
            "application": 1,  # an item
            "applicationprocess": 1,  # a section of it
            "specialsituations": 1,
            "homelesssheltersandmealproviders": 2,  # a section with a later line of its own
            "f1": 1,  # a sub-section, two levels under "Income"
        }.items()
    }
    assert days == {
        "application": "2025-10-01",
        "applicationprocess": "2025-10-01",
        "specialsituations": "2019-05-15",
        "homelesssheltersandmealproviders": "2025-04-01",
        "f1": "2021-06-30",
    }
    # The item "General Information" has the label without a day.
    assert not any(
        path.startswith((f"{CT}/generalinformation/", f"{CT}/complaints/")) for path in dated
    )


def test_a_row_with_a_table_of_another_day_has_no_date(base: Path) -> None:
    before = _rows(base, VERMONT, VERMONT.old)
    after = _rows(base, VERMONT, VERMONT.new)
    paths = {
        f"{VT}/{page}/block-{number}"
        for page, numbers in {
            "500householdcomp": (6, 18),
            "1500-resources": (3,),
            "1800-determining-income-and-deductions": (30, 31),
            "2000-self-employment": (9,),
            "2100-special-household-situations": (11, 13),
            "2200-simplified-reporting": (4,),
            "2300-change-processing": (19,),
            "2500-benefits": (12, 13),
        }.items()
        for number in numbers
    }
    _, kept = VERMONT.dates(list(before.values()))
    lost = undated(list(before.values()))
    assert {path for path, why in kept.items() if why.startswith("repeats")} | lost == paths
    assert len(lost) == 2
    for path in lost:
        assert before[path]["expression_date"] == "2025-07-08"
    for path in paths:
        assert after[path]["expression_date"] == "2026-07-01"
        assert not after[path]["metadata"].keys() & {*KINDS, "expression_date_kind"}
        assert "section_date_text" not in after[path]["metadata"]
    # A table with the day of its page is no reason; that row is held because its text ended.
    assert kept[f"{VT}/1700-deductions/block-49"] == "the text ended"


def test_georgia_dates_no_month_page_with_an_amount(base: Path) -> None:
    rows = _rows(base, GEORGIA, GEORGIA.old)
    _, kept = GEORGIA.dates(list(rows.values()))
    pages = {
        path.rpartition("/")[0].removeprefix(f"{GA}/")
        for path, why in kept.items()
        if why == "a month on a page with an amount"
    }
    assert pages == {
        "3035",
        "3040",
        "3110",
        "3125",
        "3210",
        "3235",
        "3315",
        "3320",
        "3355",
        "3370",
        "3375",
        "3400",
        "3405",
        "3420",
        "3425",
        "3630",
        "3715",
        "3720",
        "3730",
        "3810",
    }
    for row in _dated(_rows(base, GEORGIA, GEORGIA.new)).values():
        if "expression_date_month_only" in row["metadata"]:
            assert "$" not in row["body"]


def test_an_inherited_date_is_marked(base: Path) -> None:
    rows = _rows(base, CONNECTICUT, CONNECTICUT.new)
    marked = 0
    for path, row in _dated(rows).items():
        data = row["metadata"]
        source = data["section_date_citation_path"].rpartition("/")[0]
        if source == row["parent_citation_path"]:
            assert "section_date_basis" not in data, path
            continue
        marked += 1
        assert data["section_date_inherited_from"] == source
        assert (
            rows[data["section_date_basis_citation_path"]]["body"].strip()
            == (data["section_date_basis"])
        )
    assert marked == 439


def test_vermonts_editions_are_revisions(base: Path) -> None:
    after = _rows(base, VERMONT, VERMONT.new)
    revised = {
        (row["parent_citation_path"].removeprefix(f"{VT}/"), row["metadata"]["section_date_text"])
        for row in _dated(after).values()
        if "manual_revision_date" in row["metadata"]
    }
    assert revised == {
        ("1700-deductions", "Date: 10/01/2025"),
        ("2400-recertification", "Release Date: 12/15/2025"),
    }


def _vt_page(*, update: str, heading: str = "200.2 Last Update") -> list[dict]:
    page = f"{VT}/application"
    common = {"kind": "block", "parent_citation_path": page, "metadata": {}}
    return [
        {"citation_path": page, "kind": "document", "body": None, "metadata": {}},
        {**common, "citation_path": f"{page}/block-1", "heading": "200 Application", "body": "x"},
        {**common, "citation_path": f"{page}/block-2", "heading": heading, "body": update},
    ]


def test_vermont_refuses_what_it_cannot_read() -> None:
    good = _vt_page(update="Release #25-6\n\nEffective Date 12/15/2025\n\nLegal Base")
    assert [fields["manual_effective_date"] for _, fields in vermont(good)] == ["2025-12-15"] * 2
    with pytest.raises(ValueError, match="not one date"):
        list(vermont(_vt_page(update="Effective Date: 12/15/2025\n\nSeen 12/16/2025")))
    with pytest.raises(ValueError, match="not one date"):
        list(vermont(_vt_page(update="Release #25-6")))
    with pytest.raises(ValueError, match="another chapter"):
        list(vermont(_vt_page(update="Date: 12/15/2025", heading="300.2 Last Update")))
    with pytest.raises(ValueError, match="at the end"):
        list(vermont(_vt_page(update="Date: 12/15/2025", heading="200.2 More")))


@pytest.mark.parametrize(
    ("printed", "day"),
    [("September 2019", "2019-10-01"), ("December 2023", "2024-01-01")],
)
def test_a_month_becomes_the_first_day_of_the_next(printed: str, day: str) -> None:
    fields = month_fields("manual_effective_date", printed, f"Effective Date: {printed}", "a/b")
    assert fields["manual_effective_date"] == day


def test_georgia_refuses_a_second_date_line() -> None:
    page = f"{GA}/9999"
    head = (
        "Georgia Division of Family and Children Services SNAP Policy Manual Policy Title: "
        "Test Effective Date: July 2024 Chapter: 9900 Policy Number: 9999"
    )
    row = {
        "citation_path": f"{page}/block-1",
        "kind": "block",
        "parent_citation_path": page,
        "body": head,
    }
    document = {"citation_path": page, "kind": "document", "body": None}
    assert len(list(georgia([document, row]))) == 1
    with pytest.raises(ValueError, match="another date line"):
        list(georgia([document, {**row, "body": f"{head} Effective Date: May 2020"}]))
    with pytest.raises(ValueError, match="another page head"):
        list(georgia([document, {**row, "body": "Effective Date: July 2024 Chapter: 1"}]))


def test_connecticut_refuses_a_second_date_line() -> None:
    page = f"{CT}/item"
    document = {
        "citation_path": page,
        "kind": "document",
        "body": None,
        "metadata": {"toc_id": "item", "toc_parent": "#"},
    }
    row = {
        "citation_path": f"{page}/block-1",
        "kind": "block",
        "parent_citation_path": page,
        "heading": "Last Update",
        "body": "Source #1\n\nEffective Date: 5/15/19",
    }
    navigation = {"citation_path": f"{CT}/navigation", "kind": "document", "body": None}
    navigation["metadata"] = {"toc_id": "navigation", "toc_parent": "#"}
    basis = {"citation_path": CT_BASIS_ROW, "kind": "block", "body": CT_BASIS, "heading": "x"}
    basis["parent_citation_path"] = navigation["citation_path"]
    original = [navigation, basis, document, row]
    ((_, fields),) = connecticut(original)
    assert fields["manual_effective_date"] == "2019-05-15"
    with pytest.raises(ValueError, match="2 date lines"):
        list(
            connecticut([*original[:3], {**row, "body": f"{row['body']}\nEffective Date: 6/1/20"}])
        )
    with pytest.raises(ValueError, match="something else"):
        list(connecticut([document, row]))


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("Count the income of the member.", None),
        ("Effective July 4, 2025, the exemption ends.", "prints another day"),
        ("Beginning 10/01/2025 count it.", "prints another day"),
        ("Benefits start on January 1, 2026.", "prints a day in the month of its page"),
        ("The member was born on March 3, 1990.", None),
    ],
)
def test_rows_with_a_day_of_their_own_are_held(body: str, reason: str | None) -> None:
    fields = month_fields("manual_effective_date", "January 2026", "x", "a/b")
    row = {"citation_path": f"{GA}/1/block-2", "parent_citation_path": f"{GA}/1", "body": body}
    assert held(row, fields, []) == reason


def test_rows_whose_module_waits_for_a_signature_are_held() -> None:
    fields = date_fields("manual_effective_date", "2025-12-15", "Effective Date: 12/15/2025", "x")
    page = f"{VT}/900-students"
    row = {"citation_path": f"{page}/block-12", "parent_citation_path": page, "body": "Training"}
    assert held(row, fields, []) == "encoded, waits for a signature"
    assert held(row | {"citation_path": f"{page}/block-13"}, fields, []) is None


def test_rows_whose_text_ended_are_held() -> None:
    assert not ENDED & (LANDED | ENCODED)
    fields = date_fields("manual_effective_date", "2026-02-01", "Effective Date: January 2026", "x")
    page = f"{GA}/3105"
    row = {"citation_path": f"{page}/block-16", "parent_citation_path": page, "body": "Interview"}
    assert held(row, fields, []) == "the text ended"
    assert held(row | {"citation_path": f"{page}/block-17"}, fields, []) is None


def test_landed_rows_and_the_rows_under_a_landed_page_are_held() -> None:
    fields = vermont_line(
        {"citation_path": "a/b", "body": "Release # 25-3\n\nEffective Date: 08/22/2025"}
    )
    for path in (f"{GA}/3035/block-11", f"{GA}/3612/block-2"):
        row = {"citation_path": path, "parent_citation_path": path.rpartition("/")[0], "body": ""}
        assert held(row, fields, []) == "landed"


def test_a_row_that_a_reader_found_is_held() -> None:
    fields = month_fields("manual_effective_date", "January 2026", "x", "a/b")
    page = f"{GA}/3105"
    row = {"citation_path": f"{page}/block-29", "parent_citation_path": page, "body": ""}
    assert held(row, fields, []) == "read: another start"


def test_a_table_is_repeated_only_whole_and_in_order() -> None:
    table = ["209", "223", "261"]
    assert repeats("1 $209 2 $223 3 $261 and $5", table)
    assert not repeats("1 $209 2 $223", table)
    assert not repeats("1 $209 2 $261 3 $223", table)
