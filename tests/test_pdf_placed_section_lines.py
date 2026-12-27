"""``section_numbers_in_pictures``, ``lines_under_printed_heading`` and ``pages_not_read_whole``."""

from pathlib import Path
from typing import Any

import fitz
import pytest
import yaml

from axiom_corpus.corpus.artifacts import CorpusArtifactStore
from axiom_corpus.corpus.documents import _extract_blocks, extract_official_documents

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


@pytest.mark.parametrize("change", [{"sections": ["1.1"]}, {"pages": [5]}, {"sections": ["9.9"]}])
def test_a_mark_must_lie_in_its_section(change: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="does not run over PDF pages"):
        blocks(LONG, pages_not_read_whole=[MARK | change])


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
