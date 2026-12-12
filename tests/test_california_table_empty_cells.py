"""Synthetic LegInfo tables with empty cells."""

import pytest
from bs4 import BeautifulSoup

from axiom_corpus.corpus.states import (
    _california_html_section_body,
    _california_section_from_html,
    extract_california_code_sections,
)


@pytest.mark.parametrize("tag", ["td", "th"])
@pytest.mark.parametrize(
    "cells",
    [
        ("", "A", "A"),
        ("A", "", "A"),
        ("A", "A", ""),
        ("", "A", "", "", "B", ""),
        ("A", "B", "C"),
    ],
)
def test_preserve_tables_keeps_column_positions(tag, cells):
    row = "".join(f"<{tag}>{value}</{tag}>" for value in cells)
    soup = BeautifulSoup(f"<table><tr>{row}</tr></table>", "html.parser")

    body = _california_html_section_body(soup, preserve_tables=True, preserve_empty_cells=True)

    legacy = _california_html_section_body(soup, preserve_tables=True)
    assert legacy == " | ".join(cell for cell in cells if cell)
    assert body is not None
    assert tuple(value.strip() for value in body.split("|")) == cells


def test_preserve_tables_keeps_whitespace_cell_in_wrapped_table():
    soup = BeautifulSoup(
        """
        <p>Before
          <table>
            <tr><th>Rate</th><td> &nbsp; </td><td>7%</td></tr>
            <tr><th>Rate</th><td>7%</td><td>7%</td></tr>
          </table>
        After</p>
        """,
        "html.parser",
    )

    body = _california_html_section_body(soup, preserve_tables=True, preserve_empty_cells=True)

    legacy = _california_html_section_body(soup, preserve_tables=True)
    assert legacy == "Before\nRate | 7%\nRate | 7% | 7%\nAfter"
    assert body == "Before\nRate |  | 7%\nRate | 7% | 7%\nAfter"


def test_preserve_tables_skips_rows_without_values():
    soup = BeautifulSoup(
        "<table><tr></tr><tr><th> </th><td></td><td>&nbsp;</td></tr></table>",
        "html.parser",
    )

    assert _california_html_section_body(soup, preserve_tables=True) is None
    assert (
        _california_html_section_body(soup, preserve_tables=True, preserve_empty_cells=True) is None
    )


def test_default_mode_still_deduplicates_repeated_blocks():
    soup = BeautifulSoup(
        "<table><tr><td><p>A</p></td><td></td><td><p>A</p></td></tr></table>",
        "html.parser",
    )

    assert _california_html_section_body(soup) == "A"


def test_preserve_empty_cells_requires_table_mode():
    with pytest.raises(ValueError, match="preserve_empty_cells requires preserve_tables"):
        extract_california_code_sections(
            None, version="test", sections=("RTC:1",), preserve_empty_cells=True
        )


def test_section_preserves_empty_cells_only_on_request():
    inputs = {
        "law_code": "RTC",
        "section": "1",
        "html_bytes": b"<table><tr><td>A</td><td></td><td>B</td></tr></table>",
        "content_sha256": "0" * 64,
        "preserve_tables": True,
    }
    assert _california_section_from_html(**inputs).body == "A | B"
    section = _california_section_from_html(**inputs, preserve_empty_cells=True)
    assert section.body == "A |  | B"
