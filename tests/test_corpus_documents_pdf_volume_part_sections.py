"""The ``volume_part_sections`` PDF segmentation.

A manual such as the Virginia SNAP Full Manual prints a running header that
names the Part and the page (``10/24 VOLUME V, PART VII, PAGE 3``). Inside a
Part, a section opens with a label at the left margin (``A.``) and its title
indented beside it; a subsection does the same with a number (``3.``).
"""

from __future__ import annotations

from typing import Any

import fitz  # type: ignore[import-untyped]
import pytest

from axiom_corpus.corpus import documents as documents_module

CONFIG: dict[str, Any] = {
    "segmentation": "volume_part_sections",
    "part_header_pattern": (
        r"(?i:AGENCY\s+DEPARTMENT\W*\s+(?P<title>.*?)\s*(?P<date>\d{1,2}/\d{2})\s+"
        r"VOLUME\s+V,\s*(?:PART\s+(?P<part>[IVXL]+)\s*(?:,\s*APPENDIX\s+"
        r"(?P<appendix>[IVXL]+)\s*)?,?\s*)?PAGE\s+(?P<page>[0-9]+[a-z]?|[ivxl]+))"
    ),
    "drop_line_patterns": [r"^TRANSMITTAL\s*#\s*\d+$"],
    "section_levels": [
        {"label_pattern": r"(?P<label>[A-Z])\.", "title_upper": True},
        {"label_pattern": r"(?P<label>\d{1,2})\.", "title_max_chars": 70},
    ],
}

Line = str | tuple[float, str]


def _header(title: str, where: str, date: str = "10/24") -> list[Line]:
    return ["AGENCY DEPARTMENT", title, f"{date} VOLUME V, {where}"]


def _pdf(pages: list[list[Line]]) -> bytes:
    document = fitz.open()
    for lines in pages:
        page = document.new_page()
        y = 60.0
        for line in lines:
            x, text = (72.0, line) if isinstance(line, str) else line
            page.insert_text((x, y), text, fontsize=10)
            y += 14
    content = document.tobytes()
    document.close()
    return content


def _cut(content: bytes, **extra: Any) -> dict[str, tuple[str, str | None, dict[str, Any]]]:
    blocks = documents_module._extract_pdf_blocks(content, extraction={**CONFIG, **extra})
    assert [block.ordinal for block in blocks] == list(range(1, len(blocks) + 1))
    return {
        block.metadata["citation_suffix"]: (block.heading, block.body, block.metadata)
        for block in blocks
    }


def _label(label: str, title: str, *, left: float = 72.0, indent: float = 36.0) -> list[Line]:
    return [(left, label), (left + indent, title)]


def test_parts_sections_and_subsections_cut_across_pages() -> None:
    content = _pdf(
        [
            [*_header("DEFINITIONS", "PAGE 1"), "Household means a group.", "TRANSMITTAL #35"],
            [
                *_header("TABLE OF CONTENTS", "PART I, PAGE i"),
                "PART I",
                "INTRODUCTION",
                *_label("A.", "PURPOSE"),
                *_label("B.", "HISTORY"),
            ],
            [
                *_header("INTRODUCTION", "PART I, PAGE 1"),
                *_label("A.", "PURPOSE OF THE PROGRAM"),
                "The program reduces hunger.",
                *_label("B.", "HISTORY"),
                "Intro to history.",
                *_label("1.", "Early Years"),
                (108, "The program started in four localities."),
                "TRANSMITTAL #35",
            ],
            [
                *_header("INTRODUCTION", "PART I, PAGE 2", date="10/25"),
                (108, "It grew by 1974."),
                *_label("2.", "Later Years"),
                (108, "It became national."),
                "TRANSMITTAL #35",
            ],
        ]
    )

    units = _cut(content)

    assert list(units) == [
        "definitions",
        "part-i",
        "part-i/a",
        "part-i/b",
        "part-i/b/1",
        "part-i/b/2",
    ]
    assert units["definitions"][1] == "Household means a group."
    assert units["definitions"][2]["unit_kind"] == "front_matter"
    heading, body, meta = units["part-i"]
    assert heading == "PART I INTRODUCTION"
    assert meta["unit_kind"] == "contents"
    assert body == "PART I INTRODUCTION A. PURPOSE B. HISTORY"
    assert units["part-i/a"][:2] == ("A. PURPOSE OF THE PROGRAM", "The program reduces hunger.")
    assert units["part-i/b"][1] == "Intro to history."
    # The text runs over the page break; the header and the footer are left out.
    heading, body, meta = units["part-i/b/1"]
    assert heading == "1. Early Years"
    assert body == "The program started in four localities. It grew by 1974."
    assert meta == {
        "citation_suffix": "part-i/b/1",
        "unit_kind": "section",
        "section_label": "1",
        "page_start": 3,
        "page_end": 4,
        "printed_dates": ["10/24", "10/25"],
    }
    assert units["part-i/b/2"][1] == "It became national."


def test_list_items_and_wrapped_lines_are_not_subsections() -> None:
    content = _pdf(
        [
            [
                *_header("INCOME", "PART II, PAGE 1"),
                *_label("A.", "INCOME TYPES"),
                "Count these:",
                # A short list item followed at once by the next label.
                *_label("1.", "Wages"),
                *_label("2.", "Salaries"),
                # A wrapped sentence: the next line goes on in lower case.
                *_label("3.", "Payments made to the household under a"),
                (108, "program of assistance."),
                # An open parenthesis goes on to the next line.
                *_label("4.", "Benefits (7 CFR 273.9(b)"),
                (108, "Other text."),
            ],
        ]
    )

    units = _cut(content)

    assert list(units) == ["part-ii", "part-ii/a"]
    assert units["part-ii/a"][1] == (
        "Count these: 1. Wages 2. Salaries 3. Payments made to the household under a "
        "program of assistance. 4. Benefits (7 CFR 273.9(b) Other text."
    )


def test_a_contents_page_limits_letters_and_admits_its_listed_titles() -> None:
    content = _pdf(
        [
            [
                *_header("TABLE OF CONTENTS", "PART III, PAGE i"),
                "PART III",
                "QUALITY CONTROL",
                *_label("A.", "Overview"),
                *_label("1.", "Disqualified Individuals"),
            ],
            [
                *_header("QUALITY CONTROL", "PART III, PAGE 1"),
                # Not in capitals, but the contents page lists it.
                *_label("A.", "Overview"),
                "Reviews are done.",
                # Printed without its period; listed with this title.
                (72, "1"),
                (108, "Disqualified Individuals"),
                (108, "This applies to them."),
                # Not listed: stays in the text.
                *_label("C.", "NOT A SECTION"),
                "More text.",
            ],
        ]
    )

    units = _cut(content)

    assert list(units) == ["part-iii", "part-iii/a", "part-iii/a/1"]
    assert units["part-iii/a"][0] == "A. Overview"
    assert units["part-iii/a/1"][1] == "This applies to them. C. NOT A SECTION More text."


def test_an_indented_subsection_keeps_its_relative_indent() -> None:
    content = _pdf(
        [
            [
                *_header("HOUSEHOLD", "PART IV, PAGE 1"),
                *_label("A.", "HEAD OF HOUSEHOLD"),
                "Text.",
                *_label("1.", "Household Designation", left=108),
                (144, "The household may choose."),
            ],
        ]
    )

    units = _cut(
        content,
        section_levels=[
            {"label_pattern": r"(?P<label>[A-Z])\.", "title_upper": True},
            {"label_pattern": r"(?P<label>\d{1,2})\.", "label_max_left": 115},
        ],
    )

    assert units["part-iv/a/1"][:2] == ("1. Household Designation", "The household may choose.")


def test_appendices_tables_and_a_header_below_body_text() -> None:
    content = _pdf(
        [
            [*_header("CHANGES", "PART V, APPENDIX I, PAGE 1"), "Appendix one text."],
            ["Part V Appendix II Planning Guide", "Planning text."],
            ["More planning text."],
            [
                *_header("ALLOTMENTS", "PART VI, PAGE 1"),
                *_label("A.", "CALCULATING"),
                "Use the tables.",
            ],
            ["Net income 0-3 298"],
            ["Net income 4-6 296"],
            # The text stream gives the header after a body line.
            ["Body before header.", *_header("ALLOTMENTS", "PART VII, PAGE 1"), "Body after."],
        ]
    )

    units = _cut(
        content,
        appendix_start_pattern=r"(?i:(?:part\s+[ivxl]+\s+)?appendix\s+(?P<appendix>[ivxl]+)\b.*)",
        table_page_parts={"VI": "B"},
    )

    assert units["part-v/appendix-i"][1] == "Appendix one text."
    assert units["part-v/appendix-ii"][1] == (
        "Part V Appendix II Planning Guide Planning text. More planning text."
    )
    assert units["part-vi/a"][1] == "Use the tables."
    assert units["part-vi/b"][2]["unit_kind"] == "container"
    assert units["part-vi/b"][1] is None
    assert units["part-vi/b/table-page-1"][1] == "Net income 0-3 298"
    assert units["part-vi/b/table-page-2"][2]["unit_kind"] == "table"
    assert units["part-vii"][1] == "Body before header. Body after."


def test_forms_follow_the_contents_page_ranges_and_printed_numbers() -> None:
    content = _pdf(
        [
            [
                *_header("TABLE OF CONTENTS", "PART IX, PAGE i"),
                "PART IX",
                "FORMS",
                "032-03-0001-01-eng",
                "APPLICATION",
                "1-2",
                "032-03-0002-01-eng",
                "NOTICE OF",
                "ACTION",
                "3",
            ],
            ["Application form 032-03-0001-01 eng", "Name ____"],
            [*_header("APPLICATION", "PART IX, PAGE 2"), "Instructions for the application."],
            ["Notice page with no number"],
        ]
    )

    units = _cut(
        content,
        form_parts=["IX"],
        form_number_pattern=r"(?P<number>032-\d\d-[0-9A-Z]{3,5}-\d\d)-eng",
    )

    first = units["part-ix/form-032-03-0001-01"]
    assert first[0] == "032-03-0001-01 APPLICATION"
    assert (
        first[1]
        == "Application form 032-03-0001-01 eng Name ____ Instructions for the application."
    )
    assert first[2]["unit_kind"] == "form"
    # A header page at the end of a form's range closes it: the next page opens the next form.
    assert units["part-ix/form-032-03-0002-01"][:2] == (
        "032-03-0002-01 NOTICE OF ACTION",
        "Notice page with no number",
    )


def test_form_pages_overrides_a_wrong_printed_page_number() -> None:
    contents: list[Line] = [
        *_header("TABLE OF CONTENTS", "PART IX, PAGE i"),
        "032-03-0001-01-eng",
        "APPLICATION",
        "1-2",
        "032-03-0002-01-eng",
        "NOTICE",
        "3-4",
    ]
    content = _pdf(
        [
            contents,
            ["Form 032-03-0001-01 eng"],
            [*_header("APPLICATION", "PART IX, PAGE 3"), "How to use the application."],
            ["Form 032-03-0002-01 eng"],
        ]
    )
    options: dict[str, Any] = {
        "form_parts": ["IX"],
        "form_number_pattern": r"(?P<number>032-\d\d-[0-9A-Z]{3,5}-\d\d)-eng",
    }

    body = "How to use the application."
    assert str(_cut(content, **options)["part-ix/form-032-03-0002-01"][1]).startswith(body)
    units = _cut(content, form_pages={3: "032-03-0001-01"}, **options)
    assert units["part-ix/form-032-03-0001-01"][1] == f"Form 032-03-0001-01 eng {body}"
    assert units["part-ix/form-032-03-0002-01"][1] == "Form 032-03-0002-01 eng"
    with pytest.raises(ValueError, match="lists no form 032-03-0009-01"):
        _cut(content, form_pages={3: "032-03-0009-01"}, **options)


def test_a_listed_form_with_no_pages_is_an_error() -> None:
    content = _pdf(
        [
            [
                *_header("TABLE OF CONTENTS", "PART IX, PAGE i"),
                "032-03-0001-01-eng",
                "A",
                "1",
                "032-03-0002-01-eng",
                "B",
                "2",
            ],
            ["Form 032-03-0001-01 eng"],
        ]
    )

    with pytest.raises(ValueError, match="lists forms with no pages: 032-03-0002-01"):
        _cut(
            content,
            form_parts=["IX"],
            form_number_pattern=r"(?P<number>032-\d\d-[0-9A-Z]{3,5}-\d\d)-eng",
        )


def test_a_label_that_opens_two_units_is_an_error() -> None:
    content = _pdf(
        [
            [*_header("X", "PART I, PAGE 1"), *_label("A.", "ONE"), "Text."],
            [*_header("X", "PART II, PAGE 1"), "Text."],
            [*_header("X", "PART I, PAGE 2"), *_label("B.", "TWO"), "Text."],
        ]
    )

    with pytest.raises(ValueError, match="a path opens more than one unit: part-i "):
        _cut(content)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"part_header_pattern": None}, "requires part_header_pattern"),
        ({"part_header_pattern": r"VOLUME (?P<part>\w+)"}, "must name a 'page' group"),
        ({"form_parts": ["IX"]}, "form_parts requires form_number_pattern"),
        ({"page_header_patterns": ["X"]}, "page_header_patterns would be ignored"),
        (
            {"section_levels": [{"label_pattern": r"[A-Z]\."}]},
            "label_pattern must name a 'label' group",
        ),
    ],
)
def test_bad_settings_are_refused(extra: dict[str, Any], message: str) -> None:
    content = _pdf([[*_header("X", "PART I, PAGE 1"), "Text."]])

    with pytest.raises(ValueError, match=message):
        _cut(content, **extra)


def test_a_stray_mark_before_the_header_stays_in_the_header() -> None:
    content = _pdf(
        [
            [
                "8AGENCY DEPARTMENT",
                "TABLE OF CONTENTS",
                "10/24 VOLUME V, PART I, PAGE i",
                "PART I",
                "INTRO",
            ],
        ]
    )

    units = _cut(content)

    assert units["part-i"][:2] == ("PART I INTRO", "PART I INTRO")


def test_a_block_given_after_the_footer_goes_back_to_its_place() -> None:
    document = fitz.open()
    page = document.new_page()
    for y, text in [
        (60, "AGENCY DEPARTMENT"),
        (74, "INCOME"),
        (88, "10/24 VOLUME V, PART II, PAGE 1"),
        (102, "First paragraph."),
        (200, "Last paragraph."),
        (700, "TRANSMITTAL #35"),
        # The text stream gives this table after the footer; it prints between.
        (150, "Table row 1 298"),
    ]:
        page.insert_text((72, y), text, fontsize=10)
    content = document.tobytes()
    document.close()

    units = _cut(content)

    assert units["part-ii"][1] == "First paragraph. Table row 1 298 Last paragraph."


def _item(label: str, *lines: str, left: float = 108.0) -> list[Line]:
    return [(left, label), *((left + 36, line) for line in lines)]


LONG_SECTION: list[Line] = [
    *_header("INCOME", "PART II, PAGE 1"),
    *_label("A.", "GENERAL RULES"),
    *_label("1.", "Shelter Costs"),
    (108, "The household can deduct:"),
    *_item("a.", "Rent. This does not include", "Social Security tax."),
]


def test_a_long_plain_list_gives_each_item_a_unit() -> None:
    # The second page stands 14 points to the right.
    second = [
        *_header("INCOME", "PART II, PAGE 2", "1/25"),
        *_item("b.", "Taxes, if:", left=122),
        (158, "1)"),
        (194, "they are due."),
    ]
    content = _pdf([LONG_SECTION, second])

    whole = _cut(content)
    units = _cut(content, split_sections_over=50)

    assert "part-ii/a/1/a" not in whole
    assert whole["part-ii/a/1"][1] == " ".join(
        str(units[f"part-ii/a/1{item}"][1]) for item in ("", "/a", "/b")
    )
    heading, body, metadata = units["part-ii/a/1"]
    assert (heading, body) == ("1. Shelter Costs", "The household can deduct:")
    assert (metadata["page_start"], metadata["page_end"]) == (1, 1)
    assert metadata["printed_dates"] == ["10/24"]
    heading, body, metadata = units["part-ii/a/1/b"]
    assert (heading, body) == ("1. Shelter Costs: b.", "b. Taxes, if: 1) they are due.")
    assert metadata["unit_kind"] == "item"
    assert metadata["section_lead_in"] == "The household can deduct:"
    assert (metadata["page_start"], metadata["page_end"]) == (2, 2)
    assert metadata["printed_dates"] == ["1/25"]


@pytest.mark.parametrize(
    "rest",
    [
        [],
        [*_item("c.", "Taxes.")],
        [*_item("b.", "Taxes."), *_item("a.", "Another list.")],
        [*_item("b.", "Taxes."), (108, "This applies to all items.")],
        [*_item("b.", "Taxes."), (72, "This applies to all items.")],
        [*_item("b.", "Taxes."), (108, "2."), (144, "Not a letter.")],
    ],
    ids=["one item", "a gap", "a new start", "closing words", "words left of it", "a number"],
)
def test_a_long_section_that_is_not_one_plain_list_stays_whole(rest: list[Line]) -> None:
    units = _cut(_pdf([[*LONG_SECTION, *rest]]), split_sections_over=50)
    assert not [path for path in units if path.startswith("part-ii/a/1/")]


def test_a_list_of_examples_stays_whole() -> None:
    lines = [*LONG_SECTION[:-3], (220.0, "Examples"), *LONG_SECTION[-3:], *_item("b.", "Taxes.")]
    units = _cut(_pdf([lines]), split_sections_over=50)
    assert not [path for path in units if path.startswith("part-ii/a/1/")]


def test_a_short_section_keeps_its_list() -> None:
    units = _cut(_pdf([[*LONG_SECTION, *_item("b.", "Taxes.")]]), split_sections_over=5000)
    assert not [path for path in units if path.startswith("part-ii/a/1/")]


def test_the_text_on_a_titles_line_stays_in_the_body() -> None:
    contents: list[Line] = [
        *_header("INCOME", "PART II, PAGE i"),
        *_label("A.", "GENERAL RULES"),
        *_label("1.", "Medical Expenses"),
        *_label("2.", "Shared Costs - Prorated"),
    ]
    page: list[Line] = [
        *_header("INCOME", "PART II, PAGE 1"),
        *_label("A.", "GENERAL RULES"),
        *_label("1.", "Medical Expenses - Households with expenses of more than $35 a"),
        (108, "month get the deduction."),
        *_item("a.", "Billed expenses."),
        *_item("b.", "Averaged expenses."),
        *_label("2.", "Shared Costs - Prorated"),
        (108, "This section applies to shared costs."),
    ]
    units = _cut(_pdf([contents, page]), split_sections_over=50)

    lead_in = "Households with expenses of more than $35 a month get the deduction."
    assert units["part-ii/a/1"][:2] == ("1. Medical Expenses", lead_in)
    assert units["part-ii/a/1/b"][0] == "1. Medical Expenses: b."
    assert units["part-ii/a/1/b"][2]["section_lead_in"] == lead_in
    # A dash inside a title that ends on its line changes nothing.
    assert units["part-ii/a/2"][:2] == (
        "2. Shared Costs - Prorated",
        "This section applies to shared costs.",
    )


def test_a_title_in_capitals_goes_on_until_its_parenthesis_closes() -> None:
    contents: list[Line] = [
        *_header("INCOME", "PART II, PAGE i"),
        *_label("A.", "SPECIAL INCOME"),
        *_label("B.", "OTHER INCOME"),
    ]
    page: list[Line] = [
        *_header("INCOME", "PART II, PAGE 1"),
        *_label("A.", "SPECIAL INCOME (7 CFR"),
        (108, "273.10(e)(3))"),
        (108, "Some income is special."),
        *_label("B.", "OTHER INCOME (7 CFR 273.9(b)"),
        (72, "If income is left, count it."),
    ]
    units = _cut(_pdf([contents, page]))

    assert units["part-ii/a"][:2] == (
        "A. SPECIAL INCOME (7 CFR 273.10(e)(3))",
        "Some income is special.",
    )
    # A parenthesis that the manual never closes doesn't pull the text into the title.
    assert units["part-ii/b"][:2] == (
        "B. OTHER INCOME (7 CFR 273.9(b)",
        "If income is left, count it.",
    )


def test_read_titles_open_a_section_that_the_shape_rules_refuse() -> None:
    page: list[Line] = [
        *_header("INCOME", "PART II, PAGE 1"),
        *_label("A.", "GENERAL RULES"),
        *_label("1.", "Pensions"),
        (108, "Pensions count."),
        *_label("2.", "Strike Benefits"),
        *_label("3.", "Loans:"),
        (108, "Loans do not count."),
    ]
    levels = [dict(level) for level in CONFIG["section_levels"]]
    assert "part-ii/a/2" not in _cut(_pdf([page]))
    levels[1]["read_titles"] = ["Strike Benefits", "Loans:"]
    units = _cut(_pdf([page]), section_levels=levels)

    assert units["part-ii/a/1"][1] == "Pensions count."
    assert units["part-ii/a/2"][:2] == ("2. Strike Benefits", "Strike Benefits")
    assert units["part-ii/a/3"][:2] == ("3. Loans:", "Loans do not count.")


def test_a_contents_entry_can_have_its_label_and_title_in_one_line() -> None:
    contents: list[Line] = [
        *_header("CLAIMS", "PART II, PAGE i"),
        *_label("A.", "CLAIMS"),
        *_label("1.", "Collections"),
        (108, "2. Overpaid Claims"),
    ]
    page: list[Line] = [
        *_header("CLAIMS", "PART II, PAGE 1"),
        *_label("A.", "CLAIMS"),
        *_label("1.", "Collections"),
        (108, "Collect the claim."),
        *_label("2.", "Overpaid Claims"),
        (108, "Refund the household."),
    ]
    units = _cut(_pdf([contents, page]))

    assert units["part-ii/a/1"][1] == "Collect the claim."
    assert units["part-ii/a/2"][:2] == ("2. Overpaid Claims", "Refund the household.")
