"""The ``dated_sections`` PDF segmentation.

A manual such as the Arkansas SNAP Certification Manual opens each section
with a numbered heading and, under it, a revision line (``SNAP Manual
07/01/01``). The same numbered lines print at the top of each page as
breadcrumbs, so a numbered line opens a section only when a date line follows
it (or, with ``section_outline_labels``, when the PDF outline lists it).
"""

from __future__ import annotations

from typing import Any

import fitz  # type: ignore[import-untyped]
import pytest

from axiom_corpus.corpus import documents as documents_module

HEADER = "MANUAL - SECTION 1000"
CONFIG: dict[str, Any] = {
    "segmentation": "dated_sections",
    "page_header_patterns": [r"MANUAL - SECTIONS? .*"],
    "section_label_line_pattern": r"(?P<label>\d{3,5}(?:\.\d+)*)\s*(?P<heading>[A-Z(0-9].*)?",
    "section_date_line_pattern": (
        r"(?i:(?:(?P<heading>.*\S)\s+)?Manual(?:\s+\d{1,2}/\d{1,2}/\d{2,4})?)"
    ),
}


def _pdf(pages: list[list[str]], toc: list[list[Any]] | None = None) -> bytes:
    document = fitz.open()
    for lines in pages:
        page = document.new_page()
        y = 60.0
        for line in lines:
            page.insert_text((72, y), line)
            y += 16
    if toc:
        document.set_toc(toc)
    content = document.tobytes()
    document.close()
    return content


def _cut(content: bytes, **extra: Any) -> list[tuple[str, str, dict[str, Any]]]:
    blocks = documents_module._extract_pdf_blocks(content, extraction={**CONFIG, **extra})
    assert all(block.kind == "section" for block in blocks)
    assert [block.ordinal for block in blocks] == list(range(1, len(blocks) + 1))
    return [(block.heading, block.body, block.metadata) for block in blocks]


def test_a_numbered_line_opens_a_section_only_when_a_date_line_follows() -> None:
    content = _pdf(
        [
            [HEADER, "1100 Eligibility", "1110 Summary", "Manual 10/01/97", "Text one.", "Text two."],
            [HEADER, "1100 Eligibility", "1110 Summary", "Text three.", "1120 Residency",
             "Manual 02/01/20", "Text four."],
        ]
    )

    sections = _cut(content)

    assert [heading for heading, _body, _meta in sections] == ["1110 Summary", "1120 Residency"]
    heading, body, meta = sections[0]
    # The date line stays as the first line of the text; the page-top
    # breadcrumbs on page 2 are not text but context.
    assert body == "Manual 10/01/97 Text one. Text two. Text three."
    assert meta == {
        "citation_suffix": "1110",
        "section_label": "1110",
        "page_start": 1,
        "page_end": 2,
        "section_date_line": "Manual 10/01/97",
        "context_headings": ["1100 Eligibility"],
    }
    assert sections[1][1] == "Manual 02/01/20 Text four."


def test_a_wrapped_heading_and_a_heading_ending_on_the_date_line_are_joined() -> None:
    content = _pdf(
        [
            [HEADER, "1623.3 Disqualification for Non-Cooperation with OCSE (Office", "Enforcement)",
             "Manual 03/27/23", "Text a.", "5662.2 Income That Increases or Decreases",
             "Substantially Manual 01/01/00", "Text b."],
        ]
    )

    sections = _cut(content)

    assert [(heading, meta["section_date_line"]) for heading, _body, meta in sections] == [
        ("1623.3 Disqualification for Non-Cooperation with OCSE (Office Enforcement)",
         "Manual 03/27/23"),
        ("5662.2 Income That Increases or Decreases Substantially", "Manual 01/01/00"),
    ]
    assert sections[1][1] == "Manual 01/01/00 Text b."


def test_a_dated_sub_heading_without_a_number_stays_in_its_section() -> None:
    content = _pdf(
        [[HEADER, "6524 Prescription Costs", "Manual 01/01/21", "Text a.", "Medicare-Part D",
          "Manual 01/01/21", "Text b."]]
    )

    sections = _cut(content)

    assert len(sections) == 1
    assert sections[0][1] == "Manual 01/01/21 Text a. Medicare-Part D Manual 01/01/21 Text b."


def test_parent_headings_before_a_section_are_context_not_text() -> None:
    content = _pdf(
        [[HEADER, "1110 Summary", "Manual 10/01/97", "Text a.", "1200 Eligibility Factors",
          "1210 Residency", "Manual 02/01/20", "Text b."]]
    )

    sections = _cut(content)

    assert sections[0][1] == "Manual 10/01/97 Text a."
    assert sections[1][2]["context_headings"] == ["1200 Eligibility Factors"]


def test_the_outline_opens_a_section_that_prints_no_date_line() -> None:
    pages = [
        [HEADER, "4900 Resources", "Manual 01/01/20", "Text a.", "4910 Jointly Owned Resources",
         "Text b.", "4920 Other", "Manual 01/01/20", "Text c."],
    ]
    toc = [[1, "4900 Resources", 1], [2, "4910 Jointly Owned Resources", 1], [2, "4920 Other", 1]]

    without_outline = _cut(_pdf(pages, toc))
    with_outline = _cut(_pdf(pages, toc), section_outline_labels=True)

    assert [heading for heading, _b, _m in without_outline] == ["4900 Resources", "4920 Other"]
    assert without_outline[0][1] == "Manual 01/01/20 Text a. 4910 Jointly Owned Resources Text b."
    assert [(heading, body) for heading, body, _m in with_outline] == [
        ("4900 Resources", "Manual 01/01/20 Text a."),
        ("4910 Jointly Owned Resources", "Text b."),
        ("4920 Other", "Manual 01/01/20 Text c."),
    ]
    assert "section_date_line" not in with_outline[1][2]


def test_the_outline_does_not_open_a_section_at_a_page_top_breadcrumb() -> None:
    pages = [
        [HEADER, "4900 Resources", "Manual 01/01/20", "Text a."],
        [HEADER, "4900 Resources", "Text b."],
    ]
    toc = [[1, "4900 Resources", 1]]

    sections = _cut(_pdf(pages, toc), section_outline_labels=True)

    assert [(heading, body) for heading, body, _m in sections] == [
        ("4900 Resources", "Manual 01/01/20 Text a. Text b.")
    ]


def test_a_heading_printed_again_under_the_breadcrumbs_opens_its_section() -> None:
    # The page's breadcrumbs name the section that starts on it; the heading
    # under them repeats a breadcrumb label and prints no date line.
    pages = [
        [HEADER, "7100 Eligibility", "Manual 10/01/03", "Text a."],
        [HEADER, "7200 Factors", "7210 Residency", "7200 Factors", "Text b.",
         "7210 Residency", "Manual 10/01/03", "Text c."],
    ]
    toc = [[1, "7100 Eligibility", 1], [1, "7200 Factors", 2], [1, "7210 Residency", 2]]

    sections = _cut(_pdf(pages, toc), section_outline_labels=True)

    assert [(heading, body) for heading, body, _m in sections] == [
        ("7100 Eligibility", "Manual 10/01/03 Text a."),
        ("7200 Factors", "Text b."),
        ("7210 Residency", "Manual 10/01/03 Text c."),
    ]


def test_a_label_must_not_lend_its_digits_to_the_heading() -> None:
    # Body text that continues at a page top with a cross-reference such as
    # "4602." is not a breadcrumb: the label pattern must not read it as
    # label 460 with heading "2.".
    pattern = r"(?P<label>\d{3,5}(?:\.\d+)*)(?![\d.])\s*(?P<heading>[A-Z(0-9].*)?"
    pages = [
        [HEADER, "4420 Vehicles", "Manual 01/01/20", "Text a. See SNAP"],
        [HEADER, "4420 Vehicles", "4602.", "4430 Other", "Manual 01/01/20", "Text b."],
    ]

    loose = _cut(_pdf(pages))
    strict = _cut(_pdf(pages), section_label_line_pattern=pattern)

    assert loose[0][1] == "Manual 01/01/20 Text a. See SNAP"
    assert strict[0][1] == "Manual 01/01/20 Text a. See SNAP 4602."
    assert [heading for heading, _b, _m in strict] == ["4420 Vehicles", "4430 Other"]


def test_a_label_that_opens_two_sections_is_refused() -> None:
    content = _pdf(
        [[HEADER, "1110 Summary", "Manual 10/01/97", "Text a.", "1110 Summary again",
          "Manual 10/01/97", "Text b."]]
    )

    with pytest.raises(ValueError, match=r"a label opens more than one section: 1110 \(PDF pages 1 and 1\)"):
        _cut(content)


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ({"section_label_line_pattern": None}, "requires section_label_line_pattern"),
        ({"section_date_line_pattern": ""}, "requires section_date_line_pattern"),
        ({"section_label_line_pattern": r"\d+ .*"}, "must name a 'label' group"),
        ({"section_outline_labels": "yes"}, "section_outline_labels must be true or false"),
    ],
)
def test_bad_configuration_is_refused(extra: dict[str, Any], message: str) -> None:
    content = _pdf([[HEADER, "1110 Summary", "Manual 10/01/97", "Text."]])

    with pytest.raises(ValueError, match=message):
        documents_module._extract_pdf_blocks(content, extraction={**CONFIG, **extra})


def test_a_pdf_with_no_date_line_is_refused() -> None:
    content = _pdf([[HEADER, "1110 Summary", "Text."]])

    with pytest.raises(ValueError, match="found no section date line"):
        _cut(content)
