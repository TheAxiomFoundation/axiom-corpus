"""``section_numbers_in_pictures``, ``lines_under_printed_heading`` and ``pages_not_read_whole``."""

from pathlib import Path
from typing import Any

import fitz
import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import (
    _extract_blocks,
    _pictured_section_numbers,
    extract_official_documents,
)

SECTIONS = {
    "segmentation": "labeled_sections",
    "section_heading_requires_bold": True,
    "section_heading_pattern": r"^(?P<label>\d+(?:\.\d+)+) (?P<heading>.+)$",
    "heading_continuation_pattern": r"^(?P<heading>(?!))$",
}


def pdf(*pages: list[tuple[Any, ...]]) -> bytes:
    """Pages of (top, text) lines, bold with a third item, and (top, None, left, height) pictures."""
    document = fitz.open()
    pixmap = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 4, 4), False)
    pixmap.clear_with(90)
    for items in pages:
        page = document.new_page()
        for top, text, *more in items:
            if text is None:
                left, height = more
                page.insert_image(
                    fitz.Rect(left, top, left + 25, top + height),
                    pixmap=pixmap,
                    keep_proportion=False,
                )
            else:
                left = more[1] if len(more) > 1 else 72
                font = "hebo" if more and more[0] else "helv"
                page.insert_text((left, top + 9), text, fontsize=10, fontname=font)
    return bytes(document.tobytes())


def blocks(content: bytes, **extraction: Any) -> list[Any]:
    return list(
        _extract_blocks(content, "pdf", source_url="", title="", extraction=SECTIONS | extraction)
    )


def texts(content: bytes, **extraction: Any) -> list[tuple[str | None, str]]:
    return [(block.heading, block.body) for block in blocks(content, **extraction)]


NUMBER = [(100, None, 72, 9), (100, "INCOME", True, 110), (130, "Count it.")]
HEADING = [(100, None, 72, 9), (100, None, 110, 9), (130, "Count it.")]
START = [(60, "1.1 SCOPE", True), (80, "This is it.")]


def test_a_number_in_a_picture_opens_its_section() -> None:
    content = pdf([*START, *NUMBER])
    assert texts(pdf(START)) == [("1.1 SCOPE", "This is it.")]
    entry = {"page": 1, "title": "INCOME", "number": "1.2"}
    found = blocks(content, section_numbers_in_pictures=[entry])
    assert [(block.heading, block.body) for block in found] == [
        ("1.1 SCOPE", "This is it."),
        ("1.2 INCOME", "Count it."),
    ]
    assert "section_number_from_picture" not in found[0].metadata
    assert found[1].metadata["section_number_from_picture"] is True


def test_a_heading_that_is_a_picture_opens_its_section() -> None:
    entry = {"page": 1, "title": "INCOME", "number": "1.2", "picture_rows": [100]}
    assert texts(pdf([*START, *HEADING]), section_numbers_in_pictures=[entry]) == [
        ("1.1 SCOPE", "This is it."),
        ("1.2 INCOME", "Count it."),
    ]


def test_a_pictured_heading_at_the_page_end_takes_the_next_page() -> None:
    entry = {"page": 1, "title": "INCOME", "number": "1.2", "picture_rows": [100]}
    content = pdf([*START, *HEADING[:2]], [(60, "Count it.")])
    assert texts(content, section_numbers_in_pictures=[entry])[1] == ("1.2 INCOME", "Count it.")


def test_two_rows_of_one_pictured_heading() -> None:
    content = pdf([*START, *HEADING[:2], (114, None, 90, 9), HEADING[2]])
    entry = {"page": 1, "title": "INCOME", "number": "1.2", "picture_rows": [100, 114]}
    assert texts(content, section_numbers_in_pictures=[entry])[1] == ("1.2 INCOME", "Count it.")
    with pytest.raises(ValueError, match=r"stand at \[100, 114\], the list names \[100\]"):
        blocks(content, section_numbers_in_pictures=[entry | {"picture_rows": [100]}])


@pytest.mark.parametrize(
    ("page", "entry", "message"),
    [
        (NUMBER, {"title": "OTHER"}, "titles with a picture before them are"),
        ([(100, "INCOME", True)], {}, "titles with a picture before them are"),
        (NUMBER, {"page": 7}, "names pages that gave no line"),
        (HEADING, {}, "titles with a picture before them are"),
        (HEADING, {"picture_rows": [101]}, "rows of pictures without text stand at"),
        ([*NUMBER, (200, "INCOME")], {}, "stands 2 times"),
        (NUMBER, {"number": "1-2"}, "gave numbers that opened no section"),
    ],
)
def test_the_list_and_the_page_must_agree(
    page: list[tuple[Any, ...]], entry: dict[str, Any], message: str
) -> None:
    whole = {"page": 1, "title": "INCOME", "number": "1.2"} | entry
    with pytest.raises(ValueError, match=message):
        blocks(pdf([*START, *page]), section_numbers_in_pictures=[whole])


def test_a_picture_that_the_list_lacks_stops_the_run() -> None:
    entry = {"page": 1, "title": "INCOME", "number": "1.2"}
    content = pdf([*START, *NUMBER], [(100, None, 72, 9), (100, "ASSETS", True, 110)])
    with pytest.raises(ValueError, match=r"PDF page 2: titles with a picture before them.*ASSETS"):
        blocks(content, section_numbers_in_pictures=[entry])


def test_rules_and_figures_are_no_numbers() -> None:
    entry = {"page": 1, "title": "INCOME", "number": "1.2"}
    content = pdf([*START, *NUMBER, (150, None, 72, 1), (300, None, 72, 200)])
    assert len(blocks(content, section_numbers_in_pictures=[entry])) == 2


NOTE = [
    (60, "1.1 SCOPE", True),
    (80, "This is it."),
    (200, "1.2 INCOME", True),
    (220, "Count it."),
    (120, "NOTE: Not for all."),
]


def test_a_note_drawn_last_goes_under_the_heading_above_it() -> None:
    assert texts(pdf(NOTE)) == [
        ("1.1 SCOPE", "This is it."),
        ("1.2 INCOME", "Count it. NOTE: Not for all."),
    ]
    assert texts(pdf(NOTE), lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "This is it. NOTE: Not for all."),
        ("1.2 INCOME", "Count it."),
    ]


def test_a_line_above_the_first_heading_stays_with_the_section_before() -> None:
    second = [(200, "1.2 INCOME", True), (220, "Count it."), (80, "More of it.")]
    assert texts(pdf(START, second), lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "This is it. More of it."),
        ("1.2 INCOME", "Count it."),
    ]


def test_lines_under_one_heading_keep_their_order() -> None:
    cells = [(60, "1.1 SCOPE", True), (80, "a"), (100, "b"), (80, "c", False, 200)]
    assert texts(pdf(cells), lines_under_printed_heading=True) == [("1.1 SCOPE", "a b c")]


def test_a_note_in_its_own_strip_goes_between_the_lines_around_it() -> None:
    lines = [START[0], (80, "Count"), (92, "it."), (140, "Add it."), (110, "EXAMPLE: One.")]
    assert texts(pdf(lines), lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "Count it. EXAMPLE: One. Add it.")
    ]


BESIDE = [
    START[0],
    (80, "Count"),
    (92, "it."),
    (120, "Add it."),
    (150, "Take the"),
    (162, "sum of"),
]


@pytest.mark.parametrize(
    ("late", "body"),
    [
        # Beside the first paragraph: behind it. Beside the last, which runs on: before it.
        ((85, "NOTE: Not now."), "Count it. NOTE: Not now. Add it. Take the sum of all."),
        ((155, "NOTE: Not now."), "Count it. Add it. NOTE: Not now. Take the sum of all."),
        # Without a note's label it can be a column of a table, so it stays.
        ((85, "Not now."), "Count it. Add it. Take the sum of Not now. all."),
    ],
)
def test_a_note_beside_a_paragraph_does_not_cut_it(late: tuple[int, str], body: str) -> None:
    content = pdf([*BESIDE, (*late, False, 300)], [(60, "all.")])
    assert texts(content, lines_under_printed_heading=True) == [("1.1 SCOPE", body)]


def test_a_note_on_a_page_without_a_heading() -> None:
    content = pdf([START[0]], [*BESIDE[1:], (155, "NOTE: Not now.", False, 300)], [(60, "all.")])
    assert texts(content, lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "Count it. Add it. NOTE: Not now. Take the sum of all.")
    ]


FLOW = [START[0], (80, "Step 1. Add it."), (200, "Step 2. Take it."), (300, "Step 3. Stop.")]


def test_a_note_across_the_page_goes_behind_the_sentence_it_cuts() -> None:
    lines = [START[0], (80, "Send a proper"), (140, "notice."), (170, "Then stop.")]
    content = pdf([*lines, (110, "NOTE: Not now.")])
    assert texts(content, lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "Send a proper notice. NOTE: Not now. Then stop.")
    ]


@pytest.mark.parametrize("second", ["NOTE: Not two.", "Not two."])
def test_two_texts_drawn_one_after_the_other_go_to_two_places(second: str) -> None:
    content = pdf([*FLOW, (110, "NOTE: Not one."), (240, second)])
    assert texts(content, lines_under_printed_heading=True) == [
        (
            "1.1 SCOPE",
            f"Step 1. Add it. NOTE: Not one. Step 2. Take it. {second} Step 3. Stop.",
        )
    ]


def test_a_note_at_the_page_foot_does_not_cut_the_sentence_above_it() -> None:
    lines = [START[0], (80, "Add it."), (110, "The worker must also ask the person for a written")]
    content = pdf([*lines, (150, "NOTE: Not now.")], [(60, "statement.")])
    assert texts(content, lines_under_printed_heading=True) == [
        (
            "1.1 SCOPE",
            "Add it. NOTE: Not now. The worker must also ask the person for a written statement.",
        )
    ]


def test_a_table_cell_named_exception_for_keeps_its_place() -> None:
    lines = [START[0], (80, "Interest is income."), (120, "Fees are not."), (160, "Then stop.")]
    content = pdf([*lines, (82, "EXCEPTION FOR SAVINGS: None.", False, 300)])
    assert texts(content, lines_under_printed_heading=True) == [
        (
            "1.1 SCOPE",
            "Interest is income. Fees are not. Then stop. EXCEPTION FOR SAVINGS: None.",
        )
    ]


def test_a_line_that_overlaps_the_head_of_a_table_does_not_cut_the_table() -> None:
    # The line starts about 2 points above the foot of the head that stands beside it.
    lines = [START[0], (92, "This includes cash."), (200, "Then stop.")]
    content = pdf([*lines, (80, "SNAP", False, 300), (106, "No", False, 300)])
    (_heading, body), *_ = texts(content, lines_under_printed_heading=True)
    assert "SNAP No" in body


def test_a_note_keeps_to_its_side_of_a_title_without_a_number() -> None:
    lines = [START[0], (80, "Add rent."), (120, "\u27a2 Boarders"), (150, "Add board.")]
    content = pdf([*lines, (82, "SHARED HOME EXCEPTION: None.", False, 300)])
    (_heading, body), *_ = texts(content, lines_under_printed_heading=True)
    assert body.startswith("Add rent. SHARED HOME EXCEPTION: None. ")
    assert body.endswith("Boarders Add board.")


def test_a_note_at_the_page_end_goes_before_the_words_that_open_a_list() -> None:
    lines = [START[0], (80, "Add it."), (110, "He must be:"), (140, "a. Old, and"), (170, "b. A")]
    content = pdf([*lines, (150, "NOTE: Not now.", False, 300)], [(60, "resident.")])
    assert texts(content, lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "Add it. NOTE: Not now. He must be: a. Old, and b. A resident.")
    ]


def test_a_note_does_not_cut_a_list() -> None:
    items = [(80, "Count:"), (110, "a. One"), (130, "b. Two"), (160, "Then stop.")]
    content = pdf([START[0], *items, (82, "NOTE: Not now.", False, 300)])
    assert texts(content, lines_under_printed_heading=True) == [
        ("1.1 SCOPE", "Count: a. One b. Two NOTE: Not now. Then stop.")
    ]


def test_the_head_of_a_table_is_no_further_line_of_the_title() -> None:
    page = [(60, "1.1 SCOPE", True), (80, "AND AIM", True), (110, "1.2 CHART", True)]
    content = pdf([*page, (130, "AND AIM", True), (130, "OTHER", True, 200), (150, "a")])
    keys = {"heading_continuation_pattern": r"^(?P<heading>AND AIM)$"}
    assert texts(content, **keys)[1] == ("1.2 CHART AND AIM", "OTHER a")
    assert texts(content, **keys, lines_under_printed_heading=True) == [
        ("1.1 SCOPE AND AIM", ""),
        ("1.2 CHART", "AND AIM OTHER a"),
    ]


def test_a_heading_at_the_page_foot_keeps_its_page() -> None:
    content = pdf([*START, (700, "1.2 INCOME", True)], [(60, "Count it.")])
    plain = blocks(content)[1].metadata
    assert "heading_page" not in plain
    found = blocks(content, lines_under_printed_heading=True)
    assert "heading_page" not in found[0].metadata
    assert found[1].metadata == plain | {"heading_page": 1}
    assert plain["page_start"] == 2


def test_a_pictured_heading_between_lines_out_of_order() -> None:
    entry = {"page": 1, "title": "INCOME", "number": "1.2", "picture_rows": [100]}
    content = pdf([START[0], *HEADING, START[1]])
    with pytest.raises(ValueError, match="lines_under_printed_heading reads such a page"):
        blocks(content, section_numbers_in_pictures=[entry])
    assert texts(
        content, section_numbers_in_pictures=[entry], lines_under_printed_heading=True
    ) == [("1.1 SCOPE", "This is it."), ("1.2 INCOME", "Count it.")]


def test_filters_inside_a_page_are_refused() -> None:
    with pytest.raises(ValueError, match="work only on whole pages"):
        blocks(pdf(NOTE), lines_under_printed_heading=True, drop_lines=["Count it."])


MARK = {"pages": [2, 3], "sections": ["1.2"], "missing": "The table is a picture."}
LONG = pdf(
    [*START, (100, "1.2 INCOME", True)],
    [(300, "See the table.")],
    [(300, "It ends.")],
    [(60, "1.3 ASSETS", True), (80, "None.")],
)


def test_a_section_says_what_its_text_lacks() -> None:
    found = blocks(LONG, pages_not_read_whole=[MARK])
    assert [block.metadata.get("pages_not_read_whole") for block in found] == [
        None,
        [{"pages": [2, 3], "missing": "The table is a picture."}],
        None,
    ]
    assert texts(LONG, pages_not_read_whole=[MARK]) == texts(LONG)


@pytest.mark.parametrize("change", [{"sections": ["1.1"]}, {"sections": ["9.9"]}])
def test_a_mark_must_lie_in_its_section(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="does not run over PDF pages"):
        blocks(LONG, pages_not_read_whole=[MARK | change])


def test_a_mark_must_lie_in_the_document() -> None:
    last = MARK | {"sections": ["1.3"]}
    with pytest.raises(ValueError, match=r"pages that the document lacks: \[5\]"):
        blocks(LONG, pages_not_read_whole=[last | {"pages": [4, 5]}])
    windows = [{"start_page": 1, "end_page": 3}]
    with pytest.raises(ValueError, match=r"pages that the document lacks: \[4\]"):
        blocks(LONG, page_windows=windows, pages_not_read_whole=[last | {"pages": [4]}])


def test_a_section_is_not_marked_twice_with_one_mark() -> None:
    with pytest.raises(ValueError, match="marks section '1.2' twice"):
        blocks(LONG, pages_not_read_whole=[MARK, MARK])


@pytest.mark.parametrize(
    ("key", "value", "message"),
    [
        ("pages_not_read_whole", [], "must be a list of entries"),
        ("pages_not_read_whole", [{"pages": [1]}], "needs pages, sections and missing"),
        ("pages_not_read_whole", [MARK | {"pages": [3, 2]}], "ascending page numbers"),
        ("pages_not_read_whole", [MARK | {"pages": [True]}], "ascending page numbers"),
        ("pages_not_read_whole", [MARK | {"sections": []}], "different section labels"),
        ("pages_not_read_whole", [MARK | {"missing": " "}], "must say what the text lacks"),
        ("section_numbers_in_pictures", [], "must be a list"),
        ("section_numbers_in_pictures", [{"page": 1}], "needs page, title and number"),
        ("lines_under_printed_heading", "yes", "must be true"),
    ],
)
def test_wrong_values_are_refused(key: str, value: Any, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        blocks(LONG, **{key: value})


def test_one_number_for_two_titles_is_refused() -> None:
    entries = [{"page": 1, "title": title, "number": "1.2"} for title in ("INCOME", "ASSETS")]
    with pytest.raises(ValueError, match="one number to two titles"):
        blocks(LONG, section_numbers_in_pictures=entries)


@pytest.mark.parametrize(
    ("entries", "message"),
    [
        ([(1, "1.3", "A"), (1, "1.2", "B")], "'1.2' doesn't follow the number before it"),
        ([(1, "1.2.1", "A"), (1, "1.2", "B")], "'1.2' doesn't follow the number before it"),
        ([(1, "1.2.A", "A"), (1, "1.2.1", "B")], "'1.2.1' doesn't follow the number before it"),
        ([(2, "1.2", "A"), (1, "1.3", "B")], "in the order of the pages"),
        ([(1, "1.2", "INCOME .. iv")], "dots or gaps of a contents list"),
        ([(1, "1.2.AA", "A"), (1, "1.2.Z", "B")], "'1.2.Z' doesn't follow the number before it"),
    ],
)
def test_a_list_out_of_order_or_with_a_contents_line_is_refused(
    entries: list[tuple[int, str, str]], message: str
) -> None:
    value = [
        {"page": page, "number": number, "title": title, "picture_rows": [100]}
        for page, number, title in entries
    ]
    with pytest.raises(ValueError, match=message):
        blocks(LONG, section_numbers_in_pictures=value)


def test_numbers_can_rise_in_all_ways_that_a_manual_has() -> None:
    numbers = ["1.2.1", "1.2.A", "1.2.Z", "1.2.AA", "A.1", "B.1"]
    entries = [
        {"page": 1, "number": number, "title": "RATES FOR 2026", "picture_rows": [100]}
        for number in numbers
    ]
    assert [
        entry.number
        for entry in _pictured_section_numbers(
            SECTIONS | {"section_numbers_in_pictures": entries}, supported=True
        )
    ] == numbers


def test_headings_in_another_order_than_the_page_are_refused() -> None:
    page = [*START, *NUMBER, (200, None, 72, 9), (200, "ASSETS", True, 110)]
    entries = [
        {"page": 1, "title": "ASSETS", "number": "1.2"},
        {"page": 1, "title": "INCOME", "number": "1.3"},
    ]
    with pytest.raises(ValueError, match="prints these headings in another order"):
        blocks(pdf(page), section_numbers_in_pictures=entries)


@pytest.mark.parametrize("key", ["section_numbers_in_pictures", "lines_under_printed_heading"])
def test_keys_that_change_the_lines_are_refused(key: str) -> None:
    value = [{"page": 1, "title": "INCOME", "number": "1.2"}] if key[0] == "s" else True
    with pytest.raises(ValueError, match="does not support sort_text"):
        blocks(LONG, sort_text=True, **{key: value})


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("section_numbers_in_pictures", [{"page": 1, "title": "INCOME", "number": "1.2"}]),
        ("lines_under_printed_heading", True),
        ("pages_not_read_whole", [MARK]),
    ],
)
def test_other_forms_of_extraction_refuse_the_keys(key: str, value: Any) -> None:
    for source_format, content in (("pdf", LONG), ("html", b"<p>text</p>")):
        with pytest.raises(ValueError, match=f"{key} supports only PDF labeled_sections"):
            list(
                _extract_blocks(
                    content, source_format, source_url="", title="", extraction={key: value}
                )
            )


def documents(*names: tuple[str, str, str | None]) -> dict[str, Any]:
    return {
        "documents": [
            {
                "source_id": source_id,
                "jurisdiction": "us-wv",
                "document_class": "manual",
                "title": source_id,
                "citation_path": f"us-wv/manual/{source_id.lower().replace(' ', '-')}",
                "source_url": "https://example.gov/manual.pdf",
                "source_format": "pdf",
                "source_as_of": "2026-07-01",
                "expression_date": "2026-07-01",
                "local_path": path,
                "extraction": SECTIONS,
                **({"source_file_id": name} if name else {}),
            }
            for source_id, path, name in names
        ]
    }


def run(folder: Path, *names: tuple[str, str, str | None]) -> Any:
    (folder / "a.pdf").write_bytes(pdf(START))
    (folder / "b.pdf").write_bytes(LONG)
    manifest = folder / "manifest.yaml"
    manifest.write_text(yaml.safe_dump(documents(*names)))
    return extract_official_documents(
        CorpusArtifactStore(folder / "corpus"), manifest_path=manifest, version="2026-07-01-x"
    )


def test_documents_of_one_file_keep_it_once(tmp_path: Path) -> None:
    report = run(tmp_path, ("one", "a.pdf", "manual"), ("two", "a.pdf", "manual"))
    assert [path.name for path in report.source_paths] == ["manual.pdf"]
    assert report.provisions_written == 4


@pytest.mark.parametrize(
    ("names", "message"),
    [
        ((("one", "a.pdf", "manual"), ("two", "b.pdf", "manual")), "it is another file"),
        ((("one", "a.pdf", "two"), ("two", "a.pdf", None)), "not named by source_file_id"),
    ],
)
def test_documents_cannot_share_a_name_by_mistake(
    tmp_path: Path, names: tuple[tuple[str, str, str | None], ...], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        run(tmp_path, *names)
