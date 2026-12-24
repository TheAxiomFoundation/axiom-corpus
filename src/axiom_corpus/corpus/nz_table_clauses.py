"""Numbered clauses that New Zealand legislation prints as the rows of one table.

Schedule 4 of the Social Security Act 2018 prints its benefit rates this way: a
schedule part holds one unlabelled provision, whose table has the clause numbers
in its first column. See docs/nz-table-clauses.md.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from xml.etree import ElementTree as ET

from axiom_corpus.converters.nz_pco import (
    NZRenderedText,
    NZTextBuilder,
    render_nz_pco_legal_text,
    render_nz_pco_marked_text,
)

_NUMBER = re.compile(r"(\d+)([A-Z]*)")


@dataclass(frozen=True)
class NZTableClause:
    """One clause: its number, the heading printed above it, and its text."""

    number: str
    heading: str | None
    rendered: NZRenderedText


def numbered_table_clauses(provision: ET.Element) -> tuple[NZTableClause, ...]:
    """Return the clauses that the one table of a provision prints, in order.

    A row with text in the first column opens a clause, and that text or its
    label is the number. The rows below belong to the same clause, except that
    a row directly above a number whose only text is one cell in italics is the
    heading of the next clause: the publisher's notes call it so. A table that
    this doesn't describe raises.
    """
    name = provision.get("id") or "without an id"
    body = provision.find("prov.body")
    tables = [] if body is None else list(body.iter("table"))
    if body is None or len(tables) != 1:
        raise ValueError(f"NZ provision {name} has {len(tables)} tables, not one")
    table = tables[0]
    if (columns := len(list(table.iter("tgroup")))) != 1:
        raise ValueError(f"NZ provision {name} has a table with {columns} sets of columns, not one")
    printed_rows = " ".join(render_nz_pco_legal_text(row) for row in table.iter("row"))
    if render_nz_pco_legal_text(body).split() != printed_rows.split():
        raise ValueError(f"NZ provision {name} has text outside the rows of its table")

    groups: list[tuple[str, ET.Element, list[ET.Element]]] = []
    headings: dict[str, ET.Element] = {}
    heading: ET.Element | None = None
    for row, first in _rows(table, name):
        if first is not None:
            number, printed = _number(first, name)
            if not _follows(number, groups[-1][0] if groups else None):
                after = f"after {groups[-1][0]}" if groups else "first"
                raise ValueError(f"NZ provision {name} prints clause {number} {after}")
            if heading is not None:
                headings[number] = heading
                heading = None
            groups.append((number, printed, [row]))
            continue
        if heading is not None or not groups:
            raise ValueError(f"NZ provision {name} has a row that belongs to no clause")
        if _is_heading(row):
            heading = row
        else:
            groups[-1][2].append(row)
    if heading is not None:
        raise ValueError(f"NZ provision {name} has a row that belongs to no clause")

    clauses = tuple(
        NZTableClause(
            number=number,
            heading=_printed(headings[number]) if number in headings else None,
            rendered=_lines(own, without=printed),
        )
        for number, printed, own in groups
    )
    if empty := [clause.number for clause in clauses if not clause.rendered.text]:
        raise ValueError(f"NZ provision {name} prints no text for clause {', '.join(empty)}")
    return clauses


def _lines(rows: Iterable[ET.Element], *, without: ET.Element) -> NZRenderedText:
    """Render each row on its own line, without the element that prints the number.

    The renderer would run a row that follows one starting with "(a)" into the same line.
    """
    text = NZTextBuilder("\n")
    for row in rows:
        text.append(render_nz_pco_marked_text(row, excluded={without}))
    return text.build()


def _rows(table: ET.Element, name: str) -> Iterator[tuple[ET.Element, ET.Element | None]]:
    """Yield each row with its cell in the first column, if that cell has text.

    A cell names its column or stands in the next free one. A cell that runs
    over several rows fills its columns in the rows below, which leave it out.
    """
    columns = [column.get("colname") for column in table.iter("colspec")]

    def place(column: str) -> int:
        if column not in columns:
            raise ValueError(f"NZ provision {name} has a cell in an unknown column {column!r}")
        return columns.index(column)

    filled: dict[int, int] = {}
    for row in table.iter("row"):
        taken = {column for column, rows in filled.items() if rows > 0}
        filled = {column: rows - 1 for column, rows in filled.items() if rows > 1}
        first: ET.Element | None = None
        column = 0
        for cell in row:
            if cell.get("spanname") is not None:
                raise ValueError(f"NZ provision {name} has a cell with a named span")
            start = cell.get("namest") or cell.get("colname")
            if start is not None:
                column = place(start)
            while start is None and column in taken:
                column += 1
            end = cell.get("nameend")
            last = place(end) if end is not None else column
            if last < column or last >= len(columns) or taken.intersection(range(column, last + 1)):
                raise ValueError(
                    f"NZ provision {name} has a cell outside its columns or on top of another"
                )
            taken.update(range(column, last + 1))
            if column == 0 and _text(cell):
                first = cell
            if rows_below := int(cell.get("morerows") or 0):
                filled.update(dict.fromkeys(range(column, last + 1), rows_below))
            column = last + 1
        yield row, first


def _number(cell: ET.Element, name: str) -> tuple[str, ET.Element]:
    """Return a clause number and the element that prints it: the cell or its leading label."""
    label = next(cell.iter("label"), None)
    leads = label is not None and _text(cell).startswith(_text(label))
    printed = label if label is not None and leads else cell
    if not _NUMBER.fullmatch(number := _text(printed)):
        raise ValueError(f"NZ provision {name} has {number!r} where a clause number belongs")
    return number, printed


def _follows(number: str, before: str | None) -> bool:
    """Clauses count up from 1; the ones inserted after 6 are 6A, 6B and so on."""
    count, letters = _parts(number)
    if before is None:
        return number == "1"
    last_count, last_letters = _parts(before)
    if count == last_count:
        return letters == chr(ord(last_letters or "@") + 1)
    return count == last_count + 1 and not letters


def _parts(number: str) -> tuple[int, str]:
    found = _NUMBER.fullmatch(number)
    assert found is not None
    return int(found[1]), found[2]


def _is_heading(row: ET.Element) -> bool:
    """Whether the row's only text is one cell in italics."""
    cells = [cell for cell in row if _text(cell)]
    return len(cells) == 1 and not _has_upright_text(cells[0])


def _has_upright_text(element: ET.Element) -> bool:
    """Whether an element holds text that isn't in italics.

    The publisher sometimes nests one italic mark in another.
    """
    if element.tag == "emphasis" and element.get("style") == "italic":
        return False
    own = (element.text, *(child.tail for child in element))
    return any(text and text.strip() for text in own) or any(map(_has_upright_text, element))


def _printed(row: ET.Element) -> str | None:
    """Return a row's text on one line as the renderer prints it, without struck-out words."""
    return " ".join(render_nz_pco_legal_text(row).split()) or None


def _text(element: ET.Element) -> str:
    return " ".join("".join(element.itertext()).split())
