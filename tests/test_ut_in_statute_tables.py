"""The Utah and Indiana readers write a table as rows."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import pytest
from bs4 import BeautifulSoup

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters import indiana, utah
from scripts.repro import ut_in_statute_tables_successors as successor

TABLE = (
    "<{0}><row><cell/><cell>Age</cell><cell>Fee</cell></row>"
    "<row><cell/><cell>12 or<eol/>more</cell><cell>$5</cell></row></{0}>"
)


@pytest.mark.parametrize("tag", ["tbl", "table"])
def test_utah_table_has_a_line_for_each_row(tag: str) -> None:
    table = TABLE.format(tag)
    if tag == "table":
        table = f"<format>{table}</format>"
    section = ET.fromstring(
        f'<section number="1-1-1"><subsection number="1-1-1(1)">The fee is:{table}and more.'
        f'<subsection number="1-1-1(1)(a)">{table}</subsection></subsection></section>'
    )
    rows = ["| Age | Fee", "| 12 or more | $5"]
    assert (utah._section_body(section, "1-1-1") or "").split("\n") == [
        "(1) The fee is:",
        *rows,
        "and more.",
        "(1)(a)",
        *rows,
    ]


def test_utah_text_around_a_table_keeps_its_place() -> None:
    section = ET.fromstring(
        f'<section number="1-1-1"><format>Before.{TABLE.format("table")}After.</format></section>'
    )
    lines = (utah._section_body(section, "1-1-1") or "").split("\n")
    assert lines == ["Before.", "| Age | Fee", "| 12 or more | $5", "After."]


def test_indiana_table_has_a_line_for_each_row() -> None:
    html = (
        '<div class="section" id="6-1-1-1"></div><p>The rates are:</p>'
        "<div><table><tr><td><p>1st</p></td><td></td><td>75%</td></tr>"
        "<tr><td>2nd</td><td></td><td>50%</td></tr></table></div><p>As added by P.L.1.</p>"
    )
    heading = BeautifulSoup(html, "lxml").find(id="6-1-1-1")
    lines, *_ = indiana._section_content(heading)
    assert lines == ["The rates are:", "1st |  | 75%", "2nd |  | 50%", "As added by P.L.1."]


def _rows(state: str, version: str) -> list[dict[str, Any]]:
    path = successor._paths(Path("data/corpus"), state, version)["provisions"]
    ensure_corpus_paths([path.absolute()])
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("state", sorted(successor.SCOPES))
def test_only_the_layout_of_the_listed_sections_changes(state: str) -> None:
    scope = successor.SCOPES[state]
    old, new = scope.predecessor, f"{scope.predecessor}-{successor.SUFFIX}"
    before, after = _rows(state, old), _rows(state, new)
    assert len(before) == len(after)
    changed = []
    for one, two in zip(before, after, strict=True):
        moved = successor._moved(one, old, new)
        if moved != two:
            changed.append(two["citation_path"].rsplit("/", 1)[1])
            assert {**moved, "body": two["body"]} == two
            assert successor._characters(one["body"]) == successor._characters(two["body"])
    assert sorted(changed) == sorted(scope.changed)


@pytest.mark.parametrize(
    ("state", "section", "line"),
    [
        ("us-ut", "59-34-102", "| 12 or more years | $5"),
        ("us-ut", "59-8-104", "|  | In excess of $1,000,000,000 |  | 1.2500%"),
        ("us-in", "6-6-5.1-13", "| 0 | $15 | $36 | $50 | $59 | $103"),
        ("us-in", "6-1.1-12.4-2", "| 2nd | 50%"),
    ],
)
def test_a_printed_table_row_is_a_line(state: str, section: str, line: str) -> None:
    version = f"{successor.SCOPES[state].predecessor}-{successor.SUFFIX}"
    path = f"{state}/statute/{section}"
    (body,) = [row["body"] for row in _rows(state, version) if row["citation_path"] == path]
    assert line in body.split("\n")
