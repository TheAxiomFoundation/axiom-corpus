"""Two repairs of the official-document reader, on made-up pages and workbooks.

``html_join_inline_text``: the pages of the Belgian tax office print one number in several
inline elements, and the reader put a space between them ("21.526 ,79" for 21.526,79).
Dates in ``.xls`` files: the reader wrote a date cell as its day number (45689 for
1 February 2025).
"""

from __future__ import annotations

import json
from datetime import date, datetime, time
from io import BytesIO
from itertools import product
from typing import Any

import pytest
import xlwt
from openpyxl import Workbook
from openpyxl.utils.datetime import CALENDAR_MAC_1904

from axiom_corpus.corpus.documents import _extract_blocks

JOIN = {"html_join_inline_text": True}
RAISED = "font-size:6.67pt;vertical-align:super"
# Shaped like a circular of the tax office: every span is a piece of a line.
CIRCULAR = f"""<html><head><title>Circular</title></head><body>
<h2><span>1. Amoun</span><span>ts of 202</span><span>6</span></h2>
<p><span>Pour l</span><span>'</span><span>exercice 202</span><span>6</span><span>, ce maximum
s</span><span>'</span><span>élève à </span><span style="font-weight:bold">21.526</span><span
 style="font-weight:bold">,79</span><span>&#160;</span><span>euros</span><span>.</span></p>
<p><span>Art. 145</span><span style="{RAISED}">6</span><span>, § 1</span></p>
<table><tr><td><p><span>16</span><span>.</span><span>27</span><span>0</span></p></td>
<td><span>408</span></td><td><span>130</span></td></tr></table>
</body></html>"""


def _bodies(page: str, extraction: dict[str, Any] | None = None) -> list[str]:
    blocks = _extract_blocks(
        page.encode(),
        "html",
        source_url="https://example.be/page",
        title="Fallback",
        extraction=extraction,
    )
    return [block.body for block in blocks]


def _line(inline: str, extraction: dict[str, Any] | None = None) -> str:
    [body] = _bodies(f"<html><body><p>{inline}</p></body></html>", extraction)
    return body


def test_split_numbers_and_words_are_whole_with_the_option() -> None:
    [block] = _extract_blocks(
        CIRCULAR.encode(), "html", source_url="u", title="Fallback", extraction=JOIN
    )

    assert block.heading == "1. Amounts of 2026"
    assert block.body == (
        "Pour l'exercice 2026, ce maximum s'élève à 21.526,79 euros.\n\n"
        "Art. 145 6 , § 1\n\n"
        "16.270 408 130"
    )


@pytest.mark.parametrize("extraction", [None, {}, {"html_join_inline_text": False}])
def test_without_the_option_a_space_stands_between_any_two_strings(extraction) -> None:
    [block] = _extract_blocks(
        CIRCULAR.encode(), "html", source_url="u", title="Fallback", extraction=extraction
    )

    assert block.heading == "1. Amoun ts of 202 6"
    assert block.body == (
        "Pour l ' exercice 202 6 , ce maximum s ' élève à 21.526 ,79 euros .\n\n"
        "Art. 145 6 , § 1\n\n"
        "16 . 27 0 408 130"
    )


@pytest.mark.parametrize(
    "raised",
    [
        f'<span style="{RAISED}">6</span>',
        '<span style="VERTICAL-ALIGN: Super">6</span>',
        '<span style="vertical-align:sub">6</span>',
        '<span style="vertical-align:3pt">6</span>',
        "<sup>6</sup>",
        "<sub>6</sub>",
        '<sup style="vertical-align:baseline">6</sup>',
        "<b><sup><a href='#n6'>6</a></sup></b>",
        # Raised in ways that only the page's style sheet or its layout shows.
        '<span class="note">6</span>',
        '<span style="position:relative;top:-4pt">6</span>',
    ],
)
def test_a_raised_or_lowered_figure_stays_apart_on_both_sides(raised: str) -> None:
    assert _line(f"<span>145</span>{raised}<span>7</span>", JOIN) == "145 6 7"
    assert _line(f"<span>145</span>{raised}<span>, § 1</span>", JOIN) == "145 6 , § 1"


def test_a_raised_figure_in_two_pieces_is_one_figure() -> None:
    pieces = f'<span style="{RAISED}">2</span><span style="{RAISED}">4</span>'

    assert _line(f"<span>14</span><span>5</span>{pieces}", JOIN) == "145 24"
    assert _line(f"<span>14</span><span>5</span>{pieces}") == "14 5 2 4"


@pytest.mark.parametrize(
    "struck",
    [
        '<span style="text-decoration:line-through">570</span>',
        '<span style="text-decoration-line: underline line-through">570</span>',
        "<s>570</s>",
        "<strike>570</strike>",
        "<del>570</del>",
    ],
)
def test_a_struck_amount_stays_apart_from_the_new_one(struck: str) -> None:
    assert _line(f"<span>1.</span>{struck}<span>550</span>", JOIN) == "1. 570 550"
    # Dropped, it leaves a gap: the page never prints "1.550".
    dropped = {**JOIN, "html_drop_selectors": ["s, strike, del, span[style*=line-through]"]}
    assert _line(f"<span>1.</span>{struck}<span>550</span>", dropped) == "1. 550"


@pytest.mark.parametrize(
    "between",
    [
        "<br>",
        "<br/>",
        "<img src='x.png'>",
        "<button>x</button>",
        "<span style='display:inline-block;width:10pt'> </span>",
        "<span style='display:block'></span>",
        "<x-gap></x-gap>",
        " ",
        "\n",
        "&#160;",
        "<span>  </span>",
    ],
)
def test_what_the_page_parts_stays_parted(between: str) -> None:
    assert _line(f"<span>16.</span>{between}<span>270</span>", JOIN) == "16. 270"


@pytest.mark.parametrize("style", ["margin-left:1em", "padding: 0 2pt", "float:right"])
def test_a_piece_with_room_around_it_stays_parted(style: str) -> None:
    assert _line(f"1.<span style='{style}'>270</span>", JOIN) == "1. 270"


@pytest.mark.parametrize(
    "between",
    ["", "<!-- c -->", "<a name='x'></a>", "<span></span>", "<wbr>", "<b><i></i></b>", "&#8203;"],
)
def test_what_prints_nothing_does_not_part_a_number(between: str) -> None:
    assert _line(f"<span style='margin:0'>16.</span>{between}<b>270</b>", JOIN) == "16.270"


def test_blocks_and_cells_part_words() -> None:
    page = (
        "<html><body><table><tr><td>16.</td><td>270</td></tr><tr><td><div>1</div><div>2</div>"
        "</td><td><p>3</p><p>4</p></td></tr></table><ul><li>5<ul><li>6</li></ul>7</li></ul>"
        "</body></html>"
    )

    assert _bodies(page, JOIN) == _bodies(page) == ["16. 270 1 2 3 4\n\n5 6 7"]


def test_only_white_space_can_go() -> None:
    """Every short row of pieces: the same letters in the same paragraphs, never a new space."""
    pieces = (
        "<span>1</span>",
        "<b>2 </b>",
        " ",
        "<sup>3</sup>",
        "<br>",
        "<i>\n\n4</i>",
        "a\n\nb",
    )
    joined = 0
    for row in product(pieces, repeat=3):
        page = f"<html><body><p>x{''.join(row)}y</p><p>z</p></body></html>"
        [plain], [option] = _bodies(page), _bodies(page, JOIN)
        parts, kept = plain.split("\n\n"), option.split("\n\n")
        assert ["".join(part.split()) for part in kept] == ["".join(p.split()) for p in parts]
        for part, whole in zip(parts, kept, strict=True):
            letters = iter(part.split())
            for word in whole.split():
                # Each word is one or more of the words that stand there without the option.
                built = ""
                while len(built) < len(word):
                    built += next(letters)
                assert built == word
        joined += plain != option
    assert joined


SPLIT = "<span>21.526</span><span>,79</span>"


@pytest.mark.parametrize(
    ("page", "extraction", "body"),
    [
        (
            f"<p><b>1</b><b>0</b>. {SPLIT} x</p><p>y {SPLIT}</p>",
            {
                "segmentation": "labeled_sections",
                "section_heading_pattern": r"(?P<label>10)\. (?P<body>.*)",
            },
            "21.526,79 x\n\ny 21.526,79",
        ),
        (
            f"<h3 id='a'>A</h3><p>{SPLIT}</p><h3 id='b'>B</h3>",
            {
                "segmentation": "anchor_range",
                "html_start_selector": "#a",
                "html_stop_selector": "#b",
            },
            "A 21.526,79",
        ),
        (f"<p>{SPLIT}<br><br>{SPLIT}</p>", {"html_br_breaks": True}, "21.526,79\n\n21.526,79"),
        (f"<div>{SPLIT} <i>x</i> <i>y</i></div>", {}, "21.526,79 x y"),
        (
            f"<div>{SPLIT} <i>x</i> <i>y</i><pre>7\n8</pre>{SPLIT}</div>",
            {},
            "21.526,79 x y\n7\n8\n21.526,79",
        ),
        (
            f"<div id='page_content'><div class='Body_Text'>{SPLIT}</div></div>",
            {},
            "21.526,79",
        ),
        (f"<div class='x'>{SPLIT}</div>", {"html_text_selector": "div.x"}, "21.526,79"),
    ],
    ids=["labeled", "anchor", "br-breaks", "root", "root-with-pre", "webworks", "selector"],
)
def test_every_way_of_reading_a_page_has_the_option(page, extraction, body) -> None:
    page = f"<html><body>{page}</body></html>"

    assert _bodies(page, {**extraction, **JOIN}) == [body]
    assert _bodies(page, extraction) != [body]


def test_the_title_of_a_page_is_whole() -> None:
    page = f"<html><body><h1><b>Circu</b><b>lar</b></h1><p id='a'>{SPLIT}</p></body></html>"
    options = {"segmentation": "anchor_range", "html_start_selector": "#a"}

    def heading(extraction: dict[str, Any]) -> str | None:
        [block] = _extract_blocks(
            page.encode(), "html", source_url="u", title="Fallback", extraction=extraction
        )
        return block.heading

    assert heading(options) == "Circu lar"
    assert heading({**options, **JOIN}) == "Circular"


@pytest.mark.parametrize(
    "extraction",
    [
        {"json_html_field": "0.html"},
        {"json_html_field": "0.html", "json_html_as_single_block": True},
        {
            "segmentation": "records",
            "json_records_path": "rows",
            "json_record_text_field": "html",
        },
    ],
)
def test_html_inside_json_has_the_option(extraction) -> None:
    record = {"html": f"<p>{SPLIT} euros</p>"}
    content = json.dumps({"0": record, "rows": [record]}).encode()

    def body(options: dict[str, Any]) -> str:
        [block] = _extract_blocks(
            content, "json", source_url="u", title="Fallback", extraction=options
        )
        return block.body

    assert body(extraction) == "21.526 ,79 euros"
    assert body({**extraction, **JOIN}) == "21.526,79 euros"


CELLS = [
    ("d/mm/yyyy;@", datetime(2025, 2, 1), "2025-02-01T00:00:00"),
    ("m/d/yy", date(2026, 9, 1), "2026-09-01T00:00:00"),
    ("d/mm/yyyy h:mm", datetime(2025, 1, 31, 23, 30), "2025-01-31T23:30:00"),
    ("h:mm", time(7, 36), "07:36:00"),
    ("[h]:mm", 1.5, "1 day, 12:00:00"),
    ("0", 45689, "45689"),
    ("0.00", 179.58, "179.58"),
    ("General", "1/02/2025", "1/02/2025"),
]


def _xls(rows: list[list[tuple[Any, ...]]], *, dates_1904: bool = False) -> bytes:
    workbook = xlwt.Workbook()
    workbook.dates_1904 = dates_1904
    sheet = workbook.add_sheet("FR")
    for row, cells in enumerate(rows):
        for column, (number_format, value, *_) in enumerate(cells):
            sheet.write(row, column, value, xlwt.easyxf(num_format_str=number_format))
    content = BytesIO()
    workbook.save(content)
    return content.getvalue()


def _xlsx(rows: list[list[tuple[Any, ...]]], *, dates_1904: bool = False) -> bytes:
    workbook = Workbook()
    if dates_1904:
        workbook.epoch = CALENDAR_MAC_1904
    sheet = workbook.active
    sheet.title = "FR"
    for row, cells in enumerate(rows, start=1):
        for column, (number_format, value, *_) in enumerate(cells, start=1):
            sheet.cell(row, column, value).number_format = number_format
    content = BytesIO()
    workbook.save(content)
    return content.getvalue()


def _sheet(content: bytes, source_format: str, extraction: dict[str, Any] | None = None) -> str:
    [block] = _extract_blocks(
        content, source_format, source_url="u", title="Scale", extraction=extraction
    )
    return block.body


@pytest.mark.parametrize("dates_1904", [False, True])
def test_xls_dates_read_as_xlsx_dates(dates_1904: bool) -> None:
    # Dates in the heading row too: there they name the columns.
    rows = [[("General", "Du"), *CELLS[1:]], CELLS]
    body = _sheet(_xls(rows, dates_1904=dates_1904), "xls")

    assert body == (
        f"Sheet: FR Row | Du | {' | '.join(text for _, _, text in CELLS[1:])}"
        f" 2 | {' | '.join(text for _, _, text in CELLS)}"
    )
    assert body == _sheet(_xlsx(rows, dates_1904=dates_1904), "xlsx")


def test_xls_filter_and_column_name_a_date_as_the_row_prints_it() -> None:
    first, second = CELLS[0], CELLS[1]
    rows = [[("General", "Du"), first], [first, ("0", 1)], [second, ("0", 2)]]
    options = {
        "xls_columns": ["2025-02-01T00:00:00"],
        "xls_filters": {"Du": "2026-09-01T00:00:00"},
    }

    assert _sheet(_xls(rows), "xls", options) == "Sheet: FR Row | 2025-02-01T00:00:00 3 | 2"


def test_xls_day_number_outside_the_calendar_stays_a_number() -> None:
    rows = [[("General", "Du")], [("d/mm/yyyy", 99999999)]]

    assert _sheet(_xls(rows), "xls") == "Sheet: FR Row | Du 2 | 99999999"


def test_xls_formatted_empty_cells_add_no_column() -> None:
    """The formats are read beside the values: a styled empty cell is no column of the row."""
    rows = [[("General", "Du"), ("0", None)], [CELLS[0], ("0", None)]]

    assert _sheet(_xls(rows), "xls") == "Sheet: FR Row | Du 2 | 2025-02-01T00:00:00"
