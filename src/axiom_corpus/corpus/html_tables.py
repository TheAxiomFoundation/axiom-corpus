"""Write an HTML table of a statute page as text, one line per row."""

from __future__ import annotations

from bs4 import Tag


def html_table_lines(
    table: Tag, *, row: str = "tr", cells: tuple[str, ...] = ("td", "th")
) -> list[str]:
    """Return one line per printed row, with " | " between the cells.

    An empty cell stays, and a cell that spans columns is followed by empty ones,
    so a value keeps its column. A row without any text is left out. A cell that
    spans rows is an error, because the rows below it would shift.
    """
    lines: list[str] = []
    for table_row in table.find_all(row):
        if table_row.find_parent("table") is not table:
            continue
        values: list[str] = []
        for cell in table_row.find_all(list(cells)):
            if cell.find_parent(row) is not table_row:
                continue
            if str(cell.get("rowspan") or "1").strip() != "1":
                raise ValueError("a table cell spans rows")
            text = cell.get_text(" ", strip=True).replace("\u200b", "")
            values.append(" ".join(text.split()))
            values.extend([""] * (int(str(cell.get("colspan") or 1)) - 1))
        if any(values):
            lines.append(" | ".join(values).strip())
    return lines
