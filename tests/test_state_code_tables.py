"""The Alabama, Delaware, Idaho and Kansas readers keep the tables of a section."""

from __future__ import annotations

import pytest
from bs4 import BeautifulSoup

from axiom_corpus.corpus.html_tables import html_table_lines
from axiom_corpus.corpus.state_adapters import alabama, delaware, idaho, kansas
from scripts.repro.state_code_rate_tables_successors import corrected

TABLE = (
    '<table><tr><td colspan="2">Ratio</td><td>Rate</td></tr>'
    "<tr><td></td><td>of .006</td><td>1.0%</td></tr><tr><td> </td></tr></table>"
)
LINES = ["Ratio |  | Rate", "| of .006 | 1.0%"]


def test_table_lines_keep_columns_and_leave_out_empty_rows() -> None:
    assert html_table_lines(BeautifulSoup(TABLE, "lxml").table) == LINES


def test_table_lines_of_an_outer_table_leave_the_inner_rows_to_the_cell() -> None:
    html = "<table><tr><td>A <table><tr><td>B</td></tr></table></td><td>C</td></tr></table>"
    assert html_table_lines(BeautifulSoup(html, "lxml").table) == ["A B | C"]


def test_table_lines_keep_cells_without_a_row() -> None:
    # Code of Alabama § 40-12-53. The strict parser keeps the cells where the page has them.
    html = "<table><td><table><tr><td>5,000</td></tr></table></td><td>$40.00</td></table>"
    assert html_table_lines(BeautifulSoup(html, "html.parser").table) == ["5,000 | $40.00"]


def test_table_lines_leave_an_empty_cell_below_a_cell_that_spans_rows() -> None:
    html = (
        '<table><caption>Rates</caption><tr><td rowspan="2">A</td><td colspan="100%">B</td></tr>'
        "<tr><td>C</td></tr><tr><td>D</td><td>E</td></tr></table>"
    )
    assert html_table_lines(BeautifulSoup(html, "lxml").table) == ["Rates", "A | B", "| C", "D | E"]


def test_table_lines_count_a_span_through_empty_and_short_rows() -> None:
    html = (
        '<table><tr><td rowspan="3">A</td><td>B</td></tr><tr></tr><tr><td>C</td></tr>'
        "<tr><td>D</td></tr></table>"
        '<table><tr><td>1</td><td>2</td><td rowspan="2">3</td></tr><tr><td>4</td></tr>'
        "<tr><td>5</td><td>6</td><td>7</td></tr></table>"
    )
    first, second = BeautifulSoup(html, "lxml").find_all("table")
    assert html_table_lines(first) == ["A | B", "| C", "D"]
    assert html_table_lines(second) == ["1 | 2 | 3", "4 |  |", "5 | 6 | 7"]


def test_table_lines_keep_text_outside_the_cells() -> None:
    html = (
        "<table><title>Rate schedule</title>Schedule <b>A</b><tbody><row><entry>L</entry></row>"
        "</tbody><p>Note.</p></table>"
    )
    table = BeautifulSoup(html, "html.parser").table
    lines = html_table_lines(table, rows=("row",), cells=("entry",))
    assert lines == ["Rate schedule", "Schedule A", "Note.", "L"]


def test_table_lines_refuse_named_column_spans() -> None:
    html = '<table><row><entry namest="c1" nameend="c3">A</entry></row></table>'
    with pytest.raises(ValueError, match="named columns"):
        html_table_lines(BeautifulSoup(html, "lxml").table, rows=("row",), cells=("entry",))


def test_alabama_body_has_the_table_between_its_paragraphs() -> None:
    table = (
        "<table><tgroup><tbody><row><entry>LINE</entry><entry>A</entry></row>"
        "<row><entry>1</entry><entry>0.20</entry></row></tbody></tgroup></table>"
    )
    text = alabama._content_text(f"<p>Before.</p>{table}<p>After.</p>")
    assert text == "Before.\nLINE | A\n1 | 0.20\nAfter."
    assert alabama._content_text("Only text.") == "Only text."
    assert alabama._content_text(f"Loose <b>text</b>.{table}") == "Loose text .\nLINE | A\n1 | 0.20"


def test_alabama_body_has_html_tables_and_text_beside_paragraphs_once() -> None:
    nested = "<table><tr><td><p>Fee</p></td><td>$13.00</td></tr></table>"
    text = alabama._content_text(f"<div>Lead in: <p>One.</p>{nested}</div> tail")
    assert text == "Lead in:\nOne.\nFee | $13.00\ntail"


def test_delaware_table_is_in_the_body_and_not_in_the_history() -> None:
    html = (
        '<div class="Section"><div class="SectionHead" id="1">§ 1. Rates.</div>'
        f'<p>Before:</p><div class="code-table">{TABLE}</div><p>After.</p>41 Del. Laws, c. 1;</div>'
    )
    section = BeautifulSoup(html, "lxml").find("div", class_="Section")
    body, _ = delaware._section_body_and_references(section, title="19")
    assert body == ["Before:", *LINES, "After."]
    assert delaware._section_history(section) == ("41 Del. Laws, c. 1;",)


def test_delaware_text_beside_a_table_stays_and_a_nested_table_is_read_once() -> None:
    html = """<div class="code-table"><b>Schedule A</b><div><table><tr><td>1</td>
    <td><table><tr><td>2</td></tr></table></td></tr></table></div> Note.</div>"""
    container = BeautifulSoup(html, "lxml").find("div")
    assert delaware._code_table_lines(container) == ["Schedule A", "1 | 2", "Note."]


def test_idaho_table_is_in_the_body() -> None:
    style = 'style="line-height: 12pt; text-align: justify"'
    font = "<span style=\"font-family: 'Courier New'\">"
    html = (
        f'<div>{TABLE}</div><div class="pgbrk">'
        f"<div {style}>{font}1-1. Rates. Before:</span></div><div>{TABLE}</div>"
        f"<div {style}>{font}After.</span></div><div {style}>{font}History:</span></div>"
        f"<div {style}>{font}[1-1, added 2000.]</span></div></div>"
    )
    listing = idaho.IdahoSectionListing("1", "1", "1-1", "Rates", "https://example.test", 1)
    source = idaho._RecordedSource("https://example.test", "page.html", "", "")
    section = idaho.parse_idaho_section_page(html, listing=listing, source=source)
    assert section.body == "\n".join(["Before:", *LINES, "After."])
    assert section.source_history == ("[1-1, added 2000.]",)


def test_idaho_table_with_cells_in_the_paragraph_font_is_read_once() -> None:
    style = 'style="line-height: 12pt; text-align: justify"'
    font = "<span style=\"font-family: 'Courier New'\">"
    cells = "".join(f"<td><div {style}>{font}{text}</span></div></td>" for text in ("26", "20"))
    html = (
        f'<div class="pgbrk"><div {style}>{font}1-1. Rates. Before:</span></div>'
        f"<div>Weeks: <table><tr>{cells}</tr></table></div>"
        f"<div {style}>{font}After.</span></div><div {style}>{font}History:</span></div>"
        f"<div {style}>{font}[1-1, added 2000.]</span></div></div>"
    )
    listing = idaho.IdahoSectionListing("1", "1", "1-1", "Rates", "https://example.test", 1)
    source = idaho._RecordedSource("https://example.test", "page.html", "", "")
    section = idaho.parse_idaho_section_page(html, listing=listing, source=source)
    assert section.body == "Before:\nWeeks:\n26 | 20\nAfter."


@pytest.mark.parametrize("around", [False, True])
def test_kansas_paragraphs_in_a_table_are_read_once(around: bool) -> None:
    table = '<table><tr><td><p class="ksa_stat">5</p></td><td>.075</td></tr></table>'
    prose = (
        '<p class="ksa_stat"><span class="stat_number">1-1.</span>'
        f'<span class="stat_caption">Rates.</span> One.</p>{table}<p class="ksa_stat">Last.</p>'
    )
    if around:
        prose = f"<table><tr><td>{prose}</td></tr></table>"
    listing = kansas.KansasSectionListing("1", "1", "1-1", "Rates", "https://example.test", 1)
    source = kansas._RecordedSource("https://example.test", "page.html", "", "")
    html = f'<div id="print">{prose}</div>'
    section = kansas.parse_kansas_section_page(html, listing=listing, source=source)
    assert section.body == "One.\n5 | .075\nLast."


def test_kansas_table_keeps_its_rows_between_lines_of_prose() -> None:
    html = (
        f'{TABLE}<div id="print"><p class="ksa_stat"><span class="stat_number">1-1.</span>'
        '<span class="stat_caption">Rates.</span> One.</p><p class="ksa_stat">Before:</p>'
        f'{TABLE}<p class="ksa_stat">After.</p><p class="ksa_stat">Last.</p></div>'
    )
    listing = kansas.KansasSectionListing("1", "1", "1-1", "Rates", "https://example.test", 1)
    source = kansas._RecordedSource("https://example.test", "page.html", "", "")
    section = kansas.parse_kansas_section_page(html, listing=listing, source=source)
    assert section.body == "\n".join(["One. Before:", *LINES, "After. Last."])


ROW = {
    "citation_path": "us-de/statute/1/1",
    "body": "A.\nB.",
    "metadata": {"source_history": ["1 2", "L."]},
}


def test_corrected_row_gains_a_table_and_loses_it_from_the_history() -> None:
    row = corrected(ROW, ("A.\n1 | 2\nB.", ["L."]))
    assert row["body"] == "A.\n1 | 2\nB."
    assert row["metadata"] == {"source_history": ["L."]}


@pytest.mark.parametrize(
    ("body", "history", "message"),
    [("A.\n1 | 2", ["L."], "loses text"), ("A.\nB.", ["M."], "gains or moves")],
)
def test_corrected_row_refuses_other_changes(body: str, history: list[str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        corrected(ROW, (body, history))
