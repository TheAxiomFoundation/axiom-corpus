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


def test_table_lines_refuse_a_cell_that_spans_rows() -> None:
    html = '<table><tr><td rowspan="2">A</td><td>B</td></tr><tr><td>C</td></tr></table>'
    with pytest.raises(ValueError, match="spans rows"):
        html_table_lines(BeautifulSoup(html, "lxml").table)


def test_alabama_body_has_the_table_between_its_paragraphs() -> None:
    table = (
        "<table><tgroup><tbody><row><entry>LINE</entry><entry>A</entry></row>"
        "<row><entry>1</entry><entry>0.20</entry></row></tbody></tgroup></table>"
    )
    text = alabama._content_text(f"<p>Before.</p>{table}<p>After.</p>")
    assert text == "Before.\nLINE | A\n1 | 0.20\nAfter."
    assert alabama._content_text("Only text.") == "Only text."


def test_delaware_table_is_in_the_body_and_not_in_the_history() -> None:
    html = (
        '<div class="Section"><div class="SectionHead" id="1">§ 1. Rates.</div>'
        f'<p>Before:</p><div class="code-table">{TABLE}</div><p>After.</p>41 Del. Laws, c. 1;</div>'
    )
    section = BeautifulSoup(html, "lxml").find("div", class_="Section")
    body, _ = delaware._section_body_and_references(section, title="19")
    assert body == ["Before:", *LINES, "After."]
    assert delaware._section_history(section) == ("41 Del. Laws, c. 1;",)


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
