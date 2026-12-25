"""Tables of named PDF pages, and page lists for the two sorting options (#1206).

``extraction.table_rows`` writes the tables of the pages it names row by row, at
their own place. ``sort_text`` and ``sort_blocks`` take a list of pages as well as
``true``. Every PDF here is made up, except the two saved ones that show that
nothing changes without these options.
"""

from __future__ import annotations

from itertools import pairwise
from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]
import pymupdf  # type: ignore[import-untyped]
import pytest

from axiom_corpus.corpus import documents as documents_module

LEADING = 14
FIXTURES = Path(__file__).parent / "fixtures"

SIZES = [("Size", "Amount"), ("1", "$306"), ("2", "$562")]


def _text(page: Any, x: float, y: float, *lines: str) -> None:
    for index, line in enumerate(lines):
        page.insert_text((x, y + index * LEADING), line, fontname="helv", fontsize=10)


class _Table:
    """A table to draw: its rules or shading, and its cells row by row.

    A cell is one string whose printed lines are separated by newlines; an empty
    line leaves its height free, as a State manual does to set a mark beside the
    second line of the first column.
    """

    def __init__(self, xs: tuple[float, ...], top: float, rows: list[tuple[str, ...]]) -> None:
        self.xs, self.rows, self.ys = xs, rows, [top]
        for row in rows:
            height = LEADING * max(cell.count("\n") + 1 for cell in row) + 6
            self.ys.append(self.ys[-1] + height)

    def rules(
        self, page: Any, *, tall: tuple[int, int] | None = None, wide: tuple[int, int] | None = None
    ) -> None:
        """Draw the rules, but not the one below the ``tall`` cell or right of the ``wide`` one."""
        for row, y in enumerate(self.ys):
            for column, (left, right) in enumerate(pairwise(self.xs)):
                if (row - 1, column) != tall:
                    page.draw_line((left, y), (right, y))
        for column, x in enumerate(self.xs):
            for row, (top, bottom) in enumerate(pairwise(self.ys)):
                if (row, column - 1) != wide:
                    page.draw_line((x, top), (x, bottom))

    def shading(self, page: Any) -> None:
        for top, bottom in zip(self.ys, self.ys[1:], strict=False):
            for left, right in zip(self.xs, self.xs[1:], strict=False):
                box = fitz.Rect(left, top, right, bottom)
                page.draw_rect(box, color=None, fill=(0.9, 0.9, 0.9))

    def row(self, page: Any, index: int) -> None:
        for x, cell in zip(self.xs, self.rows[index], strict=False):
            _text(page, x + 5, self.ys[index] + 12, *cell.split("\n"))

    def draw(self, page: Any) -> None:
        self.rules(page)
        for index in range(len(self.rows)):
            self.row(page, index)


def _page(document: Any, *parts: Any) -> Any:
    """Add a page and draw its parts in this order: a table, or (x, y, line, ...)."""
    page = document.new_page()
    for part in parts:
        if isinstance(part, _Table):
            part.draw(page)
        else:
            _text(page, *part)
    return page


def _pdf(*parts: Any) -> bytes:
    document = fitz.open()
    _page(document, *parts)
    return document.tobytes()


def _bodies(content: bytes, **extraction: Any) -> list[str]:
    blocks = documents_module._extract_pdf_blocks(content, extraction=extraction)
    return [block.body for block in blocks]


def _table_body(content: bytes, **extraction: Any) -> str:
    """The one page read with ``table_rows``, holding each word of the page once.

    The bars that keep the place of an empty cell are no words of the page.
    """
    (default,) = _bodies(content)
    (body,) = _bodies(content, table_rows=[1], **extraction)
    assert sorted(word for word in body.split() if word != "|") == sorted(default.split())
    return body


# 1. The rows of a table ----------------------------------------------------------


def test_a_table_drawn_after_the_text_below_it_stands_at_its_own_place() -> None:
    content = _pdf(
        (72, 72, "13.6 Net income"),
        (72, 250, "13.7 Destitute households", "may have little income."),
        _Table((72, 160, 260), 100, SIZES),
    )

    assert _bodies(content) == [
        "13.6 Net income 13.7 Destitute households may have little income. "
        "Size Amount 1 $306 2 $562"
    ]
    assert _table_body(content) == (
        "13.6 Net income\n\nSize Amount\n1 $306\n2 $562\n\n"
        "13.7 Destitute households may have little income."
    )


def test_tables_side_by_side_are_written_one_after_the_other() -> None:
    # The right table starts a little higher and is longer, and the file draws the
    # two row by row, as New Mexico's income guideline card does.
    left = _Table((72, 130, 190), 102, [("Size", "Limit"), ("1", "$1,330"), ("2", "$1,804")])
    right = _Table((220, 280, 340), 100, [*SIZES, ("3", "$808")])
    document = fitz.open()
    page = _page(document, (72, 72, "Standards"), (72, 300, "Revised 9-15-2026"))
    left.rules(page)
    right.rules(page)
    for index in range(4):
        for table in (left, right):
            if index < len(table.rows):
                table.row(page, index)
    content = document.tobytes()

    assert "1 $1,330 1 $306 2 $1,804 2 $562" in _bodies(content)[0]
    assert _table_body(content) == (
        "Standards\n\nSize Limit\n1 $1,330\n2 $1,804\n\n"
        "Size Amount\n1 $306\n2 $562\n3 $808\n\nRevised 9-15-2026"
    )


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        pytest.param(
            [
                ("Resources\n- Incorporated\n- Unincorporated", "\n\nY", "\nN", "\n390.14"),
                ("Cash", "Y", "", "390.06"),
                ("Liens\n- Liquid\n- Not liquid and not\nto be sold", "", "\nN\nN", "\n\n390.14"),
            ],
            "Resources\n- Incorporated |  | N | 390.14\n- Unincorporated Y\nCash | Y |  | 390.06\n"
            "Liens\n- Liquid |  | N\n- Not liquid and not |  | N | 390.14\nto be sold",
            id="yes-or-no marks beside the second and third line",
        ),
        pytest.param(
            [("Heating\nTelephone\nShelter\nHomeless\nOther", "$930\n$50\n\n$206")],
            "Heating $930\nTelephone $50\nShelter\nHomeless $206\nOther",
            id="a label without an amount stands alone",
        ),
        pytest.param(
            [("Utilities\nHeating\nTelephone", "\n$930\n$50"), ("Shelter", "$769")],
            "Utilities\nHeating $930\nTelephone $50\nShelter $769",
            id="all labels in one cell and all amounts in the next",
        ),
        pytest.param(
            [("$0 - $249.99\n$250 - $999.99\n$1,000 or more", "One (1)\nThree (3)\nSix (6)")],
            "$0 - $249.99 One (1)\n$250 - $999.99 Three (3)\n$1,000 or more Six (6)",
            id="ranges in the first cell",
        ),
        pytest.param(
            [("1\n2\n3", "$5\nNone\n$7", "Yes\nNo\nYes")],
            "1 $5 Yes\n2 None No\n3 $7 Yes",
            id="a word among the amounts",
        ),
        pytest.param(
            [("Cash\nHome\nCar", "Yes\nNo\nYes")],
            "Cash Yes\nHome No\nCar Yes",
            id="yes is a mark and no word",
        ),
        pytest.param(
            [("130%\nof the\nlimit", "Net\nincome\n100%")],
            "130% of the limit Net income 100%",
            id="a heading with one amount in it is no list",
        ),
        pytest.param(
            [("Household\nsize", "Gross income\nlimit"), ("Each other\nmember", "$616")],
            "Household size Gross income limit\nEach other member $616",
            id="a wrapped label keeps its words together",
        ),
        pytest.param(
            [("Each\nadditional\nmember", "\n$616", "\n$474")],
            "Each additional member $616 $474",
            id="amounts at the middle of a wrapped label",
        ),
        pytest.param(
            [("1", "$348", "\n$2,660", "\n$2,660"), ("2", "$612", "\n$3,607", "\n$3,607")],
            "1 $348 $2,660 $2,660\n2 $612 $3,607 $3,607",
            id="amounts lower in the row than their label",
        ),
        pytest.param(
            [("(A) Advances", "Wages paid before\nthe work is done.", "Not if paid\nfor travel.")],
            "(A) Advances Wages paid before the work is done. Not if paid for travel.",
            id="columns of running text",
        ),
        pytest.param(
            [
                ("", "SNAP", "TDAP", "OHEP"),
                ("1", "$306", "$348", "$2,660"),
                ("2", "$562", "", "$3,607"),
                ("3", "", "", "$4,553"),
                ("4", "", "$1,023", ""),
            ],
            "| SNAP | TDAP | OHEP\n1 $306 $348 $2,660\n2 | $562 |  | $3,607\n"
            "3 |  |  | $4,553\n4 |  | $1,023",
            id="an empty cell before a filled one keeps its place",
        ),
        pytest.param(
            [("1\n2\n3", "$1,729\n\n$2,960", "$1,330\n$1,804\n")],
            "1 $1,729 $1,330\n2 |  | $1,804\n3 $2,960",
            id="a missing amount in a list keeps its place",
        ),
        pytest.param(
            [("Heating\nTelephone\nWater", "$930 per month\n$50 per month\n$36 per month")],
            "Heating $930 per month\nTelephone $50 per month\nWater $36 per month",
            id="a list of amounts with a unit",
        ),
        pytest.param(
            [("Heating\nTelephone\nWater\nNotice", "$930 per month\nNone\n36 dollars\n30 days")],
            "Heating $930 per month\nTelephone None\nWater 36 dollars\nNotice 30 days",
            id="numbers with a unit, and none",
        ),
        pytest.param(
            [("Heating\nTelephone", "$930\nNone")],
            "Heating $930\nTelephone None",
            id="one amount and none",
        ),
        pytest.param(
            [("1. Rent\n2. Heating", "Paid by the\nhousehold.")],
            "1. Rent 2. Heating Paid by the household.",
            id="numbered labels are no amounts",
        ),
        pytest.param(
            [("Telephone", "$50\n$60")],
            "Telephone $50 $60",
            id="two amounts beside one label",
        ),
        pytest.param(
            [("Earned income\nCare\nMedical\nHomeless", "20%\nActual costs\nOver $35\n$206")],
            "Earned income 20%\nCare Actual costs\nMedical Over $35\nHomeless $206",
            id="a list of which one amount is a word",
        ),
        pytest.param(
            [("Earned income\nCosts of a home", "20% of gross pay\n50 % of net income")],
            "Earned income 20% of gross pay\nCosts of a home 50 % of net income",
            id="a list of percentages with words",
        ),
        pytest.param(
            [("Example 1", "Ann pays $150 for\nmedicine. It rises\nto $160 in May.")],
            "Example 1 Ann pays $150 for medicine. It rises to $160 in May.",
            id="running text with sums of money",
        ),
        pytest.param(
            [("Ann is 70 and\nlives alone.", "She pays $150 for\nrent and $20 for gas.")],
            "Ann is 70 and lives alone. She pays $150 for rent and $20 for gas.",
            id="running text with a sum in each line beside other text",
        ),
        pytest.param(
            [("+136", "\nMember $947", "Member $947\nup to households\nof 10 members")],
            "+136 Member $947 Member $947 up to households of 10 members",
            id="sums in single lines beside a wrapped text",
        ),
    ],
)
def test_the_cells_of_a_row(rows: list[tuple[str, ...]], expected: str) -> None:
    xs = (72, 190, 300, 410, 520)[: len(rows[0]) + 1]

    assert _table_body(_pdf(_Table(xs, 100, rows))) == expected


def _merged(rows: list[tuple[str, ...]], **merged: tuple[int, int]) -> bytes:
    """Draw a table with a ``tall`` or ``wide`` cell, named by its row and column."""
    document = fitz.open()
    page = document.new_page()
    table = _Table((72, 160, 260, 360), 100, rows)
    table.rules(page, **merged)
    for index in range(len(rows)):
        table.row(page, index)
    return document.tobytes()


def test_a_cell_over_two_rows_has_an_empty_place_in_the_second() -> None:
    rows = [("Size", "Gross", "Net"), ("1", "$1,729", "$1,330"), ("2", "", "$1,804")]

    assert _table_body(_merged(rows, tall=(1, 1))) == (
        "Size Gross Net\n1 $1,729 $1,330\n2 |  | $1,804"
    )


def test_a_cell_over_two_columns_is_one_cell() -> None:
    rows = [("Size", "Monthly limits", ""), ("1", "$1,729", "$1,330")]

    assert _table_body(_merged(rows, wide=(0, 1))) == "Size Monthly limits\n1 $1,729 $1,330"


def test_a_bar_that_the_page_prints_is_a_word_like_any_other() -> None:
    content = _pdf((72, 72, "SNAP | TANF"), _Table((72, 160, 260, 360), 100, [("2", "", "$9")]))
    (body,) = _bodies(content, table_rows=[1])

    assert body == "SNAP | TANF\n\n2 |  | $9"


def test_characters_without_width_are_left_out() -> None:
    document = fitz.open()
    page = _page(document, _Table((72, 160, 260), 100, [("Size", ""), ("1", "$306")]))
    writer = fitz.TextWriter(page.rect)
    writer.append((165, 112), "Amo\u200bunt \ufeff", font=fitz.Font("helv"), fontsize=10)
    writer.write_text(page)

    assert "\u200b" in page.get_text()
    assert _table_body(document.tobytes()) == "Size Amount\n1 $306"


def _lower(labels: str, *columns: tuple[float, str], leading: float = LEADING) -> bytes:
    """A table row with labels and, in the next cells, amounts so many points lower."""
    xs = (72, 190, 260, 330)[: len(columns) + 2]
    document = fitz.open()
    page = _page(document, _Table(xs, 100, [(labels, *("" for _ in columns))]))
    for x, (points, amounts) in zip(xs[1:], columns, strict=False):
        for index, amount in enumerate(amounts.split("\n")):
            _text(page, x + 5, 112 + points + index * leading, amount)
    return document.tobytes()


@pytest.mark.parametrize("points", [-5, -4, 2.5, 4, 5])
def test_an_amount_can_stand_a_little_lower_or_higher_than_its_label(points: float) -> None:
    content = _lower("Heating\nTelephone", (points, "$930\n$50"))

    assert _table_body(content) == "Heating $930\nTelephone $50"


@pytest.mark.parametrize(
    ("labels", "columns", "expected"),
    [
        pytest.param(
            "Heating\nTelephone",
            [(4, "$930\n$50"), (4, "$5\n$6")],
            "Heating $930 $5\nTelephone $50 $6",
            id="two columns of amounts",
        ),
        pytest.param("1\n2", [(4, "$306\n$562")], "1 $306\n2 $562", id="labels that are numbers"),
        pytest.param(
            "Heating\nTelephone\n",
            [(4, "$930\n$50\n$36")],
            "Heating $930\nTelephone $50\n| $36",
            id="an amount below the last label",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(4, "Paid each\nmonth only"), (0, "$930\n$50")],
            "Heating |  | $930\n| Paid each\nTelephone |  | $50\n| month only",
            id="labels on the same line before a nearer cell",
        ),
        pytest.param(
            "Paid each\nmonth only",
            [(4, "Heating\nTelephone"), (4, "$930\n$50")],
            "Paid each\n| Heating | $930\nmonth only\n| Telephone | $50",
            id="labels on the same line after a first cell",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(4, "$930\n$50"), (8, "Paid each\nmonth only")],
            "Heating $930\n|  | Paid each\nTelephone $50\n|  | month only",
            id="the first of two cells as near",
        ),
        pytest.param(
            "Heating\nTelephone\n\n\n\n",
            [(56, "Only in\nwinter"), (4, "$930\n$50")],
            "Heating |  | $930\nTelephone |  | $50\n| Only in\n| winter",
            id="a cell far below the amounts",
        ),
        pytest.param(
            "Heating\nTelephone\nWater",
            [(2, "$930\n\n$36")],
            "Heating $930\nTelephone\nWater $36",
            id="a label without an amount",
        ),
        pytest.param(
            "Each additional\nmember",
            [(7, "$616"), (7, "$474")],
            "Each additional member $616 $474",
            id="single amounts at the middle of a wrapped label",
        ),
    ],
)
def test_lower_amounts_in_other_rows(
    labels: str, columns: list[tuple[float, str]], expected: str
) -> None:
    assert _table_body(_lower(labels, *columns)) == expected


def test_an_amount_less_than_a_line_below_the_last_label_stands_alone() -> None:
    content = _lower("Heating\nTelephone\n", (0, "$930\n$50\n$36"), leading=13)

    assert _table_body(content) == "Heating $930\nTelephone $50\n| $36"


@pytest.mark.parametrize(
    ("labels", "points", "leading"),
    [
        pytest.param("Heating\nTelephone", 6, 14, id="nearly in the middle"),
        pytest.param("Heating\nTelephone", 7, 14, id="in the middle"),
        pytest.param("Heating\nTelephone", 9, 14, id="nearer to the next label"),
        pytest.param("Heating\n\nTelephone", 8, 28, id="far from the nearest"),
        pytest.param("Heating\n\nTelephone", -6, 12, id="two beside the first label"),
    ],
)
def test_amounts_between_the_lines_of_their_labels_are_refused(
    labels: str, points: float, leading: float
) -> None:
    with pytest.raises(ValueError, match=r"page 1: table_rows cannot tell .*\['\$930', '\$50'\]"):
        _bodies(_lower(labels, (points, "$930\n$50"), leading=leading), table_rows=[1])


def test_shading_does_not_cut_the_rows_of_a_ruled_table() -> None:
    # Word shades each printed line of a cell with a box of its own.
    table = _Table(
        (72, 190, 330), 100, [("(B) Farm\npayments", "Paid by the Farm\nAgency."), SIZES[1]]
    )
    document = fitz.open()
    page = document.new_page()
    for y in (102, 116):
        page.draw_rect(fitz.Rect(74, y, 188, y + 14), color=None, fill=(0.9, 0.9, 0.9))
    table.draw(page)

    assert _table_body(document.tobytes()) == "(B) Farm payments Paid by the Farm Agency.\n1 $306"


def test_a_table_drawn_with_shading_alone_is_read_too() -> None:
    document = fitz.open()
    page = _page(document, (72, 72, "11.1 Limits"), (72, 220, "11.2 Income"))
    shaded = _Table((72, 160, 260), 100, SIZES)
    shaded.shading(page)
    for index in range(3):
        shaded.row(page, index)
    _Table((72, 160, 260), 300, [("Wages", "Count")]).draw(page)

    assert _table_body(document.tobytes()) == (
        "11.1 Limits\n\nSize Amount\n1 $306\n2 $562\n\n11.2 Income\n\nWages Count"
    )


def test_tables_inside_a_frame_are_written_whole() -> None:
    # A chart of boxes: the frame is a table itself, and one of its cells holds two.
    frame = _Table((60, 330, 560), 80, [("STANDARDS", "ASSETS"), ("\n" * 6, "Vehicle: excluded")])
    left = _Table((70, 140, 190), 102, [("Shelter", "$769"), ("Homeless", "$205.66")])
    right = _Table((200, 260, 320), 102, [("Size 4", "$229"), ("Size 5", "$268")])
    document = fitz.open()
    page = _page(document, frame)
    left.rules(page)
    right.rules(page)
    for index in range(2):
        left.row(page, index)
        right.row(page, index)

    assert _table_body(document.tobytes()) == (
        "STANDARDS ASSETS\nShelter $769\nHomeless $205.66\nSize 4 $229\nSize 5 $268\n"
        "| Vehicle: excluded"
    )


def _shaded_in_frame(top: float, *tables: tuple[tuple[float, ...], list[tuple[str, ...]]]) -> bytes:
    """A ruled frame around shaded tables that stand beside each other."""
    document = fitz.open()
    frame = [("STANDARDS", "ASSETS"), ("\n" * 6, "Vehicle: excluded")]
    page = _page(document, _Table((60, 330, 560), 80, frame))
    shaded = [_Table(xs, top, rows) for xs, rows in tables]
    for table in shaded:
        table.shading(page)
    # The file writes the tables row by row, across both.
    for index in range(3):
        for table in shaded:
            if index < len(table.rows):
                table.row(page, index)
    return document.tobytes()


@pytest.mark.parametrize(
    ("tables", "expected"),
    [
        pytest.param(
            [
                ((70, 130, 190), SIZES),
                ((200, 260, 320), [("People", "Limit"), ("1", "$1,330"), ("2", "$1,804")]),
            ],
            "Size Amount\n1 $306\n2 $562\nPeople Limit\n1 $1,330\n2 $1,804\n| Vehicle: excluded",
            id="two tables",
        ),
        pytest.param(
            [((70, 130, 190), SIZES)],
            "Size Amount\n1 $306\n2 $562\n| Vehicle: excluded",
            id="one table",
        ),
        pytest.param(
            [((70, 130, 190), SIZES[:1])],
            "Size Amount Vehicle: excluded",
            id="one row is no table",
        ),
        pytest.param(
            [((70, 130, 190), [("Example", ""), ("22", "Ann applies."), ("", "She waits.")])],
            "Example 22 Ann applies. She waits. Vehicle: excluded",
            id="one row with two filled cells is no table",
        ),
        pytest.param(
            [((70, 190), [("Wages count,",), ("and so do tips.",)])],
            "Wages count, and so do tips. Vehicle: excluded",
            id="shaded lines of text are no table",
        ),
    ],
)
def test_shaded_tables_inside_a_ruled_frame(
    tables: list[tuple[tuple[float, ...], list[tuple[str, ...]]]], expected: str
) -> None:
    assert _table_body(_shaded_in_frame(104, *tables)) == f"STANDARDS ASSETS\n{expected}"


def test_a_shaded_table_that_fills_a_ruled_cell_is_refused() -> None:
    # Its boxes join the rules of the cell, so its rows can't be told from shaded text.
    content = _shaded_in_frame(101, ((61, 140, 329), SIZES))
    with pytest.raises(ValueError, match="page 1: table_rows cannot tell which table shaded"):
        _bodies(content, table_rows=[1])

    # A clear table in the other cell doesn't help.
    document = fitz.open("pdf", _shaded_in_frame(101, ((331, 440, 559), SIZES)))
    clear = _Table((70, 130, 190), 110, SIZES)
    clear.shading(document[0])
    for index in range(3):
        clear.row(document[0], index)
    with pytest.raises(ValueError, match="page 1: table_rows cannot tell which table shaded"):
        _bodies(document.tobytes(), table_rows=[1])

    one_line = _shaded_in_frame(101, ((61, 140, 329), SIZES[:1]))
    assert _table_body(one_line) == "STANDARDS ASSETS\nSize Amount Vehicle: excluded"


def test_words_beside_a_shaded_table_in_a_ruled_cell_are_refused() -> None:
    document = fitz.open("pdf", _shaded_in_frame(124, ((70, 130, 190), SIZES)))
    _text(document[0], 70, 114, "Limits")
    _text(document[0], 200, 156, " ")
    assert _table_body(document.tobytes()) == (
        "STANDARDS ASSETS\nLimits Vehicle: excluded\nSize Amount\n1 $306\n2 $562"
    )

    # The last column has no shading, so the finder leaves it out.
    _text(document[0], 200, 156, "a month")
    with pytest.raises(ValueError, match="page 1: table_rows cannot tell which table shaded"):
        _bodies(document.tobytes(), table_rows=[1])


@pytest.mark.parametrize("ruled", [0, 1])
def test_a_shaded_table_with_a_single_ruled_row_is_refused(ruled: int) -> None:
    # The rules around one row are a table for the finder, and the other rows are none.
    document = fitz.open()
    shaded = _Table((72, 160, 260), 100, SIZES)
    page = document.new_page()
    shaded.shading(page)
    _Table((72, 160, 260), shaded.ys[ruled], SIZES[:1]).rules(page)
    for index in range(3):
        shaded.row(page, index)

    with pytest.raises(ValueError, match="page 1: table_rows cannot tell which table shaded"):
        _bodies(document.tobytes(), table_rows=[1])


def test_only_the_lines_of_a_cell_around_a_table_stay_apart() -> None:
    # The cell of the small table has one line of its own, a title, and stays in its row.
    # The cell beside it has two lines and holds no table, so it stays whole.
    frame = _Table((60, 330, 560), 80, [("Homeless" + "\n" * 4, "Count the cost of\nhousing.")])
    content = _pdf(frame, _Table((70, 160, 250), 102, [("Standard", "$205.66")]))

    assert _table_body(content) == "Homeless Count the cost of housing.\nStandard $205.66"


def test_a_table_inside_a_page_border_stands_among_the_lines_around_it() -> None:
    # South Carolina's manual frames its pages, and the finder takes the frame for a table.
    document = fitz.open()
    page = _page(
        document,
        _Table((50, 300, 560), 50, [("SNAP manual", "Volume 73"), ("\n" * 20, "")]),
        (60, 100, "Codes of admission"),
        (60, 114, "for non-citizens"),
        _Table((72, 160, 260), 130, SIZES),
        (60, 220, "A non-immigrant is a person", "admitted for a time."),
    )
    # The cell with the text reaches over both columns.
    page.draw_rect(fitz.Rect(299, 71, 301, 73), color=None, fill=(1, 1, 1))

    assert _table_body(document.tobytes()) == (
        "SNAP manual Volume 73\nCodes of admission\nfor non-citizens\nSize Amount\n1 $306\n"
        "2 $562\nA non-immigrant is a person\nadmitted for a time."
    )


# 2. The text around a table ------------------------------------------------------

LEFT = ("Left one", "left two", "left three", "left four", "left five", "left six")


def test_two_columns_of_text_keep_their_order() -> None:
    table = _Table((320, 380, 440), 95, SIZES)
    content = _pdf((72, 72, "Title"), (72, 100, *LEFT), table, (320, 180, "Right one", "right two"))

    text = "Title Left one left two left three left four left five left six"
    assert _table_body(content) == (f"{text}\n\nSize Amount\n1 $306\n2 $562\n\nRight one right two")


def test_a_late_table_stands_between_the_label_beside_it_and_the_next_one() -> None:
    # Oklahoma's Appendix C-3: "2. Standard deduction" has a table for its amount,
    # and the file draws that table after everything else.
    content = _pdf(
        (72, 72, "1. Earned income:"),
        (300, 72, "20%"),
        (72, 112, "2. Standard deduction:", "(each household)"),
        (72, 180, "3. Shelter limit:"),
        (300, 180, "$769"),
        _Table((220, 290, 360), 100, SIZES),
    )

    assert _table_body(content) == (
        "1. Earned income: 20% 2. Standard deduction: (each household)\n\n"
        "Size Amount\n1 $306\n2 $562\n\n3. Shelter limit: $769"
    )


def test_sort_blocks_places_a_late_table_that_nothing_else_places() -> None:
    # The labels on the left could be a column of text, so the table stays where the
    # file draws it. The page's order from top to bottom puts it in its place.
    content = _pdf(
        (72, 112, "2. Standard deduction:"),
        (72, 180, "3. Homeless shelter: none"),
        _Table((220, 290, 360), 100, SIZES),
    )
    table = "Size Amount\n1 $306\n2 $562"

    assert _table_body(content).endswith(f"3. Homeless shelter: none\n\n{table}")
    for key in ("sort_blocks", "sort_text"):
        assert _table_body(content, **{key: [1]}) == (
            f"2. Standard deduction:\n\n{table}\n\n3. Homeless shelter: none"
        )


def test_a_late_table_stands_between_the_headings_above_and_below_it() -> None:
    # Nothing shares the table's columns and nothing stands beside it.
    content = _pdf((72, 72, "Limits"), (72, 200, "Assets"), _Table((220, 290, 360), 100, SIZES))

    assert _table_body(content) == "Limits\n\nSize Amount\n1 $306\n2 $562\n\nAssets"


def test_a_heading_that_touches_the_table_stands_above_it() -> None:
    # The boxes of the heading and the table overlap by a point, as Maryland's do.
    content = _pdf(
        _Table((72, 160, 260), 100, SIZES),
        (72, 98, "A heading that reaches over the right side of the table"),
        (72, 180, "Below"),
    )

    assert _table_body(content) == (
        "A heading that reaches over the right side of the table\n\n"
        "Size Amount\n1 $306\n2 $562\n\nBelow"
    )


def test_blank_lines_do_not_place_a_table() -> None:
    # The file draws two blank lines at the foot of the page before the heading.
    content = _pdf(
        (72, 60, "Standards"),
        (72, 700, " ", " "),
        (72, 80, "Income limits"),
        _Table((72, 160, 260), 100, SIZES),
    )

    assert _table_body(content) == "Standards\n\nIncome limits\n\nSize Amount\n1 $306\n2 $562"


def test_a_footer_drawn_first_does_not_pull_the_table_up() -> None:
    content = _pdf(
        (72, 700, "Change 04-2026"),
        (72, 72, "390 Resources"),
        _Table((72, 160, 260), 100, SIZES),
    )

    assert _table_body(content) == ("Change 04-2026 390 Resources\n\nSize Amount\n1 $306\n2 $562")


def test_table_rows_with_a_sorting_option() -> None:
    # The text outside the table follows the sorting option; the table stays whole.
    content = _pdf(
        (72, 300, "Below"),
        (200, 72, "right of it"),
        (72, 72, "Above"),
        _Table((72, 160, 260), 100, SIZES),
    )
    table = "Size Amount\n1 $306\n2 $562"

    assert _table_body(content) == f"Below right of it Above\n\n{table}"
    assert _table_body(content, sort_blocks=[1]) == f"right of it Above\n\n{table}\n\nBelow"
    assert _table_body(content, sort_text=[1]) == f"Above right of it\n\n{table}\n\nBelow"
    assert _table_body(content, sort_text=True) == f"Above right of it\n\n{table}\n\nBelow"


def test_words_that_overlap_are_not_joined_by_sort_text() -> None:
    # PyMuPDF's sorted text writes these two as "Aboveit".
    content = _pdf((72, 72, "Above"), (85, 74, "it"), _Table((72, 160, 260), 100, SIZES))

    assert _bodies(content, sort_text=True)[0].startswith("Aboveit")
    assert _table_body(content, sort_text=[1]).startswith("Above it\n\nSize Amount\n")


# 3. The lists of pages -----------------------------------------------------------


def _three_pages() -> bytes:
    """Three pages that every option reads differently from the default."""
    document = fitz.open()
    for number in (1, 2, 3):
        _page(
            document,
            (72, 300, f"Text of page {number}", "below."),
            (320, 300, "A second", "column."),
            _Table((72, 160, 260), 100, SIZES),
        )
    return document.tobytes()


@pytest.mark.parametrize("key", ["sort_text", "sort_blocks", "table_rows"])
def test_a_list_changes_only_the_pages_it_names(key: str) -> None:
    content = _three_pages()
    default = _bodies(content)
    chosen = _bodies(content, **{key: [1, 2, 3]})
    if key != "table_rows":
        assert chosen == _bodies(content, **{key: True})
        assert _bodies(content, **{key: False}) == _bodies(content, **{key: None}) == default

    assert all(one != other for one, other in zip(default, chosen, strict=True))
    assert _bodies(content, **{key: [2]}) == [default[0], chosen[1], default[2]]
    assert _bodies(content, **{key: [3, 1]}) == [chosen[0], default[1], chosen[2]]


def test_the_two_sorting_options_can_name_different_pages() -> None:
    content = _three_pages()

    assert _bodies(content, sort_text=[1], sort_blocks=[3]) == [
        _bodies(content, sort_text=True)[0],
        _bodies(content)[1],
        _bodies(content, sort_blocks=True)[2],
    ]


def test_marked_pages_can_follow_pages_with_tables() -> None:
    content = _three_pages()
    markup = {"start_page": 2}

    assert _bodies(content, sort_text=[1], table_rows=[1], amendment_markup=markup) == [
        _bodies(content, sort_text=True, table_rows=[1])[0],
        *_bodies(content, amendment_markup=markup)[1:],
    ]


@pytest.fixture
def no_page_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("a page was read before the options were checked")

    for name in ("_pdf_page_text", "_pdf_page_layered_text", "_pdf_page_table_text"):
        monkeypatch.setattr(documents_module, name, read)


@pytest.mark.usefixtures("no_page_is_read")
@pytest.mark.parametrize("key", ["sort_text", "sort_blocks", "table_rows"])
@pytest.mark.parametrize(
    "value", [[], [0], [-1], [True], ["2"], [2.0], [2, 2], [[2]], "2", 2, {2: 3}]
)
def test_other_values_are_refused(key: str, value: Any) -> None:
    with pytest.raises(ValueError, match=f"{key} must be .*list of page numbers"):
        _bodies(_three_pages(), **{key: value})


@pytest.mark.usefixtures("no_page_is_read")
@pytest.mark.parametrize(
    ("extraction", "message"),
    [
        ({"sort_text": [3, 4]}, r"sort_text names page 4, but the PDF has 3 pages"),
        ({"sort_blocks": [9]}, r"sort_blocks names page 9, but the PDF has 3 pages"),
        ({"table_rows": [1, 4]}, r"table_rows names page 4, but the PDF has 3 pages"),
        ({"table_rows": True}, "table_rows must be a list of page numbers"),
        ({"sort_text": [2, 3], "sort_blocks": [1, 3]}, "page 3 .*sort_text and sort_blocks"),
        ({"sort_text": [2], "sort_blocks": True}, "page 2 .*sort_text and sort_blocks"),
        ({"sort_text": True, "sort_blocks": [2]}, "page 2 .*sort_text and sort_blocks"),
        (
            {"sort_text": True, "sort_blocks": [1], "table_rows": [1]},
            "page 1 .*sort_text and sort_blocks",
        ),
        ({"table_rows": None}, "table_rows must be a list of page numbers .*, not None"),
        (
            {"table_rows": [2], "amendment_markup": {"start_page": 2}},
            "page 2 .*amendment_markup and table_rows",
        ),
        (
            {"sort_text": [3], "amendment_markup": {"start_page": 2}},
            "page 3 .*amendment_markup and sort_text",
        ),
        ({"table_rows": [2], "ocr": True}, r"with table_rows \(pages 2\) do not support ocr"),
        (
            {"sort_blocks": True, "table_rows": [1, 3], "text_replacements": {"a": "b"}},
            r"with sort_blocks and table_rows \(pages 1, 3\) do not support text_replacements",
        ),
        ({"sort_text": [2], "segmentation": "single_block"}, "support only the default per-page"),
        ({"table_rows": [2], "segmentation": "single_block"}, "support only the default per-page"),
    ],
)
def test_lists_that_do_not_fit_are_refused(extraction: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _bodies(_three_pages(), **extraction)


# 4. Pages that cannot be read ----------------------------------------------------


def test_a_named_page_without_a_table_is_refused() -> None:
    document = fitz.open()
    _page(document, _Table((72, 160, 260), 100, SIZES))
    _page(document, (72, 72, "No table here."))
    empty = _page(document, (72, 72, "An empty grid is no table."))
    _Table((72, 160, 260), 100, [("", ""), ("", "")]).rules(empty)

    for number in (2, 3):
        with pytest.raises(ValueError, match=f"page {number}: table_rows .*no table"):
            _bodies(document.tobytes(), table_rows=[1, number])


def test_a_failed_table_search_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # PyMuPDF prints the exception and returns None.
    monkeypatch.setattr(fitz.Page, "find_tables", lambda _page, **_options: None)

    with pytest.raises(ValueError, match="page 1: PyMuPDF's table finder failed"):
        _bodies(_three_pages(), table_rows=[1])


def test_a_turned_page_is_refused() -> None:
    document = fitz.open()
    _page(document, _Table((72, 160, 260), 100, SIZES)).set_rotation(90)

    with pytest.raises(ValueError, match="page 1: table_rows .*turned"):
        _bodies(document.tobytes(), table_rows=[1])


def _turned_text(rotate: int) -> bytes:
    """An upright page with a table whose heading, or every cell, is written upwards."""
    document = fitz.open()
    table = _Table((72, 100, 128, 228), 100, [("", "", "\n" * 4), ("1", "$306", "Yes")])
    page = document.new_page()
    table.rules(page)
    table.row(page, 1)
    for index, words in enumerate(("Household size", "Amount")):
        page.insert_text((90 + index * 28, 174), words, fontsize=10, rotate=90)
    for index, words in enumerate(("Up", "to", "$25")):
        page.insert_text((140 + index * 20, 174), words, fontsize=10, rotate=rotate)
    return document.tobytes()


def test_a_table_with_turned_text_is_refused_but_not_one_with_turned_headings() -> None:
    assert _table_body(_turned_text(0)) == "Household size Amount Up to $25\n1 $306 Yes"
    with pytest.raises(ValueError, match="page 1: table_rows .*turned table"):
        _bodies(_turned_text(90), table_rows=[1])


@pytest.mark.parametrize("key", ["sort_text", "sort_blocks", "table_rows"])
def test_a_list_of_pages_is_refused_on_other_formats(key: str) -> None:
    def read(extraction: dict[str, Any]) -> list[str]:
        blocks = documents_module._extract_blocks(
            b"<html><body><p>Size 1 $306</p></body></html>",
            "html",
            source_url="https://example.gov/limits",
            title=None,
            extraction=extraction,
        )
        return [block.body for block in blocks]

    with pytest.raises(ValueError, match=f"{key}: a list of pages supports only PDF, not html"):
        read({key: [1]})
    assert read({"sort_text": True}) == read({})


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda blocks: blocks[:-1], r"loses \[.*'\$562'.*\]"),
        (lambda blocks: [*blocks, blocks[0]], r"doubles \['Above'\]"),
    ],
)
def test_a_lost_or_doubled_word_stops_the_page(
    monkeypatch: pytest.MonkeyPatch, change: Any, message: str
) -> None:
    content = _pdf((72, 72, "Above"), _Table((72, 160, 260), 100, SIZES))
    read = documents_module._pdf_page_character_blocks
    monkeypatch.setattr(
        documents_module,
        "_pdf_page_character_blocks",
        lambda *args, **options: change(read(*args, **options)),
    )

    with pytest.raises(ValueError, match=f"page 1: table_rows {message}"):
        _bodies(content, table_rows=[1])


def test_the_table_finder_prints_nothing(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # PyMuPDF advertises another package on standard output, where the ingest
    # commands write their report.
    monkeypatch.setattr(pymupdf, "_recommend_layout", True)

    _bodies(_three_pages(), table_rows=[1])

    assert capsys.readouterr().out == ""


# 5. Without the options ----------------------------------------------------------


@pytest.mark.parametrize("path", sorted(FIXTURES.rglob("*.pdf")), ids=lambda path: path.name)
def test_saved_pdfs_read_as_before(path: Path) -> None:
    content = path.read_bytes()
    with fitz.open(stream=content, filetype="pdf") as document:
        pages = [documents_module._normalize_text(page.get_text()) for page in document]

    assert _bodies(content) == [page for page in pages if page]
    none = {"sort_text": None, "sort_blocks": False}
    assert _bodies(content, **none) == _bodies(content)


def test_blank_lines_outside_a_table_still_part_the_paragraphs() -> None:
    content = _pdf(
        (72, 72, "First paragraph.", " ", "Second paragraph."),
        _Table((72, 160, 260), 130, SIZES),
    )

    assert _bodies(content)[0].startswith("First paragraph.\n\nSecond paragraph. Size")
    assert _table_body(content) == (
        "First paragraph.\n\nSecond paragraph.\n\nSize Amount\n1 $306\n2 $562"
    )
