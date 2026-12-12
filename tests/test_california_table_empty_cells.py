"""Synthetic LegInfo tables with empty cells."""

import pytest
from bs4 import BeautifulSoup

from axiom_corpus.corpus.states import _california_html_section_body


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

    body = _california_html_section_body(soup, preserve_tables=True)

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

    body = _california_html_section_body(soup, preserve_tables=True)

    assert body == "Before\nRate |  | 7%\nRate | 7% | 7%\nAfter"


def test_preserve_tables_skips_rows_without_values():
    soup = BeautifulSoup(
        "<table><tr></tr><tr><th> </th><td></td><td>&nbsp;</td></tr></table>",
        "html.parser",
    )

    assert _california_html_section_body(soup, preserve_tables=True) is None


def test_default_mode_still_deduplicates_repeated_blocks():
    soup = BeautifulSoup(
        "<table><tr><td><p>A</p></td><td></td><td><p>A</p></td></tr></table>",
        "html.parser",
    )

    assert _california_html_section_body(soup) == "A"
