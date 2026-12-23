"""Write an HTML table of a statute page as text, one line per row."""

from __future__ import annotations

import re

from bs4 import Tag
from bs4.element import NavigableString


def html_table_lines(
    table: Tag,
    *,
    rows: tuple[str, ...] = ("tr",),
    cells: tuple[str, ...] = ("td", "th"),
) -> list[str]:
    """Return one line per printed row, with " | " between the cells.

    An empty cell stays. A cell that spans columns is followed by empty ones, and a
    cell that spans rows leaves an empty one in each row below it, so a value keeps
    its column. A caption, and any other text outside the cells, is a line of its own
    before the rows. A row without any text is left out. The text of a table inside a
    cell belongs to that cell, as one run of text.
    """
    lines = _outside_cells(table, rows=rows, cells=cells)
    # A cell that stands in the table without a row makes one more row with its like.
    table_rows: dict[int, list[Tag]] = {}
    for part in table.find_all([*rows, *cells]):
        holder = part if part.name in rows else part.find_parent([*rows, "table"])
        if holder is table or (holder is not None and holder.find_parent("table") is table):
            row_cells = table_rows.setdefault(id(holder), [])
            if part is not holder:
                row_cells.append(part)
    spanned: dict[int, int] = {}
    for row_cells in table_rows.values():
        values: list[str] = []
        for cell in row_cells:
            while spanned.get(len(values), 0):
                spanned[len(values)] -= 1
                values.append("")
            if cell.get("namest") != cell.get("nameend"):
                raise ValueError("a table entry spans named columns")
            below = _count(cell.get("rowspan"), 1) - 1 + _count(cell.get("morerows"), 0)
            for column in range(_count(cell.get("colspan"), 1)):
                if below:
                    spanned[len(values)] = below
                values.append("" if column else _text(cell))
        for column in sorted(spanned):
            if column >= len(values) and spanned[column]:
                spanned[column] -= 1
                values.extend([""] * (column + 1 - len(values)))
        if any(values):
            lines.append(" | ".join(values).strip())
    return [line for line in lines if line]


def _outside_cells(node: Tag, *, rows: tuple[str, ...], cells: tuple[str, ...]) -> list[str]:
    """Return the text of ``node`` that stands in no cell: a caption, a title, loose text."""
    lines: list[str] = []
    loose: list[str] = []

    def end_loose() -> None:
        lines.append(" ".join(" ".join(loose).replace("\u200b", "").split()))
        loose.clear()

    for child in node.children:
        if isinstance(child, Tag):
            if child.name == "table":
                end_loose()
                # Finished rows: the spaces of an empty cell stay.
                lines += html_table_lines(child, rows=rows, cells=cells)
            elif child.name in cells:
                end_loose()
            elif child.name in rows or child.find([*cells, "table"]):
                end_loose()
                lines += _outside_cells(child, rows=rows, cells=cells)
            elif child.name in ("caption", "title", "p"):
                end_loose()
                lines.append(_text(child))
            else:
                loose.append(_text(child))
        elif type(child) is NavigableString:
            loose.append(str(child))
    end_loose()
    return [line for line in lines if line]


def _text(tag: Tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).replace("\u200b", "").split())


def _count(value: object, default: int) -> int:
    """A span attribute. "100%" and other values that are no count mean one cell."""
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"[1-9][0-9]{0,2}", text) else default
