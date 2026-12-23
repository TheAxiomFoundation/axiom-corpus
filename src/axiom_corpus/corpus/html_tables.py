"""Write an HTML table of a statute page as text, one line per row."""

from __future__ import annotations

import re

from bs4 import Tag


def html_table_lines(
    table: Tag,
    *,
    rows: tuple[str, ...] = ("tr",),
    cells: tuple[str, ...] = ("td", "th"),
) -> list[str]:
    """Return one line per printed row, with " | " between the cells.

    An empty cell stays. A cell that spans columns is followed by empty ones, and a
    cell that spans rows leaves an empty one in each row below it, so a value keeps
    its column. A caption is a line of its own before the rows. A row without any
    text is left out. The text of a table inside a cell belongs to that cell.
    """
    lines = [
        _text(caption)
        for caption in table.find_all("caption")
        if caption.find_parent("table") is table
    ]
    spanned: dict[int, int] = {}
    # A cell that stands in the table without a row makes one more row with its like.
    table_rows: dict[int, list[Tag]] = {}
    for cell in table.find_all(list(cells)):
        holder = cell.find_parent([*rows, "table"])
        if holder is table or (holder is not None and holder.find_parent("table") is table):
            table_rows.setdefault(id(holder), []).append(cell)
    for row_cells in table_rows.values():
        values: list[str] = []

        def skip_spanned(values: list[str] = values) -> None:
            while spanned.get(len(values), 0) > 0:
                spanned[len(values)] -= 1
                values.append("")

        for cell in row_cells:
            skip_spanned()
            if cell.get("namest") != cell.get("nameend"):
                raise ValueError("a table entry spans named columns")
            below = _count(cell.get("rowspan"), 1) - 1 + _count(cell.get("morerows"), 0)
            for column in range(_count(cell.get("colspan"), 1)):
                if below:
                    spanned[len(values)] = below
                values.append("" if column else _text(cell))
        skip_spanned()
        if any(values):
            lines.append(" | ".join(values).strip())
    return [line for line in lines if line]


def _text(tag: Tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).replace("\u200b", "").split())


def _count(value: object, default: int) -> int:
    """A span attribute. "100%" and other values that are no count mean one cell."""
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"[1-9][0-9]{0,2}", text) else default
