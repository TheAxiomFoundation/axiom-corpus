"""Dotted subdivisions of labeled PDF sections (#601)."""

import fitz
import pytest

from axiom_corpus.corpus.documents import _extract_blocks

# Lines of MPP 49-025 as pages 19 to 22 of the publisher's CAPI regulations print them.
# Each page repeats the section's number and title.
PAGES = [
    [
        "49-025",
        "AGE AND DISABILITY",
        ".1",
        "To be eligible for CAPI as an aged individual, a person must be 65",
        "years of age or older.",
        ".11",
        "An applicant must submit evidence of his or her date of birth in",
        "accordance with federal regulations.",
        ".111 An applicant whose age is a condition of eligibility must submit a",
        "public record of birth.",
    ],
    [
        "49-025",
        "AGE AND DISABILITY",
        ".2",
        "To be eligible for CAPI as a blind individual, a person must meet the",
        "requirements specified in 20 CFR 416.981 et seq.",
        "49-030",
        "INELIGIBILITY FOR SSI/SSP",
        ".1",
        "The applicant must be ineligible for SSI/SSP.",
    ],
]
EXTRACTION = {
    "segmentation": "labeled_sections",
    "section_label_pattern": "^(?P<label>49-[0-9]{3})$",
    "label_only_heading_pattern": "^[A-Z /]+$",
}
DOTTED = {**EXTRACTION, "section_subdivisions": "dotted"}


def _blocks(pages, extraction, source_format="pdf"):
    document = fitz.open()
    for lines in pages:
        page = document.new_page()
        for index, line in enumerate(lines):
            page.insert_text((72, 72 + 14 * index), line)
    return _extract_blocks(
        document.tobytes(), source_format, source_url="", title=None, extraction=extraction
    )


def test_each_subdivision_gets_a_row_below_its_parent() -> None:
    plain = _blocks(PAGES, EXTRACTION)
    blocks = _blocks(PAGES, DOTTED)
    # The sections keep their whole text, their order and their labels.
    assert blocks[: len(plain)] == plain
    assert [block.metadata["citation_suffix"] for block in plain] == ["49-025", "49-030"]
    assert [block.ordinal for block in blocks] == list(range(1, 8))
    found = {
        block.metadata["citation_suffix"]: (block.heading, block.body, block.metadata["page_start"])
        for block in blocks[len(plain) :]
    }
    assert list(found) == ["49-025/1", "49-025/1/11", "49-025/1/11/111", "49-025/2", "49-030/1"]
    assert found["49-025/1"] == (
        "49-025.1",
        "To be eligible for CAPI as an aged individual, a person must be 65 years of age or older.",
        1,
    )
    assert found["49-025/1/11/111"][:2] == (
        "49-025.111",
        "An applicant whose age is a condition of eligibility must submit a public record of birth.",
    )
    assert found["49-025/2"][2] == 2


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (".3 Applies.", r"prints \.3 after \.1"),
        (".111 Applies.", r"prints \.111 after \.1"),
        (".1 Through .4.", r"prints \.1 after \.1"),
        (".10 Applies.", "unclear subdivision number"),
        (".2(a) Applies.", "unclear subdivision number"),
        # These could come next, but continue a sentence or a reference.
        (".2 applies to the sponsor also.", "unclear subdivision number"),
        (".2", "after a reference: 'As specified in Section 49-020'"),
        (".2 .21 Must apply.", "unclear subdivision number"),
    ],
)
def test_a_number_that_cannot_come_next_stops_the_run(line: str, message: str) -> None:
    pages = [["49-025", "AGE AND DISABILITY", ".1", "As specified in Section 49-020", line]]
    with pytest.raises(ValueError, match=message):
        _blocks(pages, DOTTED)
    assert len(_blocks(pages, EXTRACTION)) == 1


def test_a_handbook_marker_goes_with_the_text_it_opens() -> None:
    # MPP 49-010.14 and .141.
    pages = [
        [
            "49-010",
            "ELIGIBILITY",
            ".1",
            "HANDBOOK BEGINS HERE",
            ".11 Example.",
            "HANDBOOK ENDS HERE",
        ]
    ]
    bodies = [block.body for block in _blocks(pages, DOTTED)[1:]]
    assert bodies == ["", "HANDBOOK BEGINS HERE Example. HANDBOOK ENDS HERE"]


def test_a_number_that_the_heading_took_stops_the_run() -> None:
    pages = [["49-025 AGE", ".1 GENERAL", "A person must be 65."]]
    pattern = {"section_label_pattern": "^(?P<label>49-[0-9]{3}) (?P<heading>.*)$"}
    with pytest.raises(ValueError, match="heading holds a subdivision"):
        _blocks(pages, {**DOTTED, **pattern})


def test_the_option_is_refused_where_it_would_do_nothing() -> None:
    with pytest.raises(ValueError, match="must be 'dotted'"):
        _blocks(PAGES, {**EXTRACTION, "section_subdivisions": True})
    for extraction, source_format in (
        ({"segmentation": "single_block", "section_subdivisions": "dotted"}, "pdf"),
        ({"section_subdivisions": "dotted"}, "html"),
    ):
        with pytest.raises(ValueError, match="supports only PDF labeled_sections"):
            _blocks(PAGES, extraction, source_format)
