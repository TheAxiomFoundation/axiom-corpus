#!/usr/bin/env python3
"""Add the lost tables to four unemployment insurance statute scopes.

The Alabama, Idaho and Kansas readers left out the tables of a section page; Idaho kept
the cells that are set in the font of its paragraphs, one per line, without rows. The
Delaware reader put the tables in the ``source_history`` metadata instead of the
body.

A successor holds the same rows and retained files as its predecessor. Every section
is read again from its retained page with the corrected reader. Only the listed
sections may differ: in the body, which keeps every old line in order, and in
Delaware also in ``source_history``. Nothing is downloaded.

    python -m scripts.repro.state_code_rate_tables_successors --state us-al
"""

from __future__ import annotations

import argparse
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from axiom_corpus.corpus.resolver import ensure_corpus_paths
from axiom_corpus.corpus.state_adapters import alabama, delaware, idaho, kansas

SUFFIX = "r2026-12-23-tables"
Text = tuple[str | None, list[str]]
"""The body and the source history of one section."""


@dataclass(frozen=True)
class Scope:
    predecessor: str
    read: Callable[[dict[str, Any], Path], Text]
    changed: tuple[str, ...]


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


@lru_cache(maxsize=4)
def _alabama_contents(page: Path) -> dict[str, dict[str, Any]]:
    nodes: dict[str, dict[str, Any]] = {}

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            if "content" in value and "id" in value:
                nodes[str(value["id"])] = value
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(json.loads(page.read_bytes()))
    return nodes


def _read_alabama(row: dict[str, Any], page: Path) -> Text:
    node = _alabama_contents(page)[row["metadata"]["graph_id"]]
    history = node.get("history")
    return alabama._content_text(node["content"]), [history] if history else []


@lru_cache(maxsize=16)
def _soup(page: Path) -> BeautifulSoup:
    return BeautifulSoup(page.read_bytes(), "lxml")


def _read_delaware(row: dict[str, Any], page: Path) -> Text:
    number = row["metadata"]["display_number"]
    heads = [
        head
        for head in _soup(page).find_all("div", class_="SectionHead")
        if head.get("id") == number
        and delaware._section_heading_text(
            delaware._clean_text(head.get_text(" ", strip=True)), number
        )
        == row["heading"]
    ]
    _require(len(heads) == 1, f"{row['citation_path']}: {len(heads)} sections on the page")
    section = heads[0].parent
    lines, _ = delaware._section_body_and_references(section, title=row["metadata"]["title"])
    return "\n".join(lines).strip() or None, list(delaware._section_history(section))


def _letters(text: str) -> int:
    return sum(character.isalnum() for character in text)


def _printed_once(row: dict[str, Any], text: Text, printed: str) -> None:
    """A row with more letters than the page holds some of the page's text twice.

    The heading and the history are counted too, so they leave no room for a table.
    """
    body, history = text
    letters = sum(map(_letters, [row["heading"], body or "", *history]))
    _require(letters <= _letters(printed), f"{row['citation_path']}: the new row repeats text")


def _read_idaho(row: dict[str, Any], page: Path) -> Text:
    section = idaho.parse_idaho_section_page(
        page.read_bytes(),
        listing=idaho.IdahoSectionListing(
            title_number=row["metadata"]["title"],
            chapter=row["metadata"]["chapter"],
            section=row["metadata"]["section"],
            heading=row["heading"],
            source_url=row["source_url"],
            ordinal=row["ordinal"],
        ),
        source=idaho._RecordedSource(row["source_url"], row["source_path"], "", ""),
        expression_date=row["expression_date"],
    )
    printed = "".join(box.get_text() for box in _soup(page).find_all("div", class_="pgbrk"))
    text = section.body, list(section.source_history)
    _printed_once(row, text, printed)
    return text


def _read_kansas(row: dict[str, Any], page: Path) -> Text:
    section = kansas.parse_kansas_section_page(
        page.read_bytes(),
        listing=kansas.KansasSectionListing(
            chapter=row["metadata"]["chapter"],
            article=row["metadata"]["article"],
            section_label=row["metadata"]["section_label"],
            heading=row["heading"],
            source_url=row["source_url"],
            ordinal=row["ordinal"],
        ),
        source=kansas._RecordedSource(row["source_url"], row["source_path"], "", ""),
    )
    text = section.body, list(section.source_history)
    _printed_once(row, text, _soup(page).find(id="print").get_text())
    return text


SCOPES = {
    "us-al": Scope(
        "2026-10-06-w6-benefits-ui-statute-us-al-title-25",
        _read_alabama,
        ("25-4-54",),
    ),
    "us-de": Scope(
        "2026-11-24-ui-benefits-statute-us-de-title-19-chapter-33",
        _read_delaware,
        ("19/3350", "19/3350D"),
    ),
    "us-id": Scope(
        "2026-11-24-ui-benefits-statute-us-id-title-72-chapter-13",
        _read_idaho,
        ("72-1350", "72-1367"),
    ),
    "us-ks": Scope(
        "2026-11-24-ui-benefits-statute-us-ks-chapter-44-article-7",
        _read_kansas,
        ("44-710a",),
    ),
}


def _paths(base: Path, state: str, version: str) -> dict[str, Path]:
    scope = f"{state}/statute"
    return {
        "sources": base / "sources" / scope / version,
        "inventory": base / "inventory" / scope / f"{version}.json",
        "provisions": base / "provisions" / scope / f"{version}.jsonl",
        "coverage": base / "coverage" / scope / f"{version}.json",
    }


def _moved(value: Any, old: str, new: str) -> Any:
    """Move the version and the source prefix of the scope, and nothing else."""
    if isinstance(value, dict):
        return {key: _moved(child, old, new) for key, child in value.items()}
    if isinstance(value, list):
        return [_moved(child, old, new) for child in value]
    if isinstance(value, str):
        return new if value == old else value.replace(f"/statute/{old}/", f"/statute/{new}/")
    return value


def corrected(row: dict[str, Any], text: Text) -> dict[str, Any]:
    """Return the row with its complete text. Every old body line must stay, in order."""
    path = row["citation_path"]
    body, history = text
    words = iter((body or "").split())
    _require(
        all(word in words for word in (row["body"] or "").split()),
        f"{path}: the new body loses text",
    )
    old_history = row["metadata"].get("source_history") or []
    _require(
        [entry for entry in old_history if entry in history] == history,
        f"{path}: the history gains or moves an entry",
    )
    metadata = {key: value for key, value in row["metadata"].items() if key != "source_history"}
    if history:
        metadata["source_history"] = history
    return {**row, "body": body, "metadata": metadata}


def build(state: str, base: Path) -> Path:
    scope = SCOPES[state]
    old, new = scope.predecessor, f"{scope.predecessor}-{SUFFIX}"
    before, after = _paths(base, state, old), _paths(base, state, new)
    lock = json.loads(
        Path(f".axiom/corpus-locks/{state}/statute/{old}.json").read_text(encoding="utf-8")
    )
    ensure_corpus_paths([Path(entry["path"]).absolute() for entry in lock["files"]])
    _require(not after["sources"].exists(), f"{after['sources']} exists")

    rows, changed = [], []
    for line in before["provisions"].read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row["kind"] == "section":
            text = scope.read(row, base / row["source_path"])
            if text != (row["body"], row["metadata"].get("source_history") or []):
                changed.append(row["citation_path"].removeprefix(f"{state}/statute/"))
                row = corrected(row, text)
        rows.append(row)
    _require(sorted(changed) == sorted(scope.changed), f"changed sections: {changed}")

    shutil.copytree(before["sources"], after["sources"])
    for part in ("inventory", "coverage"):
        value = _moved(json.loads(before[part].read_text(encoding="utf-8")), old, new)
        after[part].write_text(
            json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
    after["provisions"].write_text(
        "".join(
            json.dumps(_moved(row, old, new), ensure_ascii=False, sort_keys=True) + "\n"
            for row in rows
        ),
        encoding="utf-8",
    )
    return after["provisions"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", choices=sorted(SCOPES), required=True)
    parser.add_argument("--base", type=Path, default=Path("data/corpus"))
    args = parser.parse_args()
    print(build(args.state, args.base))


if __name__ == "__main__":
    main()
