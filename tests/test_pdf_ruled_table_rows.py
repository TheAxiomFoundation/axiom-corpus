"""``ruled_table_rows``, ``place_ruled_tables`` and ``paragraph_start_pattern`` of PDF sections."""

from typing import Any

import fitz
import pytest

from axiom_corpus.corpus.documents import (
    _extract_blocks,
    _pdf_page_styled_lines,
    _with_ruled_table_rows,
)

LEFT, WIDTHS, HEIGHT = 72, (180, 120, 120), 40
SECTIONS = {
    "segmentation": "labeled_sections",
    "section_heading_pattern": r"^(?P<label>\d+)\. (?P<heading>.+)$",
}


def table(page: Any, top: float, rows: list[list[str]], *, order: list[int] | None = None) -> float:
    """Draw a ruled table; each printed line of a cell is a line of its own. Return its end."""
    for number in order or range(len(rows)):
        left, y = float(LEFT), top + number * HEIGHT
        for text, width in zip(rows[number], WIDTHS, strict=False):
            page.draw_rect(fitz.Rect(left, y, left + width, y + HEIGHT), width=0.5)
            for place, line in enumerate(text.split("\n")):
                page.insert_text((left + 4, y + 12 + place * 12), line, fontsize=9)
            left += width
    return top + len(rows) * HEIGHT


def pdf(*pages: list[Any]) -> bytes:
    """Pages of text lines and tables (lists of rows), from top to bottom."""
    document = fitz.open()
    for items in pages:
        page, y = document.new_page(), 60.0
        for item in items:
            if isinstance(item, str):
                page.insert_text((LEFT, y), item, fontsize=9)
                y += 20
            else:
                y = table(page, y, item) + 20
    return bytes(document.tobytes())


def blocks(content: bytes, **extraction: Any) -> list[tuple[str | None, str]]:
    found = _extract_blocks(
        content, "pdf", source_url="", title="", extraction=SECTIONS | extraction
    )
    return [(block.heading, block.body) for block in found]


def bodies(content: bytes, **extraction: Any) -> list[str]:
    return [body for _heading, body in blocks(content, **extraction)]


RATES = [
    ["If income is:", "The tax is:"],
    ["Over $100 but\nnot over $200", "$10.00 plus 12% of\nthe excess over $100"],
    ["Over $200", "$22.00 plus 22% of\nthe excess over $200"],
]


def test_each_table_row_is_one_line_and_the_table_a_paragraph() -> None:
    content = pdf(["1. Rates", "The rates are", "as follows:", RATES, "They apply", "in 2027."])
    assert bodies(content, ruled_table_rows=[1]) == [
        "The rates are as follows:\n\n"
        "If income is: The tax is:\n"
        "Over $100 but not over $200 $10.00 plus 12% of the excess over $100\n"
        "Over $200 $22.00 plus 22% of the excess over $200\n\n"
        "They apply in 2027."
    ]


def test_without_the_key_the_text_is_as_before() -> None:
    content = pdf(["1. Rates", "The rates are", "as follows:", RATES, "They apply", "in 2027."])
    assert bodies(content) == [
        "The rates are as follows: If income is: The tax is: Over $100 but not over $200 "
        "$10.00 plus 12% of the excess over $100 Over $200 $22.00 plus 22% of the excess over "
        "$200 They apply in 2027."
    ]


def test_a_table_goes_on_over_the_page_end() -> None:
    content = pdf(["1. Rates", "As follows:", RATES[:2]], [RATES[2:], "They apply."])
    assert bodies(content, ruled_table_rows=[1, 2]) == [
        "As follows:\n\n"
        "If income is: The tax is:\n"
        "Over $100 but not over $200 $10.00 plus 12% of the excess over $100\n"
        "Over $200 $22.00 plus 22% of the excess over $200\n\n"
        "They apply."
    ]


def test_only_the_named_pages_have_table_lines() -> None:
    content = pdf(["1. Rates", RATES], ["2. More", RATES])
    first, second = bodies(content, ruled_table_rows=[2])
    assert "\n" not in first
    assert second.count("\n") == 2


def test_an_empty_cell_keeps_its_place() -> None:
    content = pdf(["1. Amounts", [["Size", "Gross", "Net"], ["1", "", "$20"], ["2", "$30", ""]]])
    assert bodies(content, ruled_table_rows=[1]) == ["Size Gross Net\n1 |  | $20\n2 $30"]


def test_a_cell_that_lists_amounts_stops_the_extraction() -> None:
    content = pdf(["1. Amounts", [["Size", "Amount"], ["One\nTwo", "$10\n$20"]]])
    with pytest.raises(ValueError, match="page 1: .*lists several amounts"):
        bodies(content, ruled_table_rows=[1])


def test_merged_cells_stop_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. Amounts", fontsize=9)
    page.draw_rect(fitz.Rect(72, 80, 312, 120), width=0.5)
    page.insert_text((76, 92), "Both columns", fontsize=9)
    table(page, 120, [["One", "$10"], ["Two", "$20"]])
    page.draw_line((252, 120), (252, 200), width=0.5)
    with pytest.raises(ValueError, match="page 1: .*merged cells"):
        bodies(bytes(document.tobytes()), ruled_table_rows=[1])


def test_a_row_drawn_in_pieces_stops_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. Amounts", fontsize=9)
    table(page, 80, [["One", ""], ["Two", "$20"]])
    page.insert_text((256, 92), "$10", fontsize=9)
    with pytest.raises(ValueError, match="page 1: .*drawn in pieces"):
        bodies(bytes(document.tobytes()), ruled_table_rows=[1])


def test_a_line_over_the_edge_of_a_table_stops_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. Amounts", fontsize=9)
    table(page, 80, [["One", "$10"], ["Two", "$20"]])
    page.insert_text((300, 92), "and words that go on beside the table here", fontsize=9)
    with pytest.raises(ValueError, match="page 1: .*reaches over the edge"):
        bodies(bytes(document.tobytes()), ruled_table_rows=[1])


def test_a_row_reaches_from_its_first_printed_line_to_its_last() -> None:
    page = fitz.open(stream=pdf(["1. Rates", RATES]), filetype="pdf")[0]
    printed = {line.text: line.extent for line in _pdf_page_styled_lines(page, extraction={})}
    first, last = printed["Over $100 but"], printed["the excess over $100"]
    rows = _pdf_page_styled_lines(page, extraction={"ruled_table_rows": [1]})
    row = next(line for line in rows if line.text.startswith("Over $100 but not"))
    assert first is not None and last is not None
    assert row.extent == (first[0], last[1])


def test_lines_that_the_page_does_not_print_stop_the_extraction() -> None:
    page = fitz.open(stream=pdf(["1. Rates", RATES]), filetype="pdf")[0]
    with pytest.raises(ValueError, match="page 1: .*cannot place the page's lines"):
        _with_ruled_table_rows(page, (), extraction={})


@pytest.mark.parametrize("pages", [[1, 2], [1, 3]])
def test_a_named_page_without_a_table_stops_the_extraction(pages: list[int]) -> None:
    content = pdf(["1. Rates", RATES], ["Text only."])
    with pytest.raises(ValueError, match=rf"gave no table row: \[{pages[1]}\]"):
        bodies(content, ruled_table_rows=pages)


@pytest.mark.parametrize("value", [True, [], [0], [1, 1], ["1"], [True], 1])
def test_the_pages_must_be_a_list_of_numbers(value: object) -> None:
    with pytest.raises(ValueError, match="must be a list of different page numbers"):
        bodies(pdf(["1. Rates", RATES]), ruled_table_rows=value)


def test_a_paragraph_starts_where_the_pattern_matches() -> None:
    content = pdf(
        ["1. Credit", "(1) The credit", "is $10.", "(2) The part (1) refundable", "is $5."]
    )
    assert bodies(content) == ["(1) The credit is $10. (2) The part (1) refundable is $5."]
    assert bodies(content, paragraph_start_pattern=r"^\(\d\) ") == [
        "(1) The credit is $10.\n\n(2) The part (1) refundable is $5."
    ]


def test_the_pattern_leaves_table_lines_alone() -> None:
    content = pdf(
        ["1. Credit", "As follows:", [["(1) One", "$10"], ["(2) Two", "$20"]], "(3) End."]
    )
    assert bodies(content, paragraph_start_pattern=r"^\(\d\) ", ruled_table_rows=[1]) == [
        "As follows:\n\n(1) One $10\n(2) Two $20\n\n(3) End."
    ]


def test_a_pattern_that_matches_nothing_stops_the_extraction() -> None:
    with pytest.raises(ValueError, match="paragraph_start_pattern matched no line"):
        bodies(pdf(["1. Credit", "It is $10."]), paragraph_start_pattern=r"^\(\d\) ")


@pytest.mark.parametrize("value", ["", True, ["x"]])
def test_the_pattern_must_be_a_text(value: object) -> None:
    with pytest.raises(ValueError, match="paragraph_start_pattern must be a pattern"):
        bodies(pdf(["1. Credit", "It is $10."]), paragraph_start_pattern=value)


def test_a_pattern_that_matches_only_table_lines_stops_the_extraction() -> None:
    content = pdf(["1. Credit", "As follows:", [["(1) One", "$10"], ["(2) Two", "$20"]]])
    with pytest.raises(ValueError, match="paragraph_start_pattern matched no line"):
        bodies(content, paragraph_start_pattern=r"^\(\d\) ", ruled_table_rows=[1])


CHILDREN = [["Item", "Amount"], ["1. One child", "$4,573"], ["2. Two children", "$7,552"]]


@pytest.mark.parametrize("drop_repeated", [True, False])
def test_a_table_row_that_looks_like_a_heading_stays_in_its_section(drop_repeated: bool) -> None:
    content = pdf(["1. Amounts", "The amounts are:", CHILDREN, "2. Other", "Text."])
    assert blocks(content, ruled_table_rows=[1], drop_repeated_section_headings=drop_repeated) == [
        (
            "1 Amounts",
            "The amounts are:\n\nItem Amount\n1. One child $4,573\n2. Two children $7,552",
        ),
        ("2 Other", "Text."),
    ]


SHORT = [["A", "$1"], ["B", "$2"]]
LABELS = {"section_heading_pattern": None, "section_label_pattern": r"^(?P<label>\d+)\.$"}


@pytest.mark.parametrize(
    "extraction",
    [
        {},
        {"section_heading_requires_bold": False},
        {"heading_continuation_pattern": "^(?P<heading>.+)$"},
        LABELS,
        LABELS | {"label_only_heading_pattern": "^.+$"},
    ],
    ids=["by its look", "not bold", "by a pattern", "label only", "label and a heading pattern"],
)
def test_a_table_row_under_a_title_is_no_part_of_it(extraction: dict[str, Any]) -> None:
    title = "1." if "section_label_pattern" in extraction else "1. Rates"
    heading = title.replace("1. ", "1 ").rstrip(".")
    extraction = {key: value for key, value in extraction.items() if value is not None}
    keys = {"segmentation": "labeled_sections"} if title == "1." else SECTIONS
    found = _extract_blocks(
        pdf([title, SHORT]),
        "pdf",
        source_url="",
        title="",
        extraction=keys | extraction | {"ruled_table_rows": [1]},
    )
    assert [(block.heading, block.body) for block in found] == [(heading, "A $1\nB $2")]


def test_a_table_row_is_not_the_title_of_a_repeated_reserved_section() -> None:
    content = pdf(["1.", "Reserved"], ["1.", [["Reserved", ""], ["B", "$2"]]])
    keys = LABELS | {"label_only_heading_pattern": "^Reserved$", "reserved_section_labels": ["1"]}
    with pytest.raises(ValueError, match="conflicts with repeated section '1'"):
        bodies(content, **keys, ruled_table_rows=[2])


def test_a_table_row_is_not_dropped_as_the_rest_of_a_repeated_title() -> None:
    content = pdf(["1. Rates", "for 2027", "Text."], ["1. Rates", [["for 2027", ""], ["B", "$2"]]])
    keys = {"heading_continuation_pattern": "^(?P<heading>for 2027)$", "ruled_table_rows": [2]}
    assert blocks(content, **keys) == [("1 Rates for 2027", "Text.\n\nfor 2027\nB $2")]


@pytest.mark.parametrize(
    "key",
    [
        "ocr",
        "force_ocr",
        "sort_text",
        "text_replacements",
        "join_line_end_hyphens",
        "section_subdivisions",
    ],
)
def test_keys_that_change_the_text_are_refused(key: str) -> None:
    value = {"text_replacements": {"a": "b"}, "section_subdivisions": "cdss-mpp"}.get(key, True)
    with pytest.raises(ValueError, match=f"ruled_table_rows does not support {key}"):
        bodies(pdf(["1. Rates", RATES]), ruled_table_rows=[1], **{key: value})


@pytest.mark.parametrize(
    ("key", "value"), [("ruled_table_rows", [1]), ("paragraph_start_pattern", "^x")]
)
@pytest.mark.parametrize("segmentation", [None, "single_block", "numbered_sections"])
def test_other_readers_refuse_both_keys(key: str, value: Any, segmentation: str | None) -> None:
    for content, source_format, extraction in (
        (pdf(["1. Rates", RATES]), "pdf", {"segmentation": segmentation, key: value}),
        (b"<main><p>Text</p></main>", "html", {key: value}),
    ):
        with pytest.raises(ValueError, match=f"{key} supports only PDF labeled_sections"):
            _extract_blocks(content, source_format, source_url="", title="", extraction=extraction)


MARKS = [["Field", "Value"], ["Page", "14"], ["Section", "101"], ["Amount", "$4,573"]]
MARK_ROWS = "Field Value\nPage 14\nSection 101\nAmount $4,573"


def test_a_table_row_before_the_first_section_stops_the_extraction() -> None:
    content = pdf([RATES[1:], "1. Other", "Text.", RATES])
    with pytest.raises(ValueError, match="page 1: .*before the first section: 'Over"):
        blocks(content, ruled_table_rows=[1])


def test_a_row_in_the_place_of_a_needed_heading_stops_the_extraction() -> None:
    needed = {"label_only_heading_pattern": "^[A-Z][a-z]+$", "label_only_requires_heading": True}
    keys = LABELS | needed | {"ruled_table_rows": [1]}
    content = pdf(["1.", "Prior", "Text.", "2.", "Rates", RATES])
    assert [heading for heading, _body in blocks(content, **keys)] == ["1 Prior", "2 Rates"]
    content = pdf(["1.", "Prior", "Text.", "2.", RATES, "3.", "Other"])
    with pytest.raises(ValueError, match="page 1: a row .* the section label '2\\.' needs"):
        blocks(content, **keys)


def test_a_row_that_reads_like_a_page_mark_stays() -> None:
    content = pdf(["1. References", "As follows:", MARKS])
    assert bodies(content, ruled_table_rows=[1]) == [f"As follows:\n\n{MARK_ROWS}"]


@pytest.mark.parametrize(
    "filters", [{"drop_lines": ["Page 14"]}, {"drop_line_patterns": [r"^Section \d+$"]}]
)
def test_a_filter_that_matches_a_row_stops_the_extraction(filters: dict[str, Any]) -> None:
    content = pdf(["1. References", MARKS])
    with pytest.raises(ValueError, match="matches a row of ruled_table_rows"):
        blocks(content, ruled_table_rows=[1], **filters)


def test_a_row_is_no_page_header() -> None:
    content = pdf(["1. References", "As follows:"], [MARKS[1:]])
    patterns = [r"Page \d+", r"Section \d+"]
    assert bodies(content, ruled_table_rows=[2], page_header_patterns=patterns) == [
        "As follows:\n\nPage 14\nSection 101\nAmount $4,573"
    ]


def test_a_row_neither_starts_nor_ends_the_text() -> None:
    content = pdf(["1. References", MARKS, "Section 7", "2. Next", MARKS, "Text.", "End 5"])
    after = {"start_after_pattern": r"^Section \d+$", "ruled_table_rows": [1]}
    assert blocks(content, **after) == [("2 Next", f"{MARK_ROWS}\n\nText. End 5")]
    window = {"start_page": 1, "end_page": 1, "start_at_pattern": r"^Section|^2\."}
    window["stop_at_pattern"] = r"^Page|^End"
    assert blocks(content, page_windows=[window], ruled_table_rows=[1]) == [
        ("2 Next", f"{MARK_ROWS}\n\nText.")
    ]


def drawn_last(
    *items: str | list[list[str]], order: list[int] | None = None, document: Any = None
) -> bytes:
    """One page that draws its text first and its tables after it, each at its height.

    It is the next page of ``document`` when that is given."""
    if document is None:
        document = fitz.open()
    page, y, tables = document.new_page(), 60.0, []
    for item in items:
        if isinstance(item, str):
            page.insert_text((LEFT, y), item, fontsize=9)
            y += 20
        else:
            tables.append((y, item))
            y += len(item) * HEIGHT + 20
    for top, rows in tables:
        table(page, top, rows, order=order)
    return bytes(document.tobytes())


def placed_at(
    lines: list[tuple[float, str]],
    tables: list[tuple[float, list[list[str]]]],
    *,
    left: dict[str, float] | None = None,
) -> bytes:
    """One page that draws these lines and then these tables, each at the height given."""
    document = fitz.open()
    page = document.new_page()
    for y, text in lines:
        page.insert_text(((left or {}).get(text, LEFT), y), text, fontsize=9)
    for top, rows in tables:
        table(page, top, rows)
    return bytes(document.tobytes())


PLACED = {"ruled_table_rows": [1], "place_ruled_tables": [1]}


def test_a_table_drawn_after_the_text_goes_to_its_place() -> None:
    content = drawn_last("1. One", "First:", SHORT, "2. Two", "Second:", RATES, "They apply.")
    rates = (
        "If income is: The tax is:\nOver $100 but not over $200 $10.00 plus 12% of the excess "
        "over $100\nOver $200 $22.00 plus 22% of the excess over $200"
    )
    assert blocks(content, **PLACED) == [
        ("1 One", "First:\n\nA $1\nB $2"),
        ("2 Two", f"Second:\n\n{rates}\n\nThey apply."),
    ]
    # Without the key every table stands behind the last line of the page.
    assert blocks(content, ruled_table_rows=[1]) == [
        ("1 One", "First:"),
        ("2 Two", f"Second: They apply.\n\nA $1\nB $2\n{rates}"),
    ]


def test_two_tables_without_text_between_them_keep_their_heights() -> None:
    content = drawn_last("1. One", SHORT, [["C", "$3"], ["D", "$4"]], "The end.")
    assert bodies(content, **PLACED) == ["A $1\nB $2\nC $3\nD $4\n\nThe end."]


def test_a_table_under_the_last_line_stays_under_it() -> None:
    content = drawn_last("1. One", SHORT, "Second:", [["C", "$3"], ["D", "$4"]])
    assert bodies(content, **PLACED) == ["A $1\nB $2\n\nSecond:\n\nC $3\nD $4"]


def test_the_lower_of_two_tables_drawn_first_stays_the_lower() -> None:
    content = placed_at(
        [(60, "1. One"), (300, "The end.")], [(200, [["C", "$3"], ["D", "$4"]]), (100, SHORT)]
    )
    assert bodies(content, **PLACED) == ["A $1\nB $2\nC $3\nD $4\n\nThe end."]


# The table of SHORT stands from 100 to 180, and a line reaches about 10 above its base
# line and 3 below it.
@pytest.mark.parametrize("y", [104, 113, 140, 179, 188])
def test_text_beside_a_table_stops_the_extraction(y: float) -> None:
    lines = [(60, "1. One"), (80, "First:"), (y, "2. Beside"), (220, "The end.")]
    content = placed_at(lines, [(100, SHORT)], left={"2. Beside": 500})
    with pytest.raises(ValueError, match="page 1: .*text beside a table: '2. Beside'$"):
        bodies(content, **PLACED)


def grid(
    page: Any, left: float, top: float, rows: list[list[str]], *, width: float = 80, height: float
) -> None:
    """Draw a ruled table at a place of the page."""
    for number, texts in enumerate(rows):
        for column, text in enumerate(texts):
            x, y = left + column * width, top + number * height
            page.draw_rect(fitz.Rect(x, y, x + width, y + height), width=0.5)
            page.insert_text((x + 4, y + 12), text, fontsize=9)


@pytest.mark.parametrize(("text_left", "table_left"), [(LEFT, 320), (380, LEFT)])
@pytest.mark.parametrize("lines", [[(210, "2. Rates")], [(50, "1. Scope"), (210, "2. Rates")]])
def test_text_of_another_column_stops_the_extraction(
    lines: list[tuple[float, str]], text_left: float, table_left: float
) -> None:
    # Section 2 goes on with the table in the other column, which stands higher on the page.
    document = fitz.open()
    page = document.new_page()
    for y, text in [*lines, (236, "Rates follow.")]:
        page.insert_text((text_left, y), text, fontsize=9)
    grid(page, table_left, 100, SHORT, height=HEIGHT)
    content = bytes(document.tobytes())
    assert blocks(content, ruled_table_rows=[1])[-1] == ("2 Rates", "Rates follow.\n\nA $1\nB $2")
    match = f"page 1: .*text to the left or right of a table: '{lines[0][1]}'$"
    with pytest.raises(ValueError, match=match):
        bodies(content, **PLACED)


# The other table stands beside the first one, or lower in another column.
@pytest.mark.parametrize("left", [(LEFT, 380), (380, LEFT)])
@pytest.mark.parametrize("top", [130, 300])
def test_only_tables_one_above_the_other_can_be_placed(left: tuple[float, float], top: int) -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), f"1. {'One line over the whole page. ' * 3}", fontsize=9)
    page.insert_text((LEFT, 480), f"{'The last line of the page. ' * 4}", fontsize=9)
    grid(page, left[0], 100, SHORT, height=HEIGHT)
    grid(page, left[1], top, [["C", "$3"], ["D", "$4"]], height=HEIGHT)
    match = r"page 1: .*two tables that don't stand one above the other: 'A \$1': 'C \$3'$"
    with pytest.raises(ValueError, match=match):
        bodies(bytes(document.tobytes()), **PLACED)


def test_a_table_inside_a_cell_stops_the_extraction() -> None:
    # The outer table takes every word of the inner one, which has no line of its own then.
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    page.insert_text((LEFT, 300), "2. Two", fontsize=9)
    grid(page, 90, 110, [["Adult", "Full"], ["Child", "Half"]], height=30)
    grid(page, LEFT, 100, [["", "Credit"]], width=200, height=160)
    content = bytes(document.tobytes())
    assert blocks(content, ruled_table_rows=[1])[-1] == ("2 Two", "Adult Full Child Half Credit")
    with pytest.raises(ValueError, match="page 1: .*two tables that don't stand one above"):
        bodies(content, **PLACED)


def test_a_page_whose_tables_are_in_place_stops_the_extraction() -> None:
    with pytest.raises(ValueError, match="changes nothing: 'If income is: The tax is:'$"):
        bodies(pdf(["1. Rates", RATES, "They apply."]), **PLACED)


@pytest.mark.parametrize("pages", [[], [1], [2], [1, 2]])
def test_only_the_named_pages_are_placed(pages: list[int]) -> None:
    document = fitz.open()
    drawn_last("1. One", SHORT, "First page.", document=document)
    content = drawn_last("2. Two", [["C", "$3"]], "Second page.", document=document)
    named = {"place_ruled_tables": pages} if pages else {}
    assert bodies(content, ruled_table_rows=[1, 2], **named) == [
        "A $1\nB $2\n\nFirst page." if 1 in pages else "First page.\n\nA $1\nB $2",
        "C $3\n\nSecond page." if 2 in pages else "Second page.\n\nC $3",
    ]


@pytest.mark.parametrize("order", [[0, 1], [1, 0]])
def test_the_size_of_the_letters_does_not_hide_the_order_of_the_rows(order: list[int]) -> None:
    # The letters of the lower row reach higher than those of the upper row.
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    page.insert_text((LEFT, 220), "The end.", fontsize=9)
    grid(page, LEFT, 100, [["", ""], ["", ""]], height=20)
    for row in order:
        left, base, size, text = [(160, 118.5, 4, "10%"), (LEFT + 4, 130, 16, "none")][row]
        page.insert_text((left, base), text, fontsize=size)
    content = bytes(document.tobytes())
    if order == [0, 1]:
        assert bodies(content, **PLACED) == [" | 10%\nnone\n\nThe end."]
        return
    match = r"page 1: .*rows that aren't drawn from top to bottom: 'none': ' \| 10%'$"
    with pytest.raises(ValueError, match=match):
        bodies(content, **PLACED)


def test_table_rows_drawn_out_of_order_stop_the_extraction() -> None:
    content = drawn_last("1. One", SHORT, "The end.", order=[1, 0])
    with pytest.raises(ValueError, match="page 1: .*rows that aren't drawn .*: 'B \\$2': 'A"):
        bodies(content, **PLACED)


@pytest.mark.parametrize(
    "lines",
    [
        [(60, "1. One"), (220, "The end."), (80, "First:")],
        # Both lines out of order stand on one side of the table.
        [(60, "1. One"), (300, "2. Two"), (280, "The end of one.")],
        [(60, "1. One"), (90, "Second:"), (75, "First:"), (220, "The end.")],
        # A footnote before the last line of the text.
        [(60, "1. One"), (700, "1 A footnote."), (220, "The end.")],
    ],
)
def test_text_drawn_out_of_order_stops_the_extraction(lines: list[tuple[float, str]]) -> None:
    with pytest.raises(ValueError, match="page 1: .*text that isn't drawn from top to bottom"):
        bodies(placed_at(lines, [(100, SHORT)]), **PLACED)


@pytest.mark.parametrize("windows", [False, True])
def test_another_running_header_after_the_move_stops_the_extraction(windows: bool) -> None:
    # Page 2 draws its number, which stands at its foot, and then the rest of the table.
    document = fitz.open(stream=pdf(["1. One", "First:", SHORT]), filetype="pdf")
    page = document.new_page()
    page.insert_text((LEFT, 700), "2", fontsize=9)
    table(page, 60, [["C", "$3"]])
    content = bytes(document.tobytes())
    extraction: dict[str, Any] = {
        "ruled_table_rows": [1, 2],
        "page_header_patterns": [r"\d+"],
    }
    if windows:
        extraction["page_windows"] = [{"start_page": 1, "end_page": 2}]
    assert bodies(content, **extraction) == ["First:\n\nA $1\nB $2\nC $3"]
    with pytest.raises(ValueError, match="page 2: .*changes the page's running header: '2'"):
        bodies(content, **extraction, place_ruled_tables=[2])


def test_a_shorter_running_header_stops_the_extraction_with_the_line_that_differs() -> None:
    document = fitz.open(stream=pdf(["1. One", "First:", SHORT]), filetype="pdf")
    page = document.new_page()
    page.insert_text((LEFT, 40), "Gazette", fontsize=9)
    page.insert_text((LEFT, 700), "2", fontsize=9)
    table(page, 60, [["C", "$3"]])
    content = bytes(document.tobytes())
    extraction = {"ruled_table_rows": [1, 2], "page_header_patterns": ["Gazette", r"\d+"]}
    assert bodies(content, **extraction) == ["First:\n\nA $1\nB $2\nC $3"]
    with pytest.raises(ValueError, match="page 2: .*changes the page's running header: '2'$"):
        bodies(content, **extraction, place_ruled_tables=[2])


def test_a_running_header_goes_before_the_tables_are_placed() -> None:
    content = placed_at([(40, "Page 7"), (60, "1. One"), (220, "The end.")], [(100, SHORT)])
    header = {"page_header_patterns": [r"Page \d+"]}
    assert bodies(content, **PLACED, **header) == ["A $1\nB $2\n\nThe end."]


def test_a_line_without_a_height_stops_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    page.insert_text((500, 200), "On its side", fontsize=9, rotate=90)
    table(page, 100, SHORT)
    with pytest.raises(ValueError, match="page 1: place_ruled_tables cannot place every line"):
        bodies(bytes(document.tobytes()), **PLACED)


@pytest.mark.parametrize("value", [None, True, [], [2], [1, 1], ["1"], [True], [[1]], 1])
def test_only_pages_of_ruled_table_rows_can_be_placed(value: object) -> None:
    content = drawn_last("1. One", SHORT, "The end.")
    with pytest.raises(ValueError, match="place_ruled_tables must be a list of different pages"):
        bodies(content, ruled_table_rows=[1], place_ruled_tables=value)


@pytest.mark.parametrize("value", [None, [1]])
def test_place_ruled_tables_needs_ruled_table_rows(value: object) -> None:
    match = "place_ruled_tables must be a list of different pages"
    with pytest.raises(ValueError, match=match):
        bodies(drawn_last("1. One", SHORT, "The end."), place_ruled_tables=value)
    # Another reader refuses the key as well.
    with pytest.raises(ValueError, match=match):
        _extract_blocks(
            b"<p>1. One</p>",
            "html",
            source_url="",
            title="",
            extraction={"place_ruled_tables": value},
        )


@pytest.mark.parametrize("pages", [True, 1, [[1]], "1", [], [0]])
def test_wrong_pages_of_ruled_table_rows_are_named_first(pages: object) -> None:
    content = drawn_last("1. One", SHORT, "The end.")
    with pytest.raises(
        ValueError, match="ruled_table_rows must be a list of different page numbers"
    ):
        bodies(content, ruled_table_rows=pages, place_ruled_tables=[1])
