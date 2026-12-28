"""Opt-in rendering of official HTML tables and selected underlines."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from bs4 import BeautifulSoup
from bs4.element import NavigableString, Tag
from soupsieve import SelectorSyntaxError

from axiom_corpus.corpus import documents as doc

_OPTIONS = {"html_table_rows", "html_underlined_selectors"}
_GROUPS = {"thead", "tbody", "tfoot"}
_CELLS = {"td", "th"}
_STRUCTURE = _GROUPS | _CELLS | {"tr"}
_BLOCKS = {
    "p",
    "div",
    "li",
    "ul",
    "ol",
    "dt",
    "dd",
    "dl",
    "blockquote",
    "pre",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "address",
}
_FIGURE = r"[$%*()\[\]]*\d+(?:,\d+)*(?:\.\d+)?[$%*()\[\]]*"
_NUMBER = re.compile(rf"{_FIGURE}(?:\s*[-–—]\s*{_FIGURE})?")


def validate_options(config: dict[str, Any], source_format: str | None = None) -> None:
    ranges = config.get("anchor_ranges")
    if isinstance(ranges, list) and any(
        isinstance(r, dict) and _OPTIONS.intersection(r) for r in ranges
    ):
        raise ValueError("html_table_rows and html_underlined_selectors exclude anchor_ranges")
    names = ", ".join(sorted(_OPTIONS.intersection(config)))
    if not names:
        return
    if not isinstance(config.get("html_table_rows", False), bool):
        raise ValueError("html_table_rows must be true or false")
    if "html_underlined_selectors" in config:
        selectors = config["html_underlined_selectors"]
        if isinstance(selectors, str):
            selectors = [selectors]
        if not isinstance(selectors, list) or not selectors:
            raise ValueError("html_underlined_selectors needs a CSS selector or list")
        for selector in selectors:
            if not isinstance(selector, str) or not selector.strip():
                raise ValueError("html_underlined_selectors needs nonempty CSS selectors")
            try:
                BeautifulSoup("", "html.parser").select(selector)
            except (ValueError, SelectorSyntaxError, NotImplementedError) as error:
                raise ValueError(f"html_underlined_selectors: {error}") from error
    if source_format not in (None, "html", "json"):
        raise ValueError(f"{names} cannot read {source_format}")
    for key in ("html_br_breaks", "html_text_selector", "json_html_as_single_block"):
        if config.get(key):
            raise ValueError(f"{names} excludes {key}")
    segment = config.get("segmentation")
    if segment in ("anchor_range", "labeled_sections") or (
        source_format == "json" and segment in ("records", "source_only")
    ):
        raise ValueError(f"{names} excludes segmentation: {segment}")


@dataclass(frozen=True)
class _Cell:
    lines: list[str]
    header: bool = False
    spans: bool = False


def _row_text(row: dict[int, _Cell], width: int) -> list[str]:
    """Render a completed grid row. Spanned places share the same cell object."""
    # A wide cell is still only one list, even when its text prints twice.
    distinct = {id(cell): cell for cell in row.values()}
    filled = [cell.lines for cell in distinct.values() if cell.lines]
    if not filled:
        return []
    cells = [row.get(i, _Cell([])) for i in range(width)]
    if all(cell is cells[0] for cell in cells):
        cells = cells[:1]
    count = len(filled[0])
    if (
        len(filled) >= 2
        and count >= 2
        and all(len(lines) == count for lines in filled)
        and all(not c.header and not c.spans for c in cells)
        and all(_NUMBER.fullmatch(line) for lines in filled for line in lines)
    ):
        return [
            " | ".join(c.lines[i] if c.lines else "" for c in cells).strip() for i in range(count)
        ]
    visible = any(not c.header for c in row.values()) and (
        sum(len(lines) > 1 for lines in filled) >= 2
        or any(len(lines) > 1 and any("[underlined:" in s for s in lines) for lines in filled)
    )
    texts = [
        " // ".join(c.lines).strip() if visible else " ".join(filter(None, c.lines)) for c in cells
    ]
    return [" | ".join(texts).strip()]


class TableReader:
    """Keep the original structural nodes until the drop pass has finished."""

    def __init__(self, soup: BeautifulSoup, config: dict[str, Any], url: str) -> None:
        self.url = url
        self.config = config
        self.rows = bool(config.get("html_table_rows"))
        self.join = bool(config.get("html_join_inline_text"))
        self.selectors = doc._html_selectors(config, "html_underlined_selectors")
        self.original = (
            [
                (table, [(p, p.name) for p in table.find_all(_STRUCTURE)])
                for table in soup.find_all("table")
            ]
            if self.rows
            else []
        )
        self.pending: dict[int, int] = {}
        self.preformatted: list[Tag] = []
        self.location = url

    def prepare(self, soup: BeautifulSoup, root: Tag) -> None:
        """Check surviving tables against their original structure before reading copies."""
        if root.select_one("#page_content") is not None:
            raise ValueError(
                f"{self.url}: html_table_rows and html_underlined_selectors exclude WebWorks"
            )
        if self.rows:
            listed = self.config.get("html_content_selector")
            roots = doc._selected(soup, tuple(listed)) if isinstance(listed, list) else (root,)
            for node in roots:
                parent = node if node.name == "table" else node.find_parent("table")
                if parent or node.name in _STRUCTURE | {"caption", "col", "colgroup"}:
                    number = next(
                        (i for i, (table, _) in enumerate(self.original, 1) if table is parent), 1
                    )
                    tr = node if node.name == "tr" else node.find_parent("tr")
                    row = (
                        next((i for i, r in enumerate(parent.find_all("tr"), 1) if r is tr), 1)
                        if parent
                        else 1
                    )
                    raise ValueError(
                        f"{self.url}: table {number}, row {row}: content root in table"
                    )
            retained = {id(t) for node in roots for t in node.find_all("table")}
            number = 0
            for table, parts in self.original:
                if id(table) not in retained:
                    continue
                number += 1
                row = 0
                for part, name in parts:
                    row += name == "tr"
                    if part.decomposed or doc._html_is_hidden(part):
                        affected = max(1, row + int(name in _GROUPS))
                        raise ValueError(
                            f"{self.url}: table {number}, row {affected}: dropped or hidden {name}"
                        )

            for index, table in enumerate(root.find_all("table"), 1):
                if table.find_parent(doc._HEADING_TAGS | {"pre"}):
                    raise ValueError(f"{self.url}: table {index}, row 1: table in heading or pre")
                self.pending[id(table)] = index
        self.preformatted = root.find_all("pre")
        chosen = doc._selected(root, self.selectors)
        for tag in chosen:
            self._check_preformatted(tag)
        self.marked = {id(t) for t in chosen}

    def _check_preformatted(self, tag: Tag) -> None:
        """Refuse marked text in, around or beside a ``pre``: it would be read as one line."""
        block = tag if tag.name == "pre" else tag.find_parent("pre") or tag.find("pre")
        if block is not None:
            number = next((i for i, b in enumerate(self.preformatted, 1) if b is block), 1)
            raise ValueError(f"{self.url}: pre {number}: underlined text in or beside a pre")

    def check_complete(self) -> None:
        if self.pending:
            raise ValueError(
                f"{self.url}: table {next(iter(self.pending.values()))}, row 1: unread table"
            )

    def _plain(self, strings: list[NavigableString], root: Tag) -> str:
        raw = doc._join_html_strings(strings, root) if self.join else " ".join(strings)
        return " ".join(raw.replace("\u200b", "").replace("\ufeff", "").split())

    def _line(
        self, strings: list[NavigableString], root: Tag, *, cell: bool, outside: bool = False
    ) -> str:
        """Group adjacent strings by outermost mark, restarting at every line break."""
        plain = self._plain(strings, root)
        if self.selectors and "[underlined:" in plain:
            raise ValueError(f"{self.location}: literal [underlined:")
        if cell and ("|" in plain or " // " in f" {plain} "):
            raise ValueError(f"{self.location}: literal table separator")
        if outside and "|" in plain:
            raise ValueError(f"{self.location}: literal bar")
        if not plain or (not self.marked and not (cell and root.find("sup"))):
            return plain
        pieces: list[str] = []
        run: list[NavigableString] = []
        mark: Tag | None = None

        def finish() -> None:
            text = self._plain(run, root)
            run.clear()
            if not text:
                return
            if mark is not None and id(mark) in self.marked and any(c.isalnum() for c in text):
                text = f"[underlined: {text}]"
            elif mark is not None and mark.name == "sup" and not any(c.isalpha() for c in text):
                text = f"[raised: {text}]"
            pieces.append(text)

        for string in strings:
            selected = None
            for parent in string.parents:
                if parent.name in doc._HEADING_TAGS:
                    selected = None
                    break
                if id(parent) in self.marked or (
                    cell and parent.name == "sup" and selected is None
                ):
                    selected = parent
            if selected is not mark:
                finish()
                mark = selected
            run.append(string)
        finish()
        return " ".join(pieces)

    def _lines(self, root: Tag, *, cell: bool = False, outside: bool = False) -> list[str]:
        """End lines at block edges. Only a block with no inner lines adds a blank."""
        lines: list[str] = []
        strings: list[NavigableString] = []

        def end(blank: bool = False) -> None:
            text = self._line(strings, root, cell=cell, outside=outside)
            strings.clear()
            if text or blank:
                lines.append(text)

        def visit(tag: Tag, item: bool = False) -> None:
            for child in tag.children:
                if type(child) is NavigableString:
                    strings.append(child)
                if not isinstance(child, Tag):
                    continue
                if outside and child.name in _CELLS:
                    end()
                    continue
                if self.rows and child.name == "table":
                    end()
                    lines.append("\n\n" + self._table(child) + "\n\n")
                    continue
                if child.name == "br":
                    end(True)
                    visit(child, item)
                elif child.name in _BLOCKS and not item:
                    end()
                    start = len(lines)
                    visit(child, child.name == "li" and not child.find(["ul", "ol", "dl"]))
                    end(len(lines) == start)
                else:
                    visit(child, item)

        visit(root)
        end()
        while lines and not lines[-1]:
            lines.pop()
        return lines

    def node_text(self, node: Tag) -> str:
        if node.name in doc._HEADING_TAGS:
            return doc._html_node_text(node, join_inline=self.join)
        if self.rows and node.name == "table":
            return self._table(node)
        marked = bool(self.marked) and any(
            id(t) in self.marked for t in (node, *node.parents, *node.find_all(True))
        )
        if (
            not marked
            and not (self.rows and node.find("table"))
            and not (self.selectors and "[underlined:" in node.get_text())
        ):
            return doc._html_node_text(node, join_inline=self.join)
        if marked:
            self._check_preformatted(node)
        self.location = self.url
        text = " ".join(filter(None, self._lines(node)))
        return re.sub(r" *(?:\n\n *)+", "\n\n", text).strip()

    def root_text(self, root: Tag) -> str:
        if (
            self.selectors
            and (self.marked or "[underlined:" in root.get_text())
            and not (self.rows and root.find("table"))
        ):
            return self.node_text(root)
        return doc._html_root_text(root, join_inline=self.join)

    def _span(self, tag: Tag, key: str) -> int:
        raw = str(tag.get(key, "1"))
        digits = raw.lstrip("0")
        if not re.fullmatch(r"[0-9]{1,3}", digits):
            raise ValueError(f"{self.location}: invalid {key} {raw!r}")
        return int(digits)

    def _check_places(self, table: Tag, number: int) -> None:
        """Refuse a cell that no row holds, and a table in this one, inside a cell or not.

        The rows are the ``tr`` elements, so the text of such a cell would be lost and the
        rows of such a table would be read twice. A place between two rows is named by the
        row that follows.
        """
        row = 0
        for tag in table.find_all(_CELLS | {"tr", "table"}):
            holder = tag.find_parent(["tr", "table"])
            if tag.name == "tr":
                row += 1
            elif tag.name == "table" or holder is table:
                place = f"{self.url}: table {number}, row {row + (holder is table)}"
                reason = "nested table" if tag.name == "table" else "cell outside a row"
                raise ValueError(f"{place}: {reason}")

    def _table(self, table: Tag) -> str:
        """Expand rectangles before deciding the final width or pairing any lists."""
        number = self.pending.pop(id(table))
        self.location = f"{self.url}: table {number}, row 1"
        rows = table.find_all("tr")
        grid: list[dict[int, _Cell]] = [{} for _ in rows]
        groups = [row.find_parent(_GROUPS | {"table"}) for row in rows]
        self._check_places(table, number)
        # A browser prints the first ``thead`` above all rows and the first ``tfoot`` below them.
        header, footer = table.find("thead"), table.find("tfoot")
        first = next((i for i, g in enumerate(groups, 1) if g is header), 1)
        if first > 1:
            raise ValueError(f"{self.url}: table {number}, row {first}: thead after other rows")
        first = next((i for i, g in enumerate(groups, 1) if g is footer), 0)
        if first and any(g is None or g.name != "tfoot" for g in groups[first:]):
            raise ValueError(f"{self.url}: table {number}, row {first}: tfoot before body rows")
        for index, row in enumerate(rows):
            self.location = f"{self.url}: table {number}, row {index + 1}"
            if row.find("tr"):
                raise ValueError(f"{self.location}: nested tr")
            group = groups[index]
            column = 0
            for tag in row.find_all(_CELLS):
                if tag.find(_CELLS):
                    raise ValueError(f"{self.location}: nested cell")
                while column in grid[index]:
                    column += 1
                height = self._span(tag, "rowspan")
                width = self._span(tag, "colspan")
                if index + height > len(rows) or any(
                    g is not group for g in groups[index : index + height]
                ):
                    raise ValueError(f"{self.location}: rowspan beyond row group")
                cell = _Cell(self._lines(tag, cell=True), tag.name == "th", height * width > 1)
                for target in grid[index : index + height]:
                    for place in range(column, column + width):
                        if place in target:
                            raise ValueError(f"{self.location}: overlapping spans")
                        target[place] = cell
                column += width
        columns = max((max(r, default=-1) + 1 for r in grid), default=0)
        self.location = f"{self.url}: table {number}, text outside the cells"
        result = [line for line in self._lines(table, outside=True) if line]
        for places in grid:
            result.extend(_row_text(places, columns))
        return "\n".join(result)
