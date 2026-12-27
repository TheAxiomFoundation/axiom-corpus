"""Tables of named PDF pages, and page lists for the two sorting options (#1206).

``extraction.table_rows`` writes the tables of the pages it names row by row, at
their own place. ``sort_text`` and ``sort_blocks`` take a list of pages as well as
``true``. Every PDF here is made up, except the two saved ones that show that
nothing changes without these options.
"""

from __future__ import annotations

from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from typing import Any

import fitz  # type: ignore[import-untyped]
import pymupdf  # type: ignore[import-untyped]
import pytest

from axiom_corpus.corpus import documents as documents_module
from axiom_corpus.corpus.artifacts import CorpusArtifactStore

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
    """The pages of a PDF. Tests of other refusals need no lines that fit."""
    pages = extraction.get("table_rows")
    if isinstance(pages, list) and all(type(page) is int for page in pages):
        extraction.setdefault("table_row_text", {page: ["Any line"] for page in pages})
    blocks = documents_module._extract_pdf_blocks(content, extraction=extraction)
    return [block.body for block in blocks]


def _written(content: bytes, **extraction: Any) -> dict[int, list[str]]:
    """The lines that the reader itself writes for each page of ``table_rows``.

    A person lists what the printed page shows. The tests of the shapes compare the whole
    text with what the page shows, so there the reader's own lines can stand in the list.
    """
    lines = {}
    with fitz.open(stream=content, filetype="pdf") as document:
        for number in extraction["table_rows"]:
            config = {
                key: number in value if isinstance(value, list) else value
                for key, value in extraction.items()
            }
            text = documents_module._pdf_page_table_text(
                document[number - 1], extraction=config, page_number=number
            )
            lines[number] = [line for line in text.split("\n") if line]
    return lines


def _refused(content: bytes, *read: str, **extraction: Any) -> None:
    """The one page isn't written as a person reads it, so it isn't written at all."""
    with pytest.raises(ValueError, match=r"PDF page 1: line \d+ differs: table_rows writes"):
        _bodies(content, table_rows=[1], table_row_text={1: list(read)}, **extraction)


def _table_body(content: bytes, **extraction: Any) -> str:
    """The one page read with ``table_rows``, holding each word of the page once.

    The bars that keep the place of an empty cell are no words of the page.
    """
    (default,) = _bodies(content)
    extraction["table_rows"] = [1]
    (body,) = _bodies(content, **extraction, table_row_text=_written(content, **extraction))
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
            [("Each other\nmember", "\n$616", "Paid monthly")],
            "Each other member $616 Paid monthly",
            id="one amount and one line of words",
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
            [("Ann is 70 and\nlives alone.", "She pays a rent of\n$150 for a room.")],
            "Ann is 70 and lives alone. She pays a rent of $150 for a room.",
            id="running text with one sum beside other text",
        ),
        pytest.param(
            [
                (
                    "TFA\nPayment\nStandard",
                    "Adults Ages\n19 to 64\n138%\nFPL",
                    "TFA\nNeed\n(S.O.N.)\n(M.N.)",
                )
            ],
            "TFA Payment Standard Adults Ages 19 to 64 138% FPL TFA Need (S.O.N.) (M.N.)",
            id="wrapped headings with percentages and abbreviations",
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


@pytest.mark.parametrize(("further", "clear"), [(2.875, False), (3.0, True), (3.125, True)])
def test_a_label_three_points_further_away_is_clearly_not_the_nearest(
    further: float, clear: bool
) -> None:
    # The amount stands four points from its label, half the height of its text.
    amount = documents_module._PdfWords("$930", (0.0, 96.0, 20.0, 104.0), 100.0)

    found = documents_module._pdf_beside_labels([amount], [96.0, 104.0 + further])

    assert found == ([amount._replace(baseline=96.0)] if clear else None)


@pytest.mark.parametrize(
    "amount", ["30 days", "$50 a month", "Over $35", "20% of pay", "$.50 a day", "($50 a month)"]
)
def test_one_amount_with_a_word_stands_beside_its_label(amount: str) -> None:
    xs = (72, 190, 300, 410)
    labels = "Heating\nTelephone"
    first = _pdf(_Table(xs, 100, [(labels, amount, "\n$6")]))
    second = _pdf(_Table(xs, 100, [(labels, "$6", f"\n{amount}")]))
    both = _pdf(_Table(xs, 100, [(labels, amount, f"\n{amount}")]))

    assert _table_body(first) == f"Heating {amount}\nTelephone |  | $6"
    assert _table_body(second) == f"Heating $6\nTelephone |  | {amount}"
    assert _table_body(both) == f"Heating {amount}\nTelephone |  | {amount}"

    between = _lower(labels, (0, "$6"), (7, amount))
    _refused(between, "Heating $6", f"Telephone |  | {amount}")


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


def test_a_list_in_a_cell_over_two_rows_is_refused() -> None:
    # The two labels have rows of their own, and the amounts share one cell.
    rows = [("Utility", "Gross", "Net"), ("Heating", "$930\n$50", "$5"), ("Telephone", "", "$6")]

    _refused(_merged(rows, tall=(1, 1)), "Utility Gross Net", "Heating $930 $5", "Telephone $50 $6")

    rows[1] = ("Heating", "Paid\neach month", "$5")
    assert _table_body(_merged(rows, tall=(1, 1))) == (
        "Utility Gross Net\nHeating Paid each month $5\nTelephone |  | $6"
    )


def test_a_cell_over_two_columns_is_one_cell() -> None:
    rows = [("Size", "Monthly limits", ""), ("1", "$1,729", "$1,330")]

    assert _table_body(_merged(rows, wide=(0, 1))) == "Size Monthly limits\n1 $1,729 $1,330"


def test_a_bar_that_the_page_prints_is_a_word_like_any_other() -> None:
    content = _pdf((72, 72, "SNAP | TANF"), _Table((72, 160, 260, 360), 100, [("2", "", "$9")]))
    lines = {1: ["SNAP | TANF", "2 |  | $9"]}
    (body,) = _bodies(content, table_rows=[1], table_row_text=lines)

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
            "Heating\nTelephone",
            [(-2.5, "$930\n$50"), (2.5, "$5\n$6")],
            "Heating $930 $5\nTelephone $50 $6",
            id="one column a little higher and one a little lower",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(4, "$930"), (4, "$5\n$6")],
            "Heating $930 $5\nTelephone |  | $6",
            id="a missing amount in the first column",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(4, "$930"), (4, "\n$6")],
            "Heating $930\nTelephone |  | $6",
            id="one amount in each column, on different lines",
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
            [(1, "Paid each\nmonth only"), (0, "$930\n$50")],
            "Heating Paid each $930\nTelephone month only $50",
            id="two cells with labels on nearly one line",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(1, "$930\n$50"), (6, "Paid each\nmonth only")],
            "Heating $930\n|  | Paid each\nTelephone $50\n|  | month only",
            id="the nearer of two cells",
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


@pytest.mark.parametrize(
    ("labels", "columns", "leading"),
    [
        pytest.param("Heating\nTelephone", [(6, "$930\n$50")], 14, id="nearly in the middle"),
        pytest.param("Heating\nTelephone", [(7, "$930\n$50")], 14, id="in the middle"),
        pytest.param("Heating\nTelephone", [(9, "$930\n$50")], 14, id="nearer to the next label"),
        pytest.param("Heating\n\nTelephone", [(8, "$930\n$50")], 28, id="far from the nearest"),
        pytest.param("Heating\n\nTelephone", [(-6, "$930\n$50")], 12, id="two beside one label"),
        pytest.param("Heating\nTelephone\n", [(4, "$930\n$50\n$36")], 14, id="one too many"),
        pytest.param("Heating\nTelephone\n", [(0, "$930\n$50\n$36")], 13, id="one below the last"),
        pytest.param(
            "Heating\nTelephone",
            [(4, "$930\n$50"), (8, "Paid each\nmonth only")],
            14,
            id="between the lines of two cells",
        ),
        pytest.param(
            "Heating\nTelephone",
            [(0, "$930\n$50"), (7, "$5")],
            14,
            id="a single amount in the middle",
        ),
    ],
)
def test_amounts_between_the_lines_of_their_labels_are_refused(
    labels: str, columns: list[tuple[float, str]], leading: float
) -> None:
    # Each amount beside its label, in the order in which they stand.
    pairs = zip(
        labels.split(), *(amounts.split("\n") for _points, amounts in columns), strict=False
    )
    _refused(_lower(labels, *columns, leading=leading), *(" ".join(pair) for pair in pairs))


def test_an_amount_as_near_to_a_label_with_an_amount_is_refused() -> None:
    # The second amount stands ten points from both labels, and "Heating" has one already.
    document = fitz.open()
    page = _page(document, _Table((72, 190, 260), 100, [("\n\n", "")]))
    for x, y, words, size in (
        (77, 119, "Heating", 10),
        (77, 139, "Telephone", 10),
        (195, 116, "$930", 15),
        (195, 129, "$50", 15),
    ):
        page.insert_text((x, y), words, fontname="helv", fontsize=size)

    _refused(document.tobytes(), "Heating $930", "Telephone $50")


@pytest.mark.parametrize(
    "amounts",
    [
        pytest.param("$930 per month\nup to $50", id="a line starts with a small letter"),
        pytest.param("$930\nActual costs", id="a sum and a word"),
        pytest.param("Yes\nNot counted\nCounted\nNo", id="half of the lines are marks"),
    ],
)
def test_lines_that_may_be_amounts_or_running_text_are_refused(amounts: str) -> None:
    labels = "Heating\nTelephone" + "\nWater\nOther" * (amounts.count("\n") // 3)
    pairs = zip(labels.split("\n"), amounts.split("\n"), strict=True)
    _refused(_pdf(_Table((72, 190, 330), 100, [(labels, amounts)])), *map(" ".join, pairs))

    one_label = _pdf(_Table((72, 190, 330), 100, [("Heating", amounts)]))
    assert _table_body(one_label) == f"Heating {' '.join(amounts.split())}"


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
            [((70, 130, 190), [("Credits of", ""), ("", "..."), ("", "(MM)")])],
            "Credits of ... (MM) Vehicle: excluded",
            id="an abbreviation or a sign alone in its row is no amount",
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
    _refused(content, "STANDARDS ASSETS", "Size Amount", "1 $306", "2 $562", "| Vehicle: excluded")

    # A clear table in the other cell doesn't help.
    document = fitz.open("pdf", _shaded_in_frame(101, ((331, 440, 559), SIZES)))
    clear = _Table((70, 130, 190), 110, SIZES)
    clear.shading(document[0])
    for index in range(3):
        clear.row(document[0], index)
    _refused(
        document.tobytes(),
        "STANDARDS ASSETS",
        "Size Amount",
        "1 $306",
        "2 $562",
        "Size Amount",
        "1 $306",
        "2 $562",
        "| Vehicle: excluded",
    )

    one_line = _shaded_in_frame(101, ((61, 140, 329), SIZES[:1]))
    assert _table_body(one_line) == "STANDARDS ASSETS\nSize Amount Vehicle: excluded"


@pytest.mark.parametrize(
    "rows",
    [
        [("Size", "Limit"), ("1", ""), ("", "$562")],
        [("Heating", ""), ("", "$930 a month")],
        [("Heating", ""), ("", "Yes")],
        [("Heating", ""), ("", "30 days")],
        [("Heating", ""), ("", "Over $35")],
        [("Heating", ""), ("", "20% of pay")],
        [("Heating", ""), ("", "($50)")],
        [("Heating costs", ""), ("", "30 days")],
        [("", "Heating"), ("$930 a month", "")],
    ],
)
def test_a_shaded_row_with_an_amount_alone_is_refused(rows: list[tuple[str, ...]]) -> None:
    # The page prints no limit beside size 1, and joined the row would read "1 $562".
    read = [first if not second else f"{first} {second}".strip() for first, second in rows]
    read = [f"| {line}" if not row[0] else line for row, line in zip(rows, read, strict=True)]
    _refused(
        _shaded_in_frame(104, ((70, 130, 190), rows)),
        "STANDARDS ASSETS",
        *read,
        "| Vehicle: excluded",
    )


def _shaded_lines(*lines: str) -> bytes:
    """Lines of text in a ruled cell, each in a shaded box of its own.

    An empty box beside the first two puts them in another column than the last two.
    """
    frame = [("STANDARDS", "ASSETS"), ("\n" * 6, "Vehicle: excluded")]
    document = fitz.open()
    page = _page(document, _Table((60, 330, 560), 80, frame))
    for index, line in enumerate(lines):
        for left, right in ((70, 100), (100, 250)) if index < 2 else ((70, 250),):
            box = fitz.Rect(left, 104 + index * LEADING, right, 118 + index * LEADING)
            page.draw_rect(box, color=None, fill=(0.9, 0.9, 0.9))
        _text(page, 102, 115 + index * LEADING, line)
    return document.tobytes()


def test_a_shaded_line_of_running_text_with_an_amount_is_text() -> None:
    first = "Exclude money if it", "does not"
    for third in ("exceed $30 in a quarter", "exceed 10% of all pay", "reach $5"):
        text = " ".join([*first, third, "for one home."])
        assert _table_body(_shaded_lines(*first, third, "for one home.")) == (
            f"STANDARDS ASSETS\n{text} Vehicle: excluded"
        )


@pytest.mark.parametrize("doubtful_first", [True, False])
def test_a_clear_grid_does_not_excuse_a_doubtful_one_in_a_cell(doubtful_first: bool) -> None:
    grids = [
        [("Heating", ""), ("", "$930")],
        [("Example", ""), ("22", "Ann applies."), ("", "She waits.")],
    ]
    columns = ((70, 130, 190), (200, 260, 320))
    places = zip(columns, grids if doubtful_first else reversed(grids), strict=True)

    read = ["Heating", "| $930"], ["Example", "22 Ann applies.", "| She waits."]
    left, right = read if doubtful_first else reversed(read)
    _refused(
        _shaded_in_frame(104, *places), "STANDARDS ASSETS", *left, *right, "| Vehicle: excluded"
    )


@pytest.mark.parametrize("side", ["left", "top", "right", "bottom"])
def test_a_shaded_table_that_leaves_its_ruled_cell_is_refused(side: str) -> None:
    # The cell reaches from 100 to 300 and from 100 to 218.
    left, top = {"left": 95, "right": 185}.get(side, 140), {"top": 95, "bottom": 163}.get(side, 130)
    document = fitz.open()
    page = document.new_page()
    shaded = _Table((left, left + 60, left + 120), top, SIZES)
    shaded.shading(page)
    _Table((100, 300, 400), 100, [("\n" * 7, "Vehicle")]).draw(page)
    for index in range(3):
        shaded.row(page, index)
    _refused(document.tobytes(), "Size Amount", "1 $306", "2 $562", "| Vehicle")


def test_words_beside_a_shaded_table_in_a_ruled_cell_are_refused() -> None:
    document = fitz.open("pdf", _shaded_in_frame(124, ((70, 130, 190), SIZES)))
    _text(document[0], 70, 114, "Limits")
    _text(document[0], 200, 156, " ")
    assert _table_body(document.tobytes()) == (
        "STANDARDS ASSETS\nLimits Vehicle: excluded\nSize Amount\n1 $306\n2 $562"
    )

    # The last column has no shading, so the finder leaves it out.
    _text(document[0], 200, 156, "a month")
    _refused(
        document.tobytes(),
        "STANDARDS ASSETS",
        "Limits",
        "Size Amount",
        "1 $306",
        "2 $562 a month",
        "| Vehicle: excluded",
    )


@pytest.mark.parametrize(
    ("ruled", "rows"),
    [
        pytest.param([0], SIZES, id="the first row"),
        pytest.param([1], SIZES, id="the second row"),
        pytest.param([0, 1], SIZES, id="all but the last row"),
        pytest.param([0, 1], [*SIZES[:2], ("", "$562")], id="all but an amount alone"),
    ],
)
def test_a_shaded_table_with_only_some_rows_ruled_is_refused(
    ruled: list[int], rows: list[tuple[str, ...]]
) -> None:
    # The rules around some rows are a table for the finder, and the other rows are none.
    document = fitz.open()
    shaded = _Table((72, 160, 260), 100, rows)
    page = document.new_page()
    shaded.shading(page)
    _Table((72, 160, 260), shaded.ys[ruled[0]], [rows[index] for index in ruled]).rules(page)
    for index in range(3):
        for x, words in reversed(list(zip(shaded.xs, rows[index], strict=False))):
            _text(page, x + 5, shaded.ys[index] + 12, words)

    _refused(document.tobytes(), *(" ".join(row) if row[0] else f"| {row[1]}" for row in rows))


@pytest.mark.parametrize("doubtful_first", [True, False])
@pytest.mark.parametrize("last", [("2", "$562"), ("", "$562")], ids=["a row", "an amount alone"])
def test_a_clear_grid_does_not_excuse_a_doubtful_one_outside_a_table(
    last: tuple[str, str], doubtful_first: bool
) -> None:
    # Of one table the last shaded row has no rules. Above the other a shaded title stands.
    document = fitz.open()
    page = document.new_page()
    top, title = (100, 300) if doubtful_first else (300, 100)
    partly = _Table((72, 160, 260), top, [*SIZES[:2], last])
    partly.shading(page)
    _Table((72, 160, 260), top, SIZES[:2]).rules(page)
    for index in range(3):
        partly.row(page, index)
    page.draw_rect(fitz.Rect(72, title, 260, title + 20), color=None, fill=(0.9, 0.9, 0.9))
    _text(page, 77, title + 14, "Monthly limits")
    _Table((72, 160, 260), title + 20, SIZES).draw(page)

    first = ["Size Amount", "1 $306", " ".join(last) if last[0] else f"| {last[1]}"]
    second = ["Monthly limits", "Size Amount", "1 $306", "2 $562"]
    read = [*first, *second] if doubtful_first else [*second, *first]
    _refused(document.tobytes(), *read)


def test_a_shaded_title_above_a_ruled_table_is_text() -> None:
    document = fitz.open()
    page = document.new_page()
    page.draw_rect(fitz.Rect(72, 80, 260, 100), color=None, fill=(0.9, 0.9, 0.9))
    _text(page, 77, 94, "Monthly limits")
    _Table((72, 160, 260), 100, SIZES).draw(page)

    assert _table_body(document.tobytes()) == "Monthly limits\n\nSize Amount\n1 $306\n2 $562"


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


BORDER = _Table((50, 300, 560), 50, [("", ""), ("\n" * 20, "")])


@pytest.mark.parametrize("foot", [None, "338"], ids=["one cell", "one cell in each of two rows"])
def test_a_page_border_around_text_is_no_table(foot: str | None) -> None:
    # The finder takes the ornaments of South Carolina's border for the cells of a grid.
    parts = [BORDER, (310, 100, "PROCESSING STANDARDS", "Call the client within 6 days.")]
    content = _pdf(*parts, *([(60, 64, foot)] if foot else []))
    text = ["PROCESSING STANDARDS", "Call the client within 6 days."]
    if foot:
        _refused(content, foot, *text)
    else:
        assert _table_body(content).split("\n") == [" ".join(text)]

    # A table inside the border is read, and the words around it get no bars.
    content = _pdf(BORDER, (310, 100, "Limits"), _Table((320, 380, 440), 130, SIZES))
    assert _table_body(content) == "Limits\nSize Amount\n1 $306\n2 $562"


def test_text_with_an_empty_box_beside_it_has_no_bar() -> None:
    # The title of New Mexico's card stands in such a box, above the tables.
    title = _Table((50, 80, 400), 50, [("", "CASH ASSISTANCE\nOctober 1, 2026")])
    table = _Table((72, 160, 260), 120, SIZES)

    assert _table_body(_pdf(title, table)) == (
        "CASH ASSISTANCE October 1, 2026\n\nSize Amount\n1 $306\n2 $562"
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


def test_sort_blocks_places_a_table_that_a_long_footer_pulls_up() -> None:
    # The footer has more lines than the text above the table, and the file draws it first.
    content = _pdf(
        (72, 700, "21", "Section 390", "Change 04-2026"),
        (72, 72, "3. Use the chart below."),
        _Table((72, 160, 260), 100, SIZES),
        (72, 200, "EXAMPLE: Ann has $740."),
    )

    assert _table_body(content, sort_blocks=[1]) == (
        "3. Use the chart below.\n\nSize Amount\n1 $306\n2 $562\n\n"
        "EXAMPLE: Ann has $740. 21 Section 390 Change 04-2026"
    )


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
    listed = {
        # The file draws the text first, so its page number moves below the table.
        number: [
            "Size Amount",
            "1 $306",
            "2 $562",
            f"Text of page {number} below. A second column.",
        ]
        for number in (1, 2, 3)
    }

    def read(*pages: int) -> list[str]:
        if key != "table_rows":
            return _bodies(content, **{key: list(pages)})
        lines = {page: listed[page] for page in pages}
        return _bodies(content, table_rows=list(pages), table_row_text=lines)

    chosen = read(1, 2, 3)
    if key != "table_rows":
        assert chosen == _bodies(content, **{key: True})
        assert _bodies(content, **{key: False}) == default

    assert all(one != other for one, other in zip(default, chosen, strict=True))
    assert read(2) == [default[0], chosen[1], default[2]]
    assert read(3, 1) == [chosen[0], default[1], chosen[2]]


def test_the_two_sorting_options_can_name_different_pages() -> None:
    content = _three_pages()

    assert _bodies(content, sort_text=[1], sort_blocks=[3]) == [
        _bodies(content, sort_text=True)[0],
        _bodies(content)[1],
        _bodies(content, sort_blocks=True)[2],
    ]


def test_marked_pages_can_follow_pages_with_tables() -> None:
    document = fitz.open("pdf", _three_pages())
    # A stroke through "below." and a rule under "column." on every page.
    for page in document:
        for word, height in (("below.", 0.62), ("column.", 0.9)):
            (box,) = page.search_for(word)
            y = box.y0 + height * box.height
            page.draw_line((box.x0, y), (box.x1, y), width=0.6)
    options = {
        "sort_text": [1],
        "table_rows": [1],
        "table_row_text": {
            1: ["Size Amount", "1 $306", "2 $562", "Text of page 1 A second below. column."]
        },
        "amendment_markup": {"start_page": 2},
    }
    first, second, third = documents_module._extract_pdf_blocks(
        document.tobytes(), extraction=options
    )

    assert first.body == ("Size Amount\n1 $306\n2 $562\n\nText of page 1 A second below. column.")
    assert "amendment_markup" not in first.metadata
    for number, page in ((2, second), (3, third)):
        assert f"Text of page {number} [-below.-] A second {{+column.+}}" in page.body
        assert page.metadata["amendment_markup"]["deleted"] == "[-text-]"

    options["amendment_markup"] = {"start_page": 3}
    _first, plain, marked = _bodies(document.tobytes(), **options)
    assert "below. A second column." in plain
    assert marked == third.body


@pytest.fixture
def no_page_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    def read(*_args: Any, **_kwargs: Any) -> str:
        raise AssertionError("a page was read before the options were checked")

    # Both are on main too, and table_rows reads the page with the first one.
    for name in ("_pdf_page_text", "_pdf_page_layered_text"):
        monkeypatch.setattr(documents_module, name, read)


@pytest.mark.parametrize("key", ["sort_text", "sort_blocks"])
def test_null_sort_option_is_unset(key: str) -> None:
    content = _three_pages()
    assert _bodies(content, **{key: None}) == _bodies(content)


@pytest.mark.usefixtures("no_page_is_read")
def test_null_table_rows_is_refused() -> None:
    with pytest.raises(ValueError, match="table_rows must be .*list of page numbers"):
        _bodies(_three_pages(), table_rows=None)


@pytest.mark.usefixtures("no_page_is_read")
@pytest.mark.parametrize("key", ["sort_text", "sort_blocks", "table_rows"])
@pytest.mark.parametrize(
    "value", [[], [0], [-1], [True], ["2"], [2.0], [2, 2], [[2]], "2", 2, 0, "", {2: 3}]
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
        (
            {"table_rows": [2], "force_ocr": True},
            r"with table_rows \(pages 2\) do not support force_ocr",
        ),
        ({"table_rows": [2], "ocr": True}, r"with table_rows \(pages 2\) do not support ocr"),
        (
            {"sort_blocks": True, "table_rows": [1, 3], "text_replacements": {"a": "b"}},
            r"with sort_blocks and table_rows \(pages 1, 3\) do not support text_replacements",
        ),
        ({"table_rows": [1], "ruled_table_rows": [1]}, "ruled_table_rows supports only PDF"),
        (
            {"table_rows": [1], "ruled_table_rows": [1], "segmentation": "labeled_sections"},
            "support only the default per-page",
        ),
        ({"sort_text": [2], "segmentation": "single_block"}, "support only the default per-page"),
        ({"table_rows": [2], "segmentation": "single_block"}, "support only the default per-page"),
    ],
)
def test_lists_that_do_not_fit_are_refused(extraction: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _bodies(_three_pages(), **extraction)


# 4. Pages that cannot be read ----------------------------------------------------


def test_a_failed_table_search_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    # PyMuPDF prints the exception and returns None.
    monkeypatch.setattr(fitz.Page, "find_tables", lambda _page, **_options: None)

    with pytest.raises(ValueError, match="page 1: PyMuPDF's table finder failed"):
        _bodies(_three_pages(), table_rows=[1])


def test_a_turned_page_with_its_rows_in_one_line_is_refused() -> None:
    document = fitz.open()
    _page(document, _Table((72, 160, 260), 100, SIZES)).set_rotation(90)

    _refused(document.tobytes(), *(" ".join(row) for row in SIZES))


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


@pytest.mark.parametrize("rotate", [0, 90])
def test_turned_words_in_a_table_are_read_too(rotate: int) -> None:
    assert _table_body(_turned_text(rotate)) == "Household size Amount Up to $25\n1 $306 Yes"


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

    _written(_three_pages(), table_rows=[1])

    assert capsys.readouterr().out == ""


# 5. Without the options ----------------------------------------------------------


@pytest.mark.parametrize("path", sorted(FIXTURES.rglob("*.pdf")), ids=lambda path: path.name)
def test_saved_pdfs_read_as_before(path: Path) -> None:
    content = path.read_bytes()
    with fitz.open(stream=content, filetype="pdf") as document:
        pages = [documents_module._normalize_text(page.get_text()) for page in document]

    assert _bodies(content) == [page for page in pages if page]
    assert _bodies(content, sort_text=False, sort_blocks=False) == _bodies(content)


def test_blank_lines_outside_a_table_still_part_the_paragraphs() -> None:
    content = _pdf(
        (72, 72, "First paragraph.", " ", "Second paragraph."),
        _Table((72, 160, 260), 130, SIZES),
    )

    assert _bodies(content)[0].startswith("First paragraph.\n\nSecond paragraph. Size")
    assert _table_body(content) == (
        "First paragraph.\n\nSecond paragraph.\n\nSize Amount\n1 $306\n2 $562"
    )


# 6. The lines that a person read on the page --------------------------------------


def _merged_label_cell() -> bytes:
    """Two amounts in rows of their own, beside one cell with both labels."""
    document = fitz.open()
    page = document.new_page()
    table = _Table(
        (72, 190, 300), 100, [("Utility", "Allowance"), ("Heating", "$930"), ("Telephone", "$50")]
    )
    table.rules(page, tall=(1, 0))
    for index in range(3):
        table.row(page, index)
    return document.tobytes()


def _drawn_line_by_line(xs: tuple[float, ...], *lines: tuple[str, ...], head: Any = None) -> bytes:
    """A table row whose cells the file draws printed line by printed line."""
    document = fitz.open()
    page = document.new_page()
    cells = tuple("\n".join(cell) for cell in zip(*lines, strict=True))
    table = _Table(xs, 100, [head, cells] if head else [cells])
    table.rules(page)
    if head:
        table.row(page, 0)
    for index, line in enumerate(lines):
        for x, words in zip(xs, line, strict=False):
            _text(page, x + 5, table.ys[-2] + 12 + index * LEADING, words)
    return document.tobytes()


def _pairs_of_grids(pairs: int) -> bytes:
    """Income charts, one below the other, each two grids beside each other."""
    parts: list[Any] = []
    for pair in range(pairs):
        top = 100 + 100 * pair
        for x, kind, amount in ((72, "Gross", "$2,345"), (320, "Net", "$1,804")):
            size, limit = ("Size", "Monthly"), (str(pair + 2), amount)
            parts.append((x, top - 12, f"{kind} income limits"))
            parts.append(_Table((x, x + 80, x + 180), top, [size, limit]))
    return _pdf(*parts)


def _pairs_as_read(pairs: int) -> list[str]:
    rows: list[str] = []
    for size in range(2, pairs + 2):
        rows += ["Gross income limits", "Size Monthly", f"{size} $2,345"]
        rows += ["Net income limits", "Size Monthly", f"{size} $1,804"]
    return rows


@pytest.mark.parametrize("pairs", [1, 2])
def test_headings_of_tables_beside_each_other_that_run_together_are_refused(pairs: int) -> None:
    content, read = _pairs_of_grids(pairs), _pairs_as_read(pairs)
    assert _bodies(content) == [" ".join(read)]

    _refused(content, *read)
    _refused(content, *(line for line in read if "income limits" not in line))


@pytest.mark.parametrize("sort_blocks", [False, True])
def test_a_table_inside_a_sentence_beside_it_is_refused(sort_blocks: bool) -> None:
    table = _Table((72, 160, 260), 100, [("Expense", "Limit"), ("Shelter", "$769")])
    content = _pdf((320, 96, "Allow $50", "per week for child care."), table)
    sentence, rows = "Allow $50 per week for child care.", ["Expense Limit", "Shelter $769"]

    for read in (rows, [sentence, *rows], [*rows, sentence]):
        _refused(content, *read, sort_blocks=sort_blocks)


@pytest.mark.parametrize(
    ("content", "read"),
    [
        pytest.param(
            _merged_label_cell(),
            ["Utility Allowance", "Heating $930", "Telephone $50"],
            id="a cell with the labels of two rows",
        ),
        pytest.param(
            _drawn_line_by_line(
                (72, 240, 420),
                ("Do not count the first", "Count $1 for every"),
                ("$50 in child support.", "$2 in earned income."),
                head=("Child support", "Wages"),
            ),
            [
                "Child support Wages",
                "Do not count the first $50 in child support. "
                "Count $1 for every $2 in earned income.",
            ],
            id="instructions in two columns",
        ),
        pytest.param(
            _drawn_line_by_line(
                (72, 190, 300), ("Medical", "Over $35"), ("Child care", "Actual cost")
            ),
            ["Medical Over $35", "Child care Actual cost"],
            id="pairs with one amount",
        ),
        pytest.param(
            _drawn_line_by_line(
                (72, 190, 300), ("Principal residence", "Excluded"), ("Second home", "Counted")
            ),
            ["Principal residence Excluded", "Second home Counted"],
            id="pairs of words",
        ),
    ],
)
def test_a_page_that_the_reader_writes_wrongly_is_refused(content: bytes, read: list[str]) -> None:
    _refused(content, *read)


def _listed_page() -> bytes:
    """Two tables with the same column heads, and a note that the file draws first."""
    size = ("Size", "Gross", "Net")
    return _pdf(
        (72, 400, "* From October 1.", " ", "Page 7"),
        (72, 72, "Limits for 2027"),
        _Table((72, 160, 260, 360), 100, [size, ("1", "$1,729*", "$1,330"), ("2", "", "20%")]),
        (72, 188, "Alaska"),
        _Table((72, 160, 260, 360), 200, [size, ("1", "$2,162", "$1,663")]),
    )


LISTED = [
    "Limits for 2027",
    "Size Gross Net",
    "1 $1,729* $1,330",
    "2 |  | 20%",
    "Alaska",
    "Size Gross Net",
    "1 $2,162 $1,663",
    "* From October 1.",
    "Page 7",
]


def test_a_page_is_written_as_listed() -> None:
    (body,) = _bodies(_listed_page(), sort_blocks=True, table_rows=[1], table_row_text={1: LISTED})

    assert [line for line in body.split("\n") if line] == LISTED


@pytest.mark.parametrize(
    ("listed", "message"),
    [
        *(
            pytest.param(
                LISTED[:n] + LISTED[n + 1 :], f"line {n + 1} differs", id=f"no line {n + 1}"
            )
            for n in range(len(LISTED))
        ),
        pytest.param(
            [*LISTED[:3], "1 $1,729* $1,330", *LISTED[3:]],
            r"line 4 differs: table_rows writes '2 \|  \| 20%', table_row_text lists '1 ",
            id="one line too many",
        ),
        pytest.param(
            [*LISTED, "Page 8"],
            "line 10 differs: table_rows writes nothing more, table_row_text lists 'Page 8'",
            id="one line too many at the end",
        ),
        pytest.param(
            LISTED[:-1],
            "line 9 differs: table_rows writes 'Page 7', table_row_text lists nothing more",
            id="the last line missing",
        ),
        pytest.param(
            [*LISTED[:2], LISTED[3], LISTED[2], *LISTED[4:]],
            "line 3 differs",
            id="two lines swapped",
        ),
        pytest.param(
            [*LISTED[:2], "1 $1,729 $1,330", *LISTED[3:]],
            r"line 3 differs: table_rows writes '1 \$1,729\* \$1,330', table_row_text lists "
            r"'1 \$1,729 \$1,330'",
            id="no footnote mark",
        ),
        pytest.param(
            [*LISTED[:3], "2 20%", *LISTED[4:]], "line 4 differs", id="no place of an empty cell"
        ),
    ],
)
def test_a_page_that_differs_from_its_lines_is_refused(listed: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=f"PDF page 1: {message}"):
        _bodies(_listed_page(), sort_blocks=True, table_rows=[1], table_row_text={1: listed})


def test_the_text_between_two_tables_is_one_line() -> None:
    content = _pdf(
        (72, 40, "Standard deductions"),
        (72, 72, "These amounts apply", "from October 1."),
        _Table((72, 160, 260), 100, SIZES),
        (72, 200, "Net"),
        _Table((72, 160, 260), 210, [("Size", "Amount"), ("", "$7")]),
    )

    assert _table_body(content) == (
        "Standard deductions These amounts apply from October 1.\n\n"
        "Size Amount\n1 $306\n2 $562\n\nNet\n\nSize Amount\n| $7"
    )


@pytest.mark.usefixtures("no_page_is_read")
@pytest.mark.parametrize(
    ("listed", "message"),
    [
        ({1: ["1 $306"]}, "PDF page 2: table_rows names it, but table_row_text has no lines"),
        (
            {1: ["1 $306"], 2: ["1 $306"], 3: ["1 $306"]},
            "table_row_text names page 3, which table_rows does not name",
        ),
        ({"1": ["1 $306"], 2: ["1 $306"]}, "table_row_text names page '1', which"),
        ({True: ["1 $306"], 2: ["1 $306"]}, "table_row_text names page True, which"),
        ({1.0: ["1 $306"], 2: ["1 $306"]}, "table_row_text names page 1.0, which"),
        ({}, "table_row_text must be a mapping .*, not {}"),
        (None, "table_row_text must be a mapping .*, not None"),
        (["1 $306"], "table_row_text must be a mapping"),
        *(
            ({1: lines, 2: ["1 $306"]}, "PDF page 1: table_row_text must list every line")
            for lines in (
                [],
                None,
                "",
                "135",
                {"1 $306": 1},
                [""],
                ["a", " "],
                [306],
                [None],
                [["1"]],
            )
        ),
    ],
)
def test_lines_that_do_not_fit_the_pages_are_refused(listed: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        _bodies(_three_pages(), table_rows=[1, 2], table_row_text=listed)


def test_table_rows_without_lines_is_refused() -> None:
    with pytest.raises(ValueError, match="page 2: table_rows names it, but table_row_text"):
        documents_module._extract_pdf_blocks(_three_pages(), extraction={"table_rows": [2]})


@pytest.mark.parametrize("extraction", [{}, {"segmentation": "single_block"}, {"sort_text": [1]}])
@pytest.mark.parametrize("listed", [{1: ["1 $306"]}, None, {}])
def test_lines_without_table_rows_are_refused(extraction: dict[str, Any], listed: Any) -> None:
    with pytest.raises(ValueError, match="table_row_text (names page 1|must be a mapping)"):
        _bodies(_three_pages(), **extraction, table_row_text=listed)
    with pytest.raises(ValueError, match="table_row_text (names page 1|must be a mapping)"):
        documents_module._extract_blocks(
            b"<html><body><p>Size 1 $306</p></body></html>",
            "html",
            source_url="https://example.gov/limits",
            title=None,
            extraction={"table_row_text": listed},
        )


def _extracted(tmp_path: Path, options: str, content: bytes | None = None) -> dict[str, bytes]:
    """Run a manifest with one PDF, and return the files that the run wrote."""
    content = content or _pdf(_Table((72, 160, 260), 100, SIZES))
    (tmp_path / "limits.pdf").write_bytes(content)
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(
        f"""documents:
  - source_id: limits
    jurisdiction: us
    document_class: guidance
    title: Limits
    source_url: https://example.gov/limits.pdf
    local_path: {tmp_path / "limits.pdf"}
    citation_path: us/guidance/limits
{options}"""
    )
    base = tmp_path / "corpus"
    documents_module.extract_official_documents(
        CorpusArtifactStore(base), manifest_path=manifest, version="2026-12-25"
    )
    return {path.relative_to(base).parts[0]: path.read_bytes() for path in base.rglob("*.*")}


LINES = """    extraction:
      table_rows: [1]
      table_row_text:
        1:
          - "Size Amount"
          - "1 $306"
          - "2 $562"
"""


def _changed_limits() -> bytes:
    rows = [("Size", "Amount"), ("1", "$360"), ("2", "$562")]
    return _pdf(_Table((72, 160, 260), 100, rows))


def test_first_refusal_keeps_the_download(tmp_path: Path) -> None:
    content = _changed_limits()
    with pytest.raises(ValueError, match="page 1: line 2 differs"):
        _extracted(tmp_path, LINES, content)

    (saved,) = (tmp_path / "corpus").rglob("*.*")
    assert saved.name == "limits.pdf"
    assert saved.read_bytes() == content


@pytest.mark.parametrize("second_document", [False, True])
def test_refusal_preserves_accepted_files(tmp_path: Path, second_document: bool) -> None:
    _extracted(tmp_path, LINES)
    base = tmp_path / "corpus"
    accepted = {path: path.read_bytes() for path in base.rglob("*.*")}
    assert len(accepted) == 4

    options = LINES
    message = "page 1: line 2 differs"
    if second_document:
        blank = tmp_path / "blank.pdf"
        blank.write_bytes(_pdf())
        options = (
            LINES.replace("306", "360")
            + f"""  - source_id: blank
    jurisdiction: us
    document_class: guidance
    title: Blank
    source_url: https://example.gov/blank.pdf
    local_path: {blank}
    citation_path: us/guidance/blank
"""
        )
        message = "1 of 2 official documents refused"

    with pytest.raises(ValueError, match=message):
        _extracted(tmp_path, options, _changed_limits())
    assert {path: path.read_bytes() for path in accepted} == accepted


def test_accepted_rerun_replaces_the_source_and_rows(tmp_path: Path) -> None:
    before = _extracted(tmp_path, LINES)
    (coverage,) = (tmp_path / "corpus" / "coverage").rglob("*.json")
    old_coverage = coverage.stat()
    content = _changed_limits()
    after = _extracted(tmp_path, LINES.replace("306", "360"), content)

    assert after["sources"] == content != before["sources"]
    assert sha256(content).hexdigest().encode() in after["inventory"]
    assert rb"Size Amount\n1 $360\n2 $562" in after["provisions"]
    # Coverage counts paths, so its contents stay the same on replacement.
    assert coverage.stat().st_ino != old_coverage.st_ino
    assert after["coverage"] == before["coverage"]


def test_a_manifest_without_table_rows_writes_the_bytes_that_main_wrote(tmp_path: Path) -> None:
    # The SHA-256 of the three files that main wrote for this saved PDF before table_rows.
    (path,) = FIXTURES.rglob("iowa-422.10B.pdf")
    files = _extracted(tmp_path, "", path.read_bytes())

    assert {kind: sha256(files[kind]).hexdigest() for kind in files if kind != "sources"} == {
        "coverage": "4c7938bb1f5915f541bd11a0e5d1ab443940ff313f49755b49d38bff720b9256",
        "inventory": "1761c21329a8c0edd098b41fa31ade131002f1ff897e43ffd1d958740f4d34b8",
        "provisions": "2d60c5467299aa67e06e62e58c589bfff900219db509b537dacb7175156d1642",
    }


def test_a_manifest_writes_a_page_as_listed(tmp_path: Path) -> None:
    files = _extracted(tmp_path, LINES)

    assert set(files) == {"sources", "inventory", "provisions", "coverage"}
    assert rb"Size Amount\n1 $306\n2 $562" in files["provisions"]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (LINES.replace("306", "360"), "page 1: line 2 differs"),
        (LINES + '        01: ["Size Amount"]\n', "two values for '01' in one mapping"),
        (LINES + '        0x1: ["Size Amount"]\n', "two values for '0x1' in one mapping"),
        (LINES.split("        1:")[0].rstrip() + " {}\n", "table_row_text must be a mapping"),
    ],
)
def test_a_manifest_whose_lines_do_not_fit_writes_no_row(
    tmp_path: Path, options: str, message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        _extracted(tmp_path, options)

    written = tmp_path / "corpus"
    assert not written.exists() or [path.name for path in written.iterdir()] == ["sources"]
