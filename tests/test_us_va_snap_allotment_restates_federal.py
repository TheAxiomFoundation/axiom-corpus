"""The Virginia SNAP allotment tables, checked against the federal values."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import fitz
import pytest

import scripts.repro.us_va_snap_allotment_restates_federal as tables
from scripts.repro.us_va_snap_allotment_restates_federal import (
    FEDERAL_HEADER,
    PARENT,
    REPO_ROOT,
    SOURCE_VERSION,
    TEXT_HEADER,
    TEXT_TITLE,
    VERSION,
    AllotmentCheckError,
    Federal,
    build_scope,
    check_table,
    check_tables,
    load_inputs,
    read_federal,
    read_text,
    restates_federal,
)

CORPUS = REPO_ROOT / "data" / "corpus"
SCOPE = "us-va/manual"
FEDERAL = Federal(
    maximum={1: 298, 2: 546, 3: 785, 4: 994, 5: 1183, 6: 1421, 7: 1571, 8: 1789, 9: 2007, 10: 2225},
    minimum=24,
)
Row = tuple[int, int, dict[int, int]]
GOOD: list[Row] = [
    (0, 0, dict(FEDERAL.maximum)),
    (1, 3, {size: value - 1 for size, value in FEDERAL.maximum.items()}),
]


def _page(rows: list[Row]) -> fitz.Page:
    """A page with the printed layout: amounts right-aligned under their household size."""
    page = fitz.open().new_page(width=792, height=612)
    page.insert_text((20, 50), "Monthly", fontsize=8)
    page.insert_text((55, 50), "Net", fontsize=8)
    centers = {size: 120 + 60 * size for size in range(1, 11)}
    for size, center in centers.items():
        width = fitz.get_text_length(str(size), fontsize=8)
        page.insert_text((center - width / 2, 50), str(size), fontsize=8)
    for index, (low, high, amounts) in enumerate(rows):
        y = 80 + 15 * index
        for x, word in ((20, str(low)), (50, "-"), (60, str(high))):
            page.insert_text((x, y), word, fontsize=8)
        for size, amount in amounts.items():
            width = fitz.get_text_length(str(amount), fontsize=8)
            page.insert_text((centers[size] + 20 - width, y), str(amount), fontsize=8)
    return page


def _text(rows: list[Row]) -> str:
    lines = [
        f"{low} - {high} {' '.join(str(amounts[size]) for size in sorted(amounts))}"
        for low, high, amounts in rows
    ]
    return "\n".join([TEXT_HEADER, TEXT_TITLE, *lines])


def _check(rows: list[Row], text: list[Row] | None = None) -> list[str]:
    page = _page(rows)
    return check_table(_text(text or rows), page, FEDERAL, first_income=0).errors


def test_a_table_with_the_federal_values_passes() -> None:
    assert _check(GOOD) == []


@pytest.mark.parametrize("size", range(1, 11))
def test_one_wrong_cell_fails(size: int) -> None:
    low, high, amounts = GOOD[1]
    wrong = [GOOD[0], (low, high, {**amounts, size: amounts[size] + 1})]
    # The page and the text agree with each other, so only the federal value shows it.
    assert len(_check(wrong)) == 1
    assert "federal" in _check(wrong)[0]
    # The page is right and only the unit text is wrong.
    assert _check(GOOD, text=wrong) == ["the unit text and the PDF page have different rows"]


def test_a_value_must_hold_for_the_whole_band() -> None:
    low, _high, amounts = GOOD[1]
    assert any("federal" in error for error in _check([GOOD[0], (low, 4, amounts)]))


def test_a_gap_between_bands_fails() -> None:
    _low, high, amounts = GOOD[1]
    assert _check([GOOD[0], (2, high, amounts)]) == ["band 2-3 does not start at 1"]


def test_a_value_must_hold_for_the_low_end_of_the_band() -> None:
    low, high, amounts = GOOD[1]
    assert any("federal" in error for error in _check([(0, high, amounts)]))
    assert _check([GOOD[0], (low, high, amounts)]) == []


def test_a_blank_where_a_larger_household_gets_an_amount_fails() -> None:
    low, high, amounts = GOOD[1]
    rows = [GOOD[0], (low, high, {size: v for size, v in amounts.items() if size != 4})]
    assert _check(rows) == ["net income 1-3, 4 persons: blank, federal [993]"]


def test_an_amount_under_another_household_size_fails() -> None:
    """The text is the same with a blank for 1 person or for 10; only the page tells them apart."""
    low, high, amounts = GOOD[1]
    values = [amounts[size] for size in range(2, 11)]
    shifted = [GOOD[0], (low, high, dict(zip(range(1, 10), values, strict=True)))]
    right = [GOOD[0], (low, high, dict(zip(range(2, 11), values, strict=True)))]
    assert _text(shifted) == _text(right)
    assert _check(right) == []
    # Nine amounts are wrong, and 10 persons have none.
    assert len(_check(shifted)) == 10


def test_a_blank_cell_is_counted_and_not_compared() -> None:
    low, high, amounts = GOOD[1]
    rows = [GOOD[0], (low, high, {size: v for size, v in amounts.items() if size != 1})]
    result = check_table(_text(rows), _page(rows), FEDERAL, first_income=0)
    assert (result.errors, result.cell_count, result.blank_cell_count) == ([], 19, 1)
    assert result.blanks == {1: [(1, 297)]}


@pytest.mark.parametrize(
    "body",
    [
        _text(GOOD).replace(TEXT_TITLE, ""),
        _text(GOOD) + " 2225*",
        _text(GOOD).replace("0 - 0", "0 0"),
        _text(GOOD) + "\nSee Part II.",
    ],
)
def test_text_that_is_not_only_the_table_is_refused(body: str) -> None:
    with pytest.raises(AllotmentCheckError):
        read_text(body)


def test_the_federal_minimum_and_rounding() -> None:
    # 30 percent of 3 is 0.90, rounded up to 1; of 4 it is 1.20, rounded up to 2.
    assert [FEDERAL.allotment(4, income) for income in (0, 3, 4, 10, 11)] == [
        994, 993, 992, 991, 990,
    ]  # fmt: skip
    assert [FEDERAL.allotment(size, 5000) for size in (1, 2, 3)] == [24, 24, 0]


def test_a_federal_table_of_another_form_is_refused() -> None:
    row = " ".join(f"${n}" for n in range(1, 8))
    body = FEDERAL_HEADER + " ".join(f"{size} {row}" for size in range(1, 9))
    assert read_federal(f"{body} Each Additional Member {row}").maximum[10] == 3
    last = f"Each Additional Member {row}"
    for other in (
        f"{body} Each Member {row}",
        f"{body} {last}".replace("Alaska (Urban) ", ""),
        f"{body} {last}".replace("5 $1", "5 $1 $1"),
        f"{body} {last}x",
    ):
        with pytest.raises(AllotmentCheckError, match="another form"):
            read_federal(other)


@pytest.fixture(scope="module")
def inputs() -> Iterator[tuple[dict[str, str], dict[str, fitz.Page], Federal]]:
    yield load_inputs(CORPUS)


def test_the_federal_values_come_from_the_usda_table(inputs: tuple) -> None:
    assert inputs[2] == FEDERAL


def test_every_printed_amount_is_the_federal_value(inputs: tuple) -> None:
    facts = restates_federal(check_tables(*inputs))
    parent = facts.pop(PARENT)
    assert len(facts) == parent["unit_count"] == 90
    assert all(unit["verified_equal"] is True for unit in [parent, *facts.values()])
    assert (parent["band_count"], parent["cell_count"], parent["blank_cell_count"]) == (
        2225, 13496, 8754,
    )  # fmt: skip
    assert (parent["net_income_low"], parent["net_income_high"]) == (0, 7413)
    for key in ("band_count", "cell_count", "blank_cell_count"):
        assert sum(unit[key] for unit in facts.values()) == parent[key]
    # Where the table is blank for one and two persons, the minimum benefit still applies.
    blanks = {c["household_size"]: c["federal_values_if_eligible"] for c in parent["blank_columns"]}
    assert blanks == {1: [24], 2: [24], **{size: [0] for size in range(3, 10)}}
    assert [c["from_net_income"] for c in parent["blank_columns"]] == [
        2154, 2911, 2614, 3311, 3941, 4734, 5234, 5961, 6687,
    ]  # fmt: skip


def test_a_missing_page_or_a_missing_end_is_not_verified(inputs: tuple) -> None:
    bodies, pages, federal = inputs
    page = f"{PARENT}/table-page-"
    # Pages 7 and 8 are each right, but page 8 stands in both places.
    twice = check_tables(
        {**bodies, f"{page}7": bodies[f"{page}8"]},
        {**pages, f"{page}7": pages[f"{page}8"]},
        federal,
    )
    assert twice[f"{page}7"].errors and twice[f"{page}8"].errors
    # The last page repeats the page before it, so the last incomes are absent.
    short = check_tables(
        {**bodies, f"{page}90": bodies[f"{page}89"]},
        {**pages, f"{page}90": pages[f"{page}89"]},
        federal,
    )
    assert any("the tables stop before" in error for error in short[f"{page}90"].errors)


def test_a_blank_above_an_amount_is_refused(inputs: tuple) -> None:
    results = check_tables(*inputs)
    results[f"{PARENT}/table-page-1"].blanks[1] = [(0, 298)]
    with pytest.raises(AllotmentCheckError, match="1 persons: a blank cell stands above"):
        restates_federal(results)


def test_a_file_that_differs_from_its_lock_is_refused(tmp_path: Path) -> None:
    jurisdiction, document_class, version = tables.FEDERAL_SCOPE
    path = tmp_path / "provisions" / jurisdiction / document_class / f"{version}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_bytes((CORPUS / path.relative_to(tmp_path)).read_bytes().replace(b"$298", b"$299"))
    with pytest.raises(AllotmentCheckError, match="differs from its lock"):
        tables._locked_file(tmp_path, tables.FEDERAL_SCOPE, ".jsonl")


def test_a_planted_wrong_cell_is_not_verified_and_stops_the_build(
    inputs: tuple, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bodies, pages, federal = inputs
    path = f"{PARENT}/table-page-45"
    _low, _high, amounts = read_text(bodies[path])[3]
    planted = bodies[path].replace(f" {amounts[2]} ", f" {amounts[2] + 1} ", 1)
    assert planted != bodies[path]
    facts = restates_federal(check_tables({**bodies, path: planted}, pages, federal))
    assert [p for p, unit in facts.items() if not unit["verified_equal"]] == [path, PARENT]

    monkeypatch.setattr(
        tables, "load_inputs", lambda _base: ({**bodies, path: planted}, pages, federal)
    )
    with pytest.raises(AllotmentCheckError, match="table-page-45"):
        build_scope(source_base=CORPUS, base=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_another_federal_table_is_not_verified(inputs: tuple) -> None:
    bodies, pages, federal = inputs
    other = Federal(maximum={**federal.maximum, 6: 1422}, minimum=federal.minimum)
    assert not restates_federal(check_tables(bodies, pages, other))[PARENT]["verified_equal"]


def test_the_successor_changes_only_metadata(tmp_path: Path) -> None:
    report = build_scope(source_base=CORPUS, base=tmp_path)
    assert (report.row_count, report.revised_row_count) == (632, 91)

    def rows(base: Path, version: str) -> list[dict]:
        path = base / "provisions" / SCOPE / f"{version}.jsonl"
        return [json.loads(line) for line in path.read_text().split("\n") if line.strip()]

    old, new = rows(CORPUS, SOURCE_VERSION), rows(tmp_path, VERSION)
    versioned = {"metadata", "source_path", "version", "id", "parent_id"}
    for before, after in zip(old, new, strict=True):
        assert {k: v for k, v in before.items() if k not in versioned} == {
            k: v for k, v in after.items() if k not in versioned
        }
        added = after["metadata"].keys() - before["metadata"].keys()
        path = after["citation_path"]
        is_table = path == PARENT or path.startswith(f"{PARENT}/")
        assert ("restates_federal" in added) is is_table
        assert added - {"restates_federal"} == {"successor_of_version", "successor_of_source_path"}
