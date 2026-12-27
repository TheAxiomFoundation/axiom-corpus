"""``ruled_table_rows``, ``place_ruled_tables`` and ``paragraph_start_pattern`` of PDF sections."""

import re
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


def drawn_last(*items: str | list[list[str]], document: Any = None) -> bytes:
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
        table(page, top, rows)
    return bytes(document.tobytes())


def places(*tables: tuple[list[list[str]], str, str | None]) -> dict[str, Any]:
    """The two keys for page 1, with the rows of each table and the lines after and before it."""
    return {
        "ruled_table_rows": [1],
        "place_ruled_tables": [
            {"page": 1, "last_row": " ".join(rows[-1]), "after": after, "before": before}
            for rows, after, before in tables
        ],
    }


OTHER = [["C", "$3"], ["D", "$4"]]


def test_a_table_drawn_after_the_text_goes_between_its_two_lines() -> None:
    content = drawn_last("1. One", "First:", SHORT, "2. Two", "Second:", OTHER, "They apply.")
    # On its own the reader puts every table behind the last line of the page.
    assert blocks(content, ruled_table_rows=[1]) == [
        ("1 One", "First:"),
        ("2 Two", "Second: They apply.\n\nA $1\nB $2\nC $3\nD $4"),
    ]
    assert blocks(
        content, **places((SHORT, "First:", "2. Two"), (OTHER, "Second:", "They apply."))
    ) == [
        ("1 One", "First:\n\nA $1\nB $2"),
        ("2 Two", "Second:\n\nC $3\nD $4\n\nThey apply."),
    ]


def test_a_table_at_the_end_of_the_page_has_no_line_after_it() -> None:
    content = drawn_last("1. One", SHORT, "Second:", OTHER)
    assert bodies(content, **places((SHORT, "1. One", "Second:"), (OTHER, "Second:", None))) == [
        "A $1\nB $2\n\nSecond:\n\nC $3\nD $4"
    ]


def test_the_entries_stand_in_the_order_in_which_the_page_draws_the_tables() -> None:
    document = fitz.open()
    page = document.new_page()
    for y, text in [(60, "1. One"), (190, "Then:"), (300, "The end.")]:
        page.insert_text((LEFT, y), text, fontsize=9)
    table(page, 210, OTHER)
    table(page, 80, SHORT)
    assert bodies(
        bytes(document.tobytes()),
        **places((OTHER, "Then:", "The end."), (SHORT, "1. One", "Then:")),
    ) == ["A $1\nB $2\n\nThen:\n\nC $3\nD $4\n\nThe end."]


def test_two_tables_in_one_place_keep_their_order() -> None:
    content = drawn_last("1. One", SHORT, OTHER, "The end.")
    lines = ("1. One", "The end.")
    assert bodies(content, **places((SHORT, *lines), (OTHER, *lines))) == [
        "A $1\nB $2\nC $3\nD $4\n\nThe end."
    ]


def test_the_rows_of_a_table_go_to_its_place_together() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    table(page, 80, [*SHORT, ["", ""]])
    page.insert_text((LEFT, 220), "The end.", fontsize=9)
    page.insert_text((LEFT + 4, 172), "C", fontsize=9)
    content = bytes(document.tobytes())
    assert bodies(content, ruled_table_rows=[1]) == ["A $1\nB $2\n\nThe end.\n\nC"]
    assert bodies(content, **places(([["C"]], "1. One", "The end."))) == [
        "A $1\nB $2\nC\n\nThe end."
    ]


def test_a_table_goes_on_under_the_page_number_of_the_next_page() -> None:
    document = fitz.open()
    drawn_last("1", "1. One", "First:", SHORT, document=document)
    content = drawn_last("2", OTHER, "The end.", document=document)
    keys = {"ruled_table_rows": [1, 2], "page_header_patterns": [r"\d"]}
    assert bodies(content, **keys) == ["First:\n\nA $1\nB $2\n\nThe end.\n\nC $3\nD $4"]
    # The first page isn't named, so nothing changes there.
    named = [{"page": 2, "last_row": "D $4", "after": "2", "before": "The end."}]
    assert bodies(content, **keys, place_ruled_tables=named) == [
        "First:\n\nA $1\nB $2\nC $3\nD $4\n\nThe end."
    ]


def two_pages() -> tuple[bytes, dict[str, Any]]:
    """Two pages that draw their table last, and the keys that put both in their places."""
    document = fitz.open()
    drawn_last("1. One", SHORT, "First end.", document=document)
    content = drawn_last("2. Two", OTHER, "Second end.", document=document)
    entries = [
        {"page": 1, "last_row": "B $2", "after": "1. One", "before": "First end."},
        {"page": 2, "last_row": "D $4", "after": "2. Two", "before": "Second end."},
    ]
    return content, {"ruled_table_rows": [1, 2], "place_ruled_tables": entries}


def test_each_named_page_gets_its_own_tables() -> None:
    content, keys = two_pages()
    assert bodies(content, ruled_table_rows=[1, 2]) == [
        "First end.\n\nA $1\nB $2",
        "Second end.\n\nC $3\nD $4",
    ]
    assert bodies(content, **keys) == [
        "A $1\nB $2\n\nFirst end.",
        "C $3\nD $4\n\nSecond end.",
    ]
    with pytest.raises(ValueError, match="a page of ruled_table_rows, .*'last_row': 'D .4'"):
        bodies(content, **keys | {"ruled_table_rows": [1]})


def test_a_table_that_changes_the_lines_after_it_stops_the_extraction() -> None:
    document = fitz.open()
    lines = ("1. Eligibility Notices", "Rates.", "1. Eligibility")
    drawn_last(*lines, SHORT, document=document)
    page = document.new_page()
    page.insert_text((LEFT, 60), "No", fontsize=9)
    page.insert_text((LEFT, 80), "benefits may be paid.", fontsize=9)
    content = bytes(document.tobytes())
    assert bodies(content, ruled_table_rows=[1]) == [
        "Rates.\n\nA $1\nB $2\n\nNo benefits may be paid."
    ]
    # Between these lines, "No" would be read as the rest of the repeated title.
    with pytest.raises(ValueError, match=r"instead of \('No', 2\)$"):
        bodies(content, **places((SHORT, "Rates.", "1. Eligibility")))


def test_a_table_that_makes_a_page_number_a_section_stops_the_extraction() -> None:
    document = fitz.open()
    drawn_last("1", "One", "First:", SHORT, document=document)
    drawn_last("Gazette", OTHER, "2", document=document)
    content = drawn_last("Gazette", "3", "The end.", document=document)
    keys = {
        "section_heading_pattern": r"^(?P<label>\d+)(?P<heading>)$",
        "page_header_patterns": ["Gazette", r"\d+"],
        "ruled_table_rows": [1, 2],
    }
    assert blocks(content, **keys) == [("1", "One First:\n\nA $1\nB $2\nC $3\nD $4\n\nThe end.")]
    # Below the table, the page number is no part of the running header any more.
    named = [{"page": 2, "last_row": "D $4", "after": "Gazette", "before": "2"}]
    with pytest.raises(ValueError, match=r"\('section 2', 2\) instead of"):
        bodies(content, **keys, place_ruled_tables=named)


def test_a_table_row_that_only_one_reading_has_stops_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    table(page, 80, SHORT)
    page.insert_text((LEFT, 190), "Then:", fontsize=9)
    page.insert_text((LEFT, 310), "The end.", fontsize=9)
    table(page, 210, OTHER)
    # Drawn last, the second table stands behind the mark that ends the text.
    window = {"start_page": 1, "end_page": 1, "stop_at_pattern": "^The end"}
    keys = places((SHORT, "1. One", "Then:"), (OTHER, "Then:", "The end."))
    content = bytes(document.tobytes())
    assert bodies(content, **keys)
    with pytest.raises(ValueError, match=r"\('C \$3', 1\) instead of None$"):
        bodies(content, **keys, page_windows=[window])


def test_an_error_of_the_second_reading_says_where_it_comes_from() -> None:
    document = fitz.open()
    drawn_last("1", "One", "First:", SHORT, "2", document=document)
    content = drawn_last("Two", "The end.", document=document)
    keys = {
        "section_heading_pattern": r"^(?P<label>\d+)(?P<heading>)$",
        "label_only_heading_pattern": "^(One|Two)$",
        "label_only_requires_heading": True,
    }
    # Behind the last line, the table stands between the section's number and its title.
    match = "^in the second reading, without place_ruled_tables: PDF page 1: .*'2' needs its head"
    with pytest.raises(ValueError, match=match):
        bodies(content, **keys, **places((SHORT, "First:", "2")))


def test_a_table_inside_a_cell_stops_the_extraction() -> None:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((LEFT, 60), "1. One", fontsize=9)
    page.insert_text((LEFT, 260), "The end.", fontsize=9)
    for rect in [
        (72, 80, 272, 160),
        (272, 80, 372, 160),
        (72, 160, 272, 200),
        (272, 160, 372, 200),
    ]:
        page.draw_rect(fitz.Rect(rect), width=0.5)
    for x, y, text in [
        (90, 104, "Adult"),
        (170, 104, "Full"),
        (90, 134, "Child"),
        (170, 134, "Half"),
    ]:
        page.draw_rect(fitz.Rect(x - 4, y - 14, x + 76, y + 16), width=0.5)
        page.insert_text((x, y), text, fontsize=9)
    page.insert_text((80, 180), "Other", fontsize=9)
    page.insert_text((280, 180), "$12", fontsize=9)
    content = bytes(document.tobytes())
    assert bodies(content, ruled_table_rows=[1]) == ["The end.\n\nAdult Full Child Half\nOther $12"]
    with pytest.raises(
        ValueError, match="page 1: .*a row of its own in each table, but 1 of the 2"
    ):
        bodies(content, **places(([["Other", "$12"]], "1. One", "The end.")))


@pytest.mark.parametrize(
    ("lines", "message"),
    [
        (("First", "Second:"), "stands on the page once, not 0 times: 'First'"),
        (("First:", "second:"), "stands on the page once, not 0 times: 'second:'"),
        (("Twice.", "First:"), "stands on the page once, not 2 times: 'Twice.'"),
        (("Second:", "Twice."), "stands on the page once, not 2 times: 'Twice.'"),
        # A table row is no line of text.
        (("A $1", "Second:"), r"stands on the page once, not 0 times: 'A \$1'"),
        # Another line stands between the two, or they stand the other way round.
        (("1. One", "Second:"), "follow one another: '1. One', 'Second:'"),
        (("Second:", "First:"), "follow one another: 'Second:', 'First:'"),
        (("First:", "First:"), "follow one another: 'First:', 'First:'"),
        # The line isn't the last one of the page.
        (("First:", None), "follow one another: 'First:', None"),
    ],
)
def test_two_lines_that_do_not_stand_so_on_the_page_stop_the_extraction(
    lines: tuple[str, str | None], message: str
) -> None:
    content = drawn_last("1. One", "Twice.", "First:", SHORT, "Second:", "Twice.")
    assert bodies(content, **places((SHORT, "First:", "Second:")))
    with pytest.raises(ValueError, match=f"PDF page 1: place_ruled_tables needs .*{message}$"):
        bodies(content, **places((SHORT, *lines)))


@pytest.mark.parametrize(
    "rows",
    [
        # A table without an entry, and an entry without a table.
        ["B $2"],
        ["D $4"],
        ["B $2", "D $4", "D $4"],
        # Two entries exchanged, one character that differs, and the first row.
        ["D $4", "B $2"],
        ["B $2", "D $4."],
        ["b $2", "D $4"],
        ["A $1", "D $4"],
    ],
)
def test_each_table_of_a_named_page_has_its_entry(rows: list[str]) -> None:
    content = drawn_last("1. One", SHORT, "Then:", OTHER, "The end.")
    lines = [("1. One", "Then:"), ("Then:", "The end."), ("Then:", "The end.")]
    entries = [
        {"page": 1, "last_row": row, "after": after, "before": before}
        for row, (after, before) in zip(rows, lines, strict=False)
    ]
    match = f"page 1: .*names tables that end with {rows!r}, but .* end with ['B $2', 'D $4']"
    with pytest.raises(ValueError, match=re.escape(match).replace(re.escape(".*"), ".*") + "$"):
        bodies(content, ruled_table_rows=[1], place_ruled_tables=entries)


def test_two_tables_that_end_alike_stop_the_extraction() -> None:
    other = [["C", "$3"], SHORT[-1]]
    content = drawn_last("1. One", SHORT, "Then:", other, "The end.")
    entries = places((SHORT, "1. One", "Then:"), (other, "Then:", "The end."))
    with pytest.raises(ValueError, match=r"page 1: .*with the same row: \['B \$2', 'B \$2'\]$"):
        bodies(content, **entries)


def test_two_tables_may_begin_alike() -> None:
    other = [SHORT[0], ["D", "$4"]]
    content = drawn_last("1. One", SHORT, "Then:", other, "The end.")
    entries = places((SHORT, "1. One", "Then:"), (other, "Then:", "The end."))
    assert bodies(content, **entries) == ["A $1\nB $2\n\nThen:\n\nA $1\nD $4\n\nThe end."]


def test_a_named_page_without_a_table_keeps_the_message_of_ruled_table_rows() -> None:
    with pytest.raises(ValueError, match=r"names pages that gave no table row: \[1\]"):
        bodies(pdf(["1. One", "No table."]), **places((SHORT, "1. One", "No table.")))


@pytest.mark.parametrize(
    "value", [None, True, [], {}, places((SHORT, "1. One", None))["place_ruled_tables"][0], "1"]
)
def test_place_ruled_tables_is_a_list_of_entries(value: object) -> None:
    content = drawn_last("1. One", SHORT, "The end.")
    with pytest.raises(ValueError, match="must be a list with an entry for each table"):
        bodies(content, ruled_table_rows=[1], place_ruled_tables=value)


@pytest.mark.parametrize(
    "change",
    [
        {"page": 2},
        {"page": True},
        {"page": "1"},
        {"page": None},
        {"last_row": None},
        {"last_row": 1},
        {"after": None},
        {"after": 1},
        {"before": 1},
        {"table": 1},
        {"page": ...},
        {"last_row": ...},
        {"after": ...},
        {"before": ...},
    ],
)
def test_an_entry_has_a_page_with_tables_and_two_lines(change: dict[str, object]) -> None:
    content = drawn_last("1. One", SHORT, "The end.")
    (entry,) = places((SHORT, "1. One", "The end."))["place_ruled_tables"]
    entry = entry | change
    entry = {key: value for key, value in entry.items() if value is not ...}
    with pytest.raises(ValueError, match="an entry of place_ruled_tables needs a page of"):
        bodies(content, ruled_table_rows=[1], place_ruled_tables=[entry])


@pytest.mark.parametrize("entry", [None, [1, "B $2", "1. One", "The end."], "1. One"])
def test_an_entry_is_a_mapping(entry: object) -> None:
    with pytest.raises(ValueError, match="an entry of place_ruled_tables needs a page of"):
        bodies(
            drawn_last("1. One", SHORT, "The end."),
            ruled_table_rows=[1],
            place_ruled_tables=[entry],
        )


@pytest.mark.parametrize("value", [None, places((SHORT, "1. One", None))["place_ruled_tables"]])
# Every PDF gets an identifier by chance, so its bytes can't be the name of a test.
@pytest.mark.parametrize(
    ("content", "kind"),
    [(pdf(["1. One"]), "pdf"), (b"<p>One</p>", "html")],
    ids=["pdf", "html"],
)
def test_place_ruled_tables_needs_ruled_table_rows(
    value: object, content: bytes, kind: str
) -> None:
    extraction = {"place_ruled_tables": value} | (SECTIONS if kind == "pdf" else {})
    with pytest.raises(ValueError, match="place_ruled_tables needs ruled_table_rows"):
        _extract_blocks(content, kind, source_url="", title="", extraction=extraction)


@pytest.mark.parametrize("pages", [True, 1, "1", [], [0]])
def test_wrong_pages_of_ruled_table_rows_are_named_first(pages: object) -> None:
    keys = places((SHORT, "1. One", "The end.")) | {"ruled_table_rows": pages}
    with pytest.raises(ValueError, match="ruled_table_rows must be a list of different page numb"):
        bodies(drawn_last("1. One", SHORT, "The end."), **keys)
